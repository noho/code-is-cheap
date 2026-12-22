"""Read-only Magnitude discovery and per-selection Codex catalog rendering."""

import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import tempfile
import time
import tomllib
from urllib.parse import urlsplit


class MagnitudeError(ValueError):
    pass


class ModelsPending(MagnitudeError):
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
RESYNC = "Check the Magnitude Codex card, catalog and URL. Run ./scripts/sync-codex-agent.sh."
ORIGIN = "http://127.0.0.1:10100"
DISCOVERY_TIMEOUT = 30
MANUAL = "Start Magnitude manually on the server and check the URL in endpoints.json."


def sandboxed():
    return any(os.environ.get(key) for key in (
        "AGENT_SANDBOX_ACTIVE", "AGENT_SANDBOX_ENDPOINT_HELPER",
        "AGENT_SANDBOX_CODEX_HOME", "AGENT_SANDBOX_CLAUDE"))


def run_probe(command, timeout, header=None):
    # No inherited credentials, client overrides or interactive input. Preserve
    # the sandbox's network proxy and private temporary directory.
    if command[0] == "curl":
        allowed = {"home", "path", "tmpdir", "curl_ca_bundle", "ssl_cert_file", "ssl_cert_dir"}
        if sandboxed() or not command[-1].startswith(ORIGIN + "/"):
            allowed.update({"http_proxy", "https_proxy", "all_proxy", "no_proxy"})
        env = {k: v for k, v in os.environ.items() if k.lower() in allowed}
    else:
        env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    stdin = subprocess.PIPE if header else subprocess.DEVNULL
    with subprocess.Popen(command, stdin=stdin, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=env,
                          cwd="/" if command[0] != "curl" else None) as proc:
        try:
            deadline = time.monotonic() + timeout
            if header:
                proc.stdin.write(header)
                proc.stdin.close()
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
                    if len(data) > MAX_BYTES:
                        raise ValueError
            return proc.wait(timeout=deadline - time.monotonic()), data
        finally:
            if proc.poll() is None:
                proc.kill()


def probe(command, source, read_json, deadline, header=None):
    timeout = min(6, deadline - time.monotonic())
    try:
        if timeout <= 0:
            raise TimeoutError
        code, data = run_probe(command, timeout, header)
        if command[0] == "curl":
            # curl -q ignores curlrc. Never follow redirects or trust their bodies.
            status = data[-3:]
            if status in (b"401", b"403"):
                raise MagnitudeError("Magnitude denied access to /inference/v1/models. Check "
                                     "magnitude.claude.api_key. Direct Codex requires a keyless endpoint.")
            if status == b"421":
                raise MagnitudeError("Magnitude rejected the Host header (HTTP 421). Use the server IP "
                                     "or check Magnitude's network.allowedHosts for this trusted hostname.")
            if status.startswith(b"3"):
                raise MagnitudeError("Magnitude redirected /inference/v1/models. Use the final URL in endpoints.json.")
            if status == b"503":
                raise ModelsPending("Magnitude /inference/v1/models is unavailable. " + MANUAL)
            if code in (6, 7, 28) or status == b"000":
                raise MagnitudeError("Cannot reach Magnitude /inference/v1/models. " + MANUAL)
            if status != b"200":
                raise ValueError
            del data[-3:]
        if code:
            raise ValueError
        doc = read_json(data.decode("utf-8"))
        if not isinstance(doc, dict):
            raise ValueError
        return doc
    except MagnitudeError:
        raise
    except (TimeoutError, subprocess.TimeoutExpired):
        raise MagnitudeError(f"Timed out reading Magnitude {source}. Check initialization and retry.") from None
    except OSError:
        raise MagnitudeError(f"Cannot run {Path(command[0]).name} for Magnitude {source}. "
                             "Check installation and permissions.") from None
    except (ValueError, RecursionError):
        raise MagnitudeError(f"Cannot read {source}. Check Magnitude, permissions and valid bounded JSON.") from None


