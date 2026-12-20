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


class LocalError(ValueError):
    pass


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


def probe(command, source, read_json):
    # No inherited credentials, client overrides or interactive input. Preserve
    # the sandbox's network proxy and private temporary directory.
    env = {k: v for k, v in os.environ.items()
           if k.lower() in {"home", "path", "tmpdir", "http_proxy", "https_proxy", "all_proxy", "no_proxy"}}
    if command[0] == "curl":
        for name in ("CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR"):
            if name in os.environ:
                env[name] = os.environ[name]
    try:
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=env) as proc:
            try:
                deadline = time.monotonic() + 6
                data = bytearray()
                with selectors.DefaultSelector() as selector:
                    selector.register(proc.stdout, selectors.EVENT_READ)
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            raise ValueError
                        chunk = os.read(proc.stdout.fileno(), 65536)
                        if not chunk:
                            break
                        data.extend(chunk)
                        if len(data) > MAX_BYTES:
                            raise ValueError
                if proc.wait(timeout=deadline - time.monotonic()):
                    raise ValueError
            finally:
                if proc.poll() is None:
                    proc.kill()
        if command[0] == "curl":
            # Do not follow redirects or accept a redirect body as metadata.
            if data[-3:] != b"200":
                raise ValueError
            del data[-3:]
        doc = read_json(data.decode("utf-8"))
        if not isinstance(doc, dict):
            raise ValueError
        return doc
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
        raise LocalError(f"Cannot read {source}. Check Magnitude, permissions and valid bounded JSON.") from None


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


def select(metadata, inventory, default):
    models = rows(metadata, "data")
    active = []
    if inventory is not None:
        eligible = set()
        if inventory.get("initializing", False) is not False:
            raise LocalError("Magnitude is initializing. Wait and retry.")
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
            eligible.add(key)
        if len(active) > 1 or (active and active[0] not in models):
            raise LocalError("Ambiguous or missing active Magnitude model. Load one model and retry.")
        models = {key: item for key, item in models.items() if key in eligible}
    if active:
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


def resolve(value, runtime, read_json):
    parts = urlsplit(value["base_url"])
    origin = f"{parts.scheme}://{parts.netloc}"
    url = origin + "/inference/v1/models"
    metadata = probe(["curl", "-q", "--globoff", "-fsS", "--max-time", "4",
                      "--max-filesize", str(MAX_BYTES), "--write-out", "%{http_code}", "--", url],
                     "/inference/v1/models", read_json)
    inventory = None
    # The CLI describes its own default server. Never join a different
    # machine, protocol or port to this machine's residency.
    if origin == "http://127.0.0.1:10100":
        inventory = probe([str(Path.home() / ".magnitude/bin/magnitude"), "models", "list", "--json"],
                          "~/.magnitude/bin/magnitude models list --json", read_json)
    model = select(metadata, inventory, value["upstream_model"])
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
    if "text" not in modalities:
        raise LocalError("The selected Magnitude model must support text input.")
    supported = names(reasoning.get("supported_efforts", []))
    if "supported_parameters" in model and "reasoning_effort" not in names(model["supported_parameters"]):
        supported.clear()
    if runtime == "claude":
        supported.discard("minimal")
    levels = [level for level in EFFORTS if level in supported]
    if runtime == "codex" and not levels and "none" in supported:
        levels = ["none"]
    return dict(model=model["id"], context=context, compact=context * 7 // 8,
                modalities=[m for m in ("text", "image") if m in modalities], levels=levels)


def codex_settings(value, home, read_json):
    selected = resolve(value, "codex", read_json)
    try:
        # A sandbox stages the selected configuration in its own base and
        # leaves the profile empty. Write only inside the selected home.
        base = tomllib.loads((home / "config.toml").read_text())
        card = tomllib.loads((home / "local.config.toml").read_text())
        config = base | card
        route = config["model_providers"]["local_llama"]["base_url"]
        if (not isinstance(route, str) or route.rstrip("/") != value["base_url"]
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
                or entry["use_responses_lite"] is not False or guardian["tool_mode"] != "direct"
                or selected["model"] == guardian["slug"]):
            raise ValueError
        percent = entry.get("effective_context_window_percent", 95)
        if type(percent) is not int or not 1 <= percent <= 100:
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
