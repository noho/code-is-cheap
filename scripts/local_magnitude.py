"""On-demand Magnitude startup, discovery and per-selection Codex catalog rendering."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import socket
import stat
import subprocess
import tempfile
import time
import tomllib
from urllib.parse import urlsplit


class LocalError(ValueError):
    pass


class ModelsPending(LocalError):
    """A valid snapshot that is still being built."""


class PublicationPending(ModelsPending):
    """CLI assessment finished but the API may not yet reflect it."""


MAX_BYTES = 4 * 1024 * 1024
MAX_MODELS = 1024
EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")
# These acquisition states can carry residency for an existing version.
# The inference API must still advertise that exact ID.
ACQUISITIONS_WITH_RESIDENCY = {
    "Installed", "UpdateAvailable", "Updating", "UpdateFailed",
    "OptimizationPending", "Optimizing", "RemoveFailed", "External",
}
RESYNC = "Check the local Codex card, catalog and URL. Run ./scripts/sync-codex-agent.sh."
ORIGIN = "http://127.0.0.1:10100"
LISTENER = urlsplit(ORIGIN)
START_TIMEOUT = 30
UNVERIFIED_GRACE = 60
MANUAL = "Start Magnitude manually with ~/.magnitude/bin/magnitude serve."


def sandboxed():
    return any(os.environ.get(key) for key in (
        "AGENT_SANDBOX_ACTIVE", "AGENT_SANDBOX_ENDPOINT_HELPER",
        "AGENT_SANDBOX_CODEX_HOME", "AGENT_SANDBOX_CLAUDE"))


def cli_environment():
    return {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}


def run_probe(command, timeout=6, limit=MAX_BYTES):
    # No inherited credentials, client overrides or interactive input. Preserve
    # the sandbox's network proxy and private temporary directory.
    env = {k: v for k, v in os.environ.items()
           if k.lower() in {"home", "path", "tmpdir", "http_proxy", "https_proxy", "all_proxy", "no_proxy"}}
    if command[0] == "curl":
        for name in ("CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR"):
            if name in os.environ:
                env[name] = os.environ[name]
    if not sandboxed():
        if command[0] != "curl":
            env = cli_environment()
        elif command[-1].startswith(ORIGIN + "/"):
            env = {k: v for k, v in env.items() if not k.lower().endswith("_proxy")}
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=env,
                          cwd="/" if command[0] != "curl" else None) as proc:
        try:
            deadline = time.monotonic() + timeout
            data = bytearray()
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise TimeoutError
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError
            return proc.wait(timeout=deadline - time.monotonic()), data
        finally:
            if proc.poll() is None:
                proc.kill()


def probe(command, source, read_json, deadline):
    timeout = 6 if deadline is None else min(6, deadline - time.monotonic())
    try:
        if timeout <= 0:
            raise TimeoutError
        code, data = run_probe(command, timeout=timeout)
        if code:
            raise ValueError
        if command[0] == "curl":
            # Do not follow redirects or accept a redirect body as metadata.
            if data[-3:] != b"200":
                raise ValueError
            del data[-3:]
        doc = read_json(data.decode("utf-8"))
        if not isinstance(doc, dict):
            raise ValueError
        return doc
    except (TimeoutError, subprocess.TimeoutExpired):
        raise LocalError(f"Timed out reading Magnitude {source}. Check initialization and retry.") from None
    except (OSError, ValueError, RecursionError):
        raise LocalError(f"Cannot read {source}. Check Magnitude, permissions and valid bounded JSON.") from None


def health(read_json, deadline):
    # A stalled connection is evidence of a listener. Give it the remaining
    # budget, even if it takes longer than the usual metadata probe.
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return "waiting"
    try:
        code, data = run_probe(
            ["curl", "-q", "--globoff", "-sS", "--max-time", f"{remaining:.3f}",
             "--write-out", "%{http_code}", "--", ORIGIN + "/health"],
            timeout=remaining, limit=65536)
        if code == 7:
            return "unreachable"
        if code == 28:
            return "waiting"
        if code or data[-3:] not in (b"200", b"503"):
            raise ValueError
        doc = read_json(data[:-3].decode("utf-8"))
        if not isinstance(doc, dict) or doc.get("service") != "magnitude-acn":
            raise ValueError
        state = doc.get("state")
        if not isinstance(state, dict):
            raise ValueError
        if state.get("_tag") == "Ready" and data[-3:] == b"200":
            return "ready"
        if state.get("_tag") in ("Initializing", "Starting"):
            return "waiting"
        raise ValueError
    except (TimeoutError, subprocess.TimeoutExpired):
        return "waiting"
    except OSError:
        raise LocalError("Cannot run curl to check Magnitude /health.") from None
    except (ValueError, RecursionError):
        raise LocalError(f"Port {LISTENER.port} is occupied or returned invalid Magnitude /health. "
                         "Check the listener and Magnitude state.") from None


def refused(timeout):
    # curl exit 7 also covers permission failures. Only ECONNREFUSED permits
    # startup. Recheck directly under the lock, outside agent-sandbox only.
    try:
        with socket.create_connection((LISTENER.hostname, LISTENER.port), timeout=timeout):
            return False
    except ConnectionRefusedError:
        return True
    except TimeoutError:
        return False


def check_config(path, read_json):
    try:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
                raise ValueError
            config = read_json(stream.read(1024 * 1024 + 1).decode("utf-8"))
        # Desktop also stores model and UI preferences here. Restrict the
        # listener configuration without enumerating unrelated preferences.
        if not isinstance(config, dict):
            raise ValueError
        idle = config.get("modelIdleTimeoutMinutes")
        if idle is not None and (type(idle) is not int or idle <= 0):
            raise ValueError
        # Reject alternative top-level listener overrides as well.
        overrides = {re.sub(r"[.\s_-]", "", key.lower()) for key in config if key != "network"}
        if overrides & {"host", "port", "address", "bind", "bindaddress", "listen", "listenaddress",
                        "allowlan", "allowremote", "server", "network", "networkenabled", "networkbind",
                        "networkport"}:
            raise ValueError
        network = config.get("network", {})
        if not isinstance(network, dict) or network.keys() - {"enabled", "bind", "port"}:
            raise ValueError
        port = network.get("port", LISTENER.port)
        if (network.get("enabled", False) is not False
                or network.get("bind", LISTENER.hostname) != LISTENER.hostname
                or type(port) is not int or port != LISTENER.port):
            raise ValueError
    except (OSError, ValueError, RecursionError):
        raise LocalError("Cannot verify loopback-only defaults in ~/.magnitude/config.json. "
                         + MANUAL) from None


def start_server(cli, read_json):
    check_config(cli.parent.parent / "config.json", read_json)
    try:
        return subprocess.Popen(
            [str(cli), "serve"], cwd="/", start_new_session=True, close_fds=True,
            env=cli_environment(),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            umask=0o077)
    except OSError:
        raise LocalError("Failed to launch ~/.magnitude/bin/magnitude serve. " + MANUAL) from None


def process_start(pid, deadline):
    # Only query this PID's birth time. The CLI may exec an interpreter, and
    # neither its name nor its command line is a reliable process identity.
    timeout = min(1, deadline - time.monotonic())
    if timeout > 0:
        try:
            code, data = run_probe(["/bin/ps", "-p", str(pid), "-o", "lstart="],
                                   timeout=timeout, limit=64)
            if not code and data.strip():
                return bytes(data.strip())
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    return b"-"


def pending_pid(lock, deadline):
    # A detached child can outlive its launcher. PID-only records from older
    # versions cannot identify the session across PID reuse.
    match = re.fullmatch(rb"([1-9][0-9]{0,8}):(.{1,64})", os.pread(lock, 80, 0))
    if not match:
        return None
    pid = int(match[1])
    if match[2] != b"-":
        birth = process_start(pid, deadline)
        if birth != b"-":
            return pid if birth == match[2] else None
    # Some environments restrict ps. Never renew this grace period on
    # retries, even when an unrelated session leader reuses the PID.
    return pid if 0 <= time.time() - os.fstat(lock).st_mtime < UNVERIFIED_GRACE else None


def session_alive(pid):
    if pid is None:
        return False
    try:
        return os.getsid(pid) == pid
    except ProcessLookupError:
        return False
    except PermissionError:
        # A denied lookup does not prove that the detached process exited.
        return True


def try_start_lock(directory):
    fd = os.open(directory / ".agent-tools-serve.lock",
                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise LocalError("Unsafe Magnitude startup lock. " + MANUAL)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    except (OSError, LocalError):
        os.close(fd)
        raise
    return fd


def ensure_ready(read_json, deadline):
    status = health(read_json, deadline)
    lock = None
    child = None
    pending = None
    # Only the first probe may trigger startup. Contenders and clients that
    # saw a listener can observe failure but never relaunch in this attempt.
    can_start = status == "unreachable"
    try:
        while True:
            if status == "ready":
                if lock is not None:
                    os.ftruncate(lock, 0)
                return
            if child is not None and child.poll() is not None:
                os.ftruncate(lock, 0)
                raise LocalError(f"Magnitude serve exited before readiness (status {child.returncode}). " + MANUAL)
            if time.monotonic() >= deadline:
                raise LocalError(f"Timed out after {START_TIMEOUT}s waiting for Magnitude on port {LISTENER.port}. "
                                 "Check the listener and any pending Magnitude serve process.")
            if status == "unreachable" and child is None:
                if sandboxed():
                    raise LocalError("Magnitude is unavailable inside agent-sandbox. " + MANUAL)
                if lock is None:
                    directory = Path.home() / ".magnitude"
                    cli = directory / "bin/magnitude"
                    if not cli.is_absolute() or not cli.is_file() or not os.access(cli, os.X_OK):
                        raise LocalError("Missing or non-executable ~/.magnitude/bin/magnitude. Check the CLI installation.")
                    lock = try_start_lock(directory)
                    if lock is not None:
                        pending = pending_pid(lock, deadline)
                if lock is not None and not session_alive(pending):
                    remaining = deadline - time.monotonic()
                    if remaining > 0 and refused(min(1, remaining)):
                        os.ftruncate(lock, 0)
                        if not can_start:
                            raise LocalError("Magnitude startup failed or the service stopped before readiness. " + MANUAL)
                        child = start_server(cli, read_json)
                        os.write(lock, str(child.pid).encode("ascii") + b":" + process_start(child.pid, deadline))
                can_start = False
            time.sleep(min(0.2, max(0, deadline - time.monotonic())))
            status = health(read_json, deadline)
    except OSError:
        raise LocalError("Cannot check the loopback port or lock Magnitude startup. " + MANUAL) from None
    finally:
        if lock is not None:
            os.close(lock)


def rows(doc, field):
    items = doc.get(field)
    if not isinstance(items, list) or len(items) > MAX_MODELS:
        raise LocalError(f"Invalid Magnitude {field} list. Check the server and CLI versions.")
    result = {}
    for item in items:
        key = item.get("id" if field == "data" else "modelId") if isinstance(item, dict) else None
        if (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+@-]{0,511}", key)
                or key in result):
            raise LocalError("Invalid or duplicate Magnitude model ID. Check the model lists.")
        result[key] = item
    return result


def select(metadata, inventory, default, *, retry_lag=False):
    models = rows(metadata, "data")
    if inventory is not None:
        active = []
        eligible = set()
        assessed = set()
        assessing = False
        initializing = inventory.get("initializing", False)
        if type(initializing) is not bool:
            raise LocalError("Invalid Magnitude initialization state.")
        for key, item in rows(inventory, "models").items():
            acquisition = item.get("acquisitionState")
            if not isinstance(acquisition, dict) or not isinstance(acquisition.get("_tag"), str):
                raise LocalError("Missing Magnitude acquisition state. Check magnitude models list --json.")
            if acquisition["_tag"] not in ACQUISITIONS_WITH_RESIDENCY:
                continue
            state = acquisition.get("residencyState", item.get("residencyState"))
            tag = state.get("_tag") if isinstance(state, dict) else None
            if tag == "Failed":
                continue
            if tag == "Stopping":
                raise LocalError("A Magnitude model is stopping. Wait for it to stop and retry.")
            if tag in ("Ready", "Requested", "Loading"):
                active.append(key)
            elif tag not in ("Stopped", "Unloaded"):
                raise LocalError("Unknown Magnitude residency. Check magnitude models list --json and retry.")
            if "servingState" in item:
                serving = item["servingState"]
                if not isinstance(serving, dict) or not isinstance(serving.get("_tag"), str):
                    raise LocalError("Invalid Magnitude serving state.")
                if serving["_tag"] == "Assessing":
                    assessing = True
                elif serving["_tag"] == "Assessed":
                    assessed.add(key)
            eligible.add(key)
        if len(active) > 1:
            raise LocalError("Ambiguous active Magnitude models. Load one model and retry.")
        models = {key: item for key, item in models.items() if key in eligible}
        # An assessed model may appear in the API slightly later, or
        # never be servable. Allow a short publication delay only.
        missing = assessed - models.keys()
        if active:
            missing.intersection_update(active)
        if initializing or assessing or (retry_lag and missing):
            # Incomplete publication is retryable. Invalid metadata is not.
            for advertised in models.values():
                capabilities(advertised)
            if initializing:
                raise ModelsPending("Magnitude is initializing. Wait and retry.")
            if assessing:
                raise ModelsPending("Magnitude is assessing installed models. Wait and retry.")
            raise PublicationPending("Waiting for Magnitude to publish assessed models.")
        if active:
            if active[0] not in models:
                raise LocalError("API missing active Magnitude model. Load one model and retry.")
            return models[active[0]]
    if not models:
        raise LocalError("No servable Magnitude model. Check installation and load errors in magnitude models list --json.")
    if len(models) == 1:
        return next(iter(models.values()))
    if default in models:
        return models[default]
    raise LocalError("Multiple Magnitude models. Load one or set an exact local upstream_model in endpoints.json.")


def names(value):
    if (not isinstance(value, list) or len(value) > 128
            or any(not isinstance(v, str) or not 0 < len(v) <= 64 for v in value)):
        raise LocalError("Invalid Magnitude capability metadata. Check /inference/v1/models.")
    return set(value)


def discover(value, read_json, *, builtin):
    parts = urlsplit(value["base_url"])
    origin = f"{parts.scheme}://{parts.netloc}"
    url = origin + "/inference/v1/models"
    deadline = None
    if builtin:
        deadline = time.monotonic() + START_TIMEOUT
        ensure_ready(read_json, deadline)
    lag_retries = 3
    while True:
        # Read the CLI first. A pre-assessment API snapshot may already be
        # stale by the time the CLI reports Assessed. Never join other origins.
        inventory = None
        if origin == ORIGIN:
            inventory = probe([str(Path.home() / ".magnitude/bin/magnitude"), "models", "list", "--json"],
                              "~/.magnitude/bin/magnitude models list --json", read_json, deadline)
        metadata = probe(["curl", "-q", "--globoff", "-fsS", "--max-time", "4",
                          "--max-filesize", str(MAX_BYTES), "--write-out", "%{http_code}", "--", url],
                         "/inference/v1/models", read_json, deadline)
        try:
            return select(metadata, inventory, value["upstream_model"],
                          retry_lag=deadline is not None and lag_retries > 0)
        except ModelsPending as error:
            if deadline is None:
                raise
            if deadline - time.monotonic() <= 0.2:
                raise LocalError(f"Timed out waiting for Magnitude model discovery. {error}") from None
            time.sleep(0.2)
            if isinstance(error, PublicationPending):
                lag_retries -= 1


def capabilities(model):
    context = model.get("context_length")
    if type(context) is not int or not 1024 <= context <= 16_777_216:
        raise LocalError("Invalid Magnitude context_length. Check /inference/v1/models.")
    architecture = model.get("architecture", {})
    reasoning = model.get("reasoning")
    if reasoning is None:
        reasoning = {}
    if not isinstance(architecture, dict) or not isinstance(reasoning, dict):
        raise LocalError("Invalid Magnitude model metadata. Check /inference/v1/models.")
    modalities = names(architecture.get("input_modalities", ["text"]))
    supported = names(reasoning.get("supported_efforts", []))
    if "supported_parameters" in model and "reasoning_effort" not in names(model["supported_parameters"]):
        supported.clear()
    return context, modalities, supported


def resolve(value, runtime, read_json, *, builtin):
    model = discover(value, read_json, builtin=builtin)
    context, modalities, supported = capabilities(model)
    if "text" not in modalities:
        raise LocalError("The selected Magnitude model must support text input.")
    if runtime == "claude":
        supported.discard("minimal")
    levels = [level for level in EFFORTS if level in supported]
    if runtime == "codex" and not levels and "none" in supported:
        levels = ["none"]
    return dict(model=model["id"], context=context, compact=context * 7 // 8,
                modalities=[m for m in ("text", "image") if m in modalities], levels=levels)


def codex_settings(value, home, read_json, *, builtin):
    try:
        # A sandbox stages the selected configuration in its own base and
        # leaves the profile empty. Write only inside the selected home.
        base = tomllib.loads((home / "config.toml").read_text())
        card = tomllib.loads((home / "local.config.toml").read_text())
        config = base | card
        route = config["model_providers"]["local_llama"]["base_url"]
        if (not isinstance(route, str) or route.rstrip("/") != value["base_url"].rstrip("/")
                or config["model_provider"] != "local_llama"):
            raise ValueError
        source = Path(config["model_catalog_json"])
        with source.open("rb") as stream:
            raw = stream.read(16 * 1024 * 1024 + 1)
        if len(raw) > 16 * 1024 * 1024:
            raise ValueError
        entries = read_json(raw)["models"]
        entry = entries[-1]
        guardian, = (m for m in entries if m["slug"] == "codex-auto-review")
        # The installed static ID can differ from today's private default.
        # Reject pre-discovery templates even when their card and slug match.
        if (entry["slug"] != config["model"] or entry["description"] != "Local model template v1"
                or entry["tool_mode"] != "direct"
                or entry["shell_type"] != "unified_exec" or not entry["base_instructions"]
                or entry["use_responses_lite"] is not False or guardian["tool_mode"] != "direct"):
            raise ValueError
        percent = entry.get("effective_context_window_percent", 95)
        if type(percent) is not int or not 1 <= percent <= 100:
            raise ValueError
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError):
        raise LocalError(RESYNC) from None
    # Reject a stale route or donor before starting a background service.
    selected = resolve(value, "codex", read_json, builtin=builtin)
    try:
        if selected["model"] == guardian["slug"]:
            raise ValueError
        context = selected["context"]
        compact = min(selected["compact"], context * percent // 100, context * 9 // 10)
        levels = selected["levels"]
        entry.update(slug=selected["model"], display_name=selected["model"],
                     description="Third-party model profile",
                     context_window=context, max_context_window=context,
                     input_modalities=selected["modalities"],
                     default_reasoning_level=levels[-1] if levels else None,
                     supported_reasoning_levels=[dict(effort=x, description=x) for x in levels],
                     supports_reasoning_summaries=bool(levels) and levels != ["none"],
                     default_reasoning_summary="none")
        data = json.dumps({"models": [entry, guardian]}, separators=(",", ":")).encode()
        directory = home / "model-catalogs"
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink():
            raise ValueError
        target = directory / ("local-" + hashlib.sha256(data).hexdigest() + ".json")
        # Atomic publication also repairs truncated or replaced cache files.
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(data)
                f.close()
                os.replace(tmp, target)
            finally:
                tmp.unlink(missing_ok=True)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError):
        raise LocalError(RESYNC) from None
    settings = dict(model=selected["model"], model_context_window=context,
                    model_auto_compact_token_limit=compact, model_catalog_json=str(target))
    if levels:
        settings["model_reasoning_effort"] = levels[-1]
    elif "model_reasoning_effort" in config:
        # Omitting the override would send the shared home's effort. Keep
        # this client-side reset out of the model's advertised capabilities.
        settings["model_reasoning_effort"] = "none"
    return settings