def rows(doc, field):
    items = doc.get(field)
    if not isinstance(items, list) or len(items) > MAX_MODELS:
        raise MagnitudeError(f"Invalid Magnitude {field} list. Check the server response.")
    result = {}
    for item in items:
        key = item.get("id" if field == "data" else "modelId") if isinstance(item, dict) else None
        if (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+@-]{0,511}", key)
                or key in result):
            raise MagnitudeError("Invalid or duplicate Magnitude model ID. Check the model lists.")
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
            raise MagnitudeError("Invalid Magnitude initialization state.")
        for key, item in rows(inventory, "models").items():
            acquisition = item.get("acquisitionState")
            if not isinstance(acquisition, dict) or not isinstance(acquisition.get("_tag"), str):
                raise MagnitudeError("Missing Magnitude acquisition state. Check magnitude models list --json.")
            if acquisition["_tag"] not in ACQUISITIONS_WITH_RESIDENCY:
                continue
            state = acquisition.get("residencyState", item.get("residencyState"))
            tag = state.get("_tag") if isinstance(state, dict) else None
            if tag == "Failed":
                continue
            if tag == "Stopping":
                raise MagnitudeError("A Magnitude model is stopping. Wait for it to stop and retry.")
            if tag in ("Ready", "Requested", "Loading"):
                active.append(key)
            elif tag not in ("Stopped", "Unloaded"):
                raise MagnitudeError("Unknown Magnitude residency. Check magnitude models list --json and retry.")
            if "servingState" in item:
                serving = item["servingState"]
                if not isinstance(serving, dict) or not isinstance(serving.get("_tag"), str):
                    raise MagnitudeError("Invalid Magnitude serving state.")
                if serving["_tag"] == "Assessing":
                    assessing = True
                elif serving["_tag"] == "Assessed":
                    assessed.add(key)
            eligible.add(key)
        if len(active) > 1:
            raise MagnitudeError("Ambiguous active Magnitude models. Load one model and retry.")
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
                raise MagnitudeError("API missing active Magnitude model. Load one model and retry.")
            return models[active[0]]
    if not models:
        raise MagnitudeError("No servable Magnitude model. Check installation and load errors on the server.")
    if len(models) == 1:
        return next(iter(models.values()))
    if default in models:
        return models[default]
    raise MagnitudeError("Multiple Magnitude models. Set an exact advertised upstream_model for this runtime in endpoints.json.")


def names(value):
    if (not isinstance(value, list) or len(value) > 128
            or any(not isinstance(v, str) or not 0 < len(v) <= 64 for v in value)):
        raise MagnitudeError("Invalid Magnitude capability metadata. Check /inference/v1/models.")
    return set(value)


def discover(value, runtime, read_json):
    parts = urlsplit(value["base_url"])
    origin = f"{parts.scheme}://{parts.netloc}"
    command = ["curl", "-q", "--globoff", "-fsS", "--max-time", "4",
               "--max-filesize", str(MAX_BYTES), "--write-out", "%{http_code}"]
    # The default Claude token is a client placeholder. Codex keys are
    # prohibited by connection validation. Bound stdin to a single short line.
    header = None
    key = value["api_key"] if runtime == "claude" else ""
    if key and key != "local":
        if not re.fullmatch(r"[!-~]{1,2048}", key):
            raise MagnitudeError("Invalid Magnitude bearer token. Check magnitude.claude api_key.")
        command += ["--header", "@-"]
        header = f"Authorization: Bearer {key}\n".encode("ascii")
    command += ["--", origin + "/inference/v1/models"]
    deadline = time.monotonic() + DISCOVERY_TIMEOUT
    lag_retries = 3
    while True:
        try:
            # Establish inference readiness before consulting local residency.
            # Never inspect a client's installation for another origin.
            metadata = probe(command, "/inference/v1/models", read_json, deadline, header)
            inventory = None
            if origin == ORIGIN and not sandboxed():
                cli = Path.home() / ".magnitude/bin/magnitude"
                if cli.is_absolute() and cli.is_file() and os.access(cli, os.X_OK):
                    inventory = probe([str(cli), "models", "list", "--json"],
                                      "~/.magnitude/bin/magnitude models list --json", read_json, deadline)
            model = select(metadata, inventory, value["upstream_model"], retry_lag=lag_retries > 0)
            if header and key in model["id"]:
                raise MagnitudeError("Unsafe Magnitude model ID.")
            return model
        except ModelsPending as error:
            if deadline - time.monotonic() <= 0.2:
                raise MagnitudeError(f"Timed out waiting for Magnitude model discovery. {error}") from None
            time.sleep(0.2)
            if isinstance(error, PublicationPending):
                lag_retries -= 1


def capabilities(model):
    context = model.get("context_length")
    if type(context) is not int or not 1024 <= context <= 16_777_216:
        raise MagnitudeError("Invalid Magnitude context_length. Check /inference/v1/models.")
    architecture = model.get("architecture", {})
    reasoning = model.get("reasoning")
    if reasoning is None:
        reasoning = {}
    if not isinstance(architecture, dict) or not isinstance(reasoning, dict):
        raise MagnitudeError("Invalid Magnitude model metadata. Check /inference/v1/models.")
    modalities = names(architecture.get("input_modalities", ["text"]))
    supported = names(reasoning.get("supported_efforts", []))
    if "supported_parameters" in model and "reasoning_effort" not in names(model["supported_parameters"]):
        supported.clear()
    return context, modalities, supported


def resolve(value, runtime, read_json):
    model = discover(value, runtime, read_json)
    context, modalities, supported = capabilities(model)
    if "text" not in modalities:
        raise MagnitudeError("The selected Magnitude model must support text input.")
    if runtime == "claude":
        supported.discard("minimal")
    levels = [level for level in EFFORTS if level in supported]
    if runtime == "codex" and not levels and "none" in supported:
        levels = ["none"]
    return dict(model=model["id"], context=context, compact=context * 7 // 8,
                modalities=[m for m in ("text", "image") if m in modalities], levels=levels)


def codex_settings(value, home, read_json):
    try:
        # A sandbox stages the selected configuration in its own base and
        # leaves the profile empty. Write only inside the selected home.
        base = tomllib.loads((home / "config.toml").read_text())
        card = tomllib.loads((home / "magnitude.config.toml").read_text())
        config = base | card
        route = config["model_providers"]["magnitude"]["base_url"]
        if (not isinstance(route, str) or route.rstrip("/") != value["base_url"].rstrip("/")
                or config["model_provider"] != "magnitude"):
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
        if (entry["slug"] != config["model"] or entry["description"] != "Magnitude model template v1"
                or entry["tool_mode"] != "direct"
                or entry["shell_type"] != "unified_exec" or not entry["base_instructions"]
                or entry["use_responses_lite"] is not False or guardian["tool_mode"] != "direct"):
            raise ValueError
        percent = entry.get("effective_context_window_percent", 95)
        if type(percent) is not int or not 1 <= percent <= 100:
            raise ValueError
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError):
        raise MagnitudeError(RESYNC) from None
    # Reject a stale route or donor before contacting the server.
    selected = resolve(value, "codex", read_json)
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
        target = directory / ("magnitude-" + hashlib.sha256(data).hexdigest() + ".json")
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
        raise MagnitudeError(RESYNC) from None
    settings = dict(model=selected["model"], model_context_window=context,
                    model_auto_compact_token_limit=compact, model_catalog_json=str(target))
    if levels:
        settings["model_reasoning_effort"] = levels[-1]
    elif "model_reasoning_effort" in config:
        # Omitting the override would send the shared home's effort. Keep
        # this client-side reset out of the model's advertised capabilities.
        settings["model_reasoning_effort"] = "none"
    return settings
