#!/usr/bin/env python3
"""Resolve private default/override connections; sync never writes user data."""

import argparse
import copy
import hashlib
import ipaddress
import json
import os
import re
import shutil
import stat
import subprocess
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

FIELDS = {"base_url", "upstream_model", "api_key"}
MAGPIE_CLAUDE_MARKER = "magpie-claude"
# The static profile must never route an unconfigured client to a gateway.
MAGPIE_ID = "mpgate"
MAGPIE_PROVIDER = {
    "name": "Magpie",
    "base_url": "https://magpie.invalid/v1",
    "model_catalog_url": "https://magpie.invalid/v1/codex/models",
    "wire_api": "responses",
    "requires_openai_auth": False,
    "supports_websockets": False,
    "http_headers": {"x-openai-actor-authorization": "magpie"},
}


def user_path():
    return Path.home() / ".config/agent-tools/endpoints.json"


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError("non-finite JSON number")


def read_json(text):
    return json.loads(text, object_pairs_hook=unique_object, parse_constant=invalid_constant)


def validate_url(url):
    if not isinstance(url, str) or not url:
        raise ValueError("empty or invalid base URL")
    parts = urlsplit(url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or any(c.isspace() for c in url)
    ):
        raise ValueError("invalid base URL")
    parts.port


MAGNITUDE_PATHS = {"codex": "/inference/v1", "claude": "/inference/anthropic"}
AUTO_MODE_FLASH_SIBLINGS = {
    "mimo": "mimo-flash",
    "glm": "glm-flash",
    "qwen": "qwen-flash",
    "hy": "hy-flash",
    "kimi": "kimi-flash",
    "minimax": "minimax-flash",
}


class MagnitudeConfigError(ValueError):
    """Safe to display. Never include a URL, model or key from the file."""


def validate_magnitude_url(url, runtime):
    path = MAGNITUDE_PATHS[runtime]
    try:
        validate_url(url)
        parts = urlsplit(url)
        # Reject ambiguous authorities, including empty ports and characters
        # that curl and native URL parsers may interpret differently.
        if (parts.path not in (path, path + "/") or parts.port == 0
                or not re.fullmatch(r"(?:[A-Za-z0-9_.-]+|\[[0-9a-fA-F:.]+\])(?::[0-9]+)?", parts.netloc)
                or not parts.hostname.strip(".-") or "?" in url or "#" in url
                or not url.isprintable()):
            raise ValueError
    except ValueError:
        raise MagnitudeConfigError(
            f"Invalid magnitude.{runtime}.base_url in endpoints.json. "
            f"Use http(s)://host[:port]{path} without credentials, query or fragment."
        ) from None


def validate_document(doc, known=None):
    """Return active sections, selecting private entries by exact schema names."""
    if (
        not isinstance(doc, dict)
        or "default" not in doc
        or (known is None and set(doc) - {"default", "override"})
    ):
        raise ValueError("expected default and optional override objects")
    active = {}
    for section in ["default", "override"]:
        providers = doc.get(section, {})
        if not isinstance(providers, dict):
            raise ValueError("invalid configuration section")
        if known is not None:
            # Select by exact factory provider name before inspecting contents.
            # A provider this helper does not know stays inert in either section.
            providers = {p: r for p, r in providers.items() if p in known}
        active[section] = {}
        for provider, runtimes in providers.items():
            if not isinstance(runtimes, dict):
                raise ValueError("invalid provider settings")
            if known is not None:
                # Ignore unknown runtime names before validating their shape.
                # A known provider may therefore contribute an empty map.
                runtimes = {r: v for r, v in runtimes.items() if r in known[provider]}
            elif not runtimes:
                raise ValueError("invalid provider settings")
            active[section][provider] = runtimes
            for runtime, value in runtimes.items():
                if runtime not in {"codex", "claude"} or (
                    known is not None and runtime not in known.get(provider, {})
                ):
                    raise ValueError("unknown provider/runtime")
                if not isinstance(value, dict) or set(value) != FIELDS:
                    raise ValueError(
                        "connection requires base_url, upstream_model and api_key together"
                    )
                if provider == "magnitude":
                    validate_magnitude_url(value["base_url"], runtime)
                else:
                    validate_url(value["base_url"])
                model, key = value["upstream_model"], value["api_key"]
                if (
                    not isinstance(model, str)
                    or (not model and provider != "magnitude")
                    or any(c.isspace() or c in '"\\' for c in model)
                ):
                    raise ValueError("invalid upstream model")
                if not isinstance(key, str) or any(c in key for c in "\r\n\0"):
                    raise ValueError("invalid API key")
                if section == "override" and provider != "magnitude" and not key.strip():
                    raise ValueError("cloud override requires its own API key")
                if provider == "magnitude" and runtime == "codex" and key:
                    raise MagnitudeConfigError(
                        "Leave magnitude.codex.api_key empty. Direct Codex requires a keyless endpoint."
                    )
    return active


def factory_document():
    path = Path(__file__).with_name("agent-endpoints.defaults.json")
    if not path.exists():
        path = Path(__file__).resolve().parents[1] / "config/endpoints.example.json"
    doc = read_json(path.read_text())
    validate_document(doc)
    if doc.get("override") or not doc["default"] or "local" in doc["default"]:
        raise ValueError("invalid project defaults")
    if any(
        value["api_key"] and (provider, runtime, value["api_key"]) != ("magnitude", "claude", "local")
        for provider, runtimes in doc["default"].items()
        for runtime, value in runtimes.items()
    ):
        raise ValueError("project defaults cannot contain credentials")
    return doc


def private_document():
    path = user_path()
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {"default": {}, "override": {}}
    if (not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_uid != os.getuid()):
        raise ValueError("private file must be an owned regular file with mode 600")
    return read_json(path.read_text())


def load_endpoints():
    """Return one effective snapshot, replacing whole runtime connections."""
    try:
        factory = factory_document()
        local = validate_document(private_document(), factory["default"])
        result = copy.deepcopy(factory["default"])
        for section in ["default", "override"]:
            for provider, runtimes in local.get(section, {}).items():
                if provider not in result:
                    # Validation drops factory-unknown providers; never widen
                    # the active snapshot if that invariant ever regresses.
                    continue
                result[provider].update(copy.deepcopy(runtimes))
        return result
    except MagnitudeConfigError:
        raise
    except (OSError, ValueError, TypeError):
        raise ValueError(
            "Cannot load private connection settings; check JSON schema, mode 600 and project defaults"
        ) from None


def connection(provider, runtime, doc=None, require_key=False):
    doc = load_endpoints() if doc is None else doc
    try:
        result = dict(doc[provider][runtime])
    except KeyError:
        raise ValueError("unknown provider/runtime") from None
    if require_key and provider != "magnitude" and not result["api_key"].strip():
        raise ValueError(
            "Selected connection has no API key; fill its api_key in endpoints.json"
        )
    if provider == "magnitude" and runtime == "claude" and not result["api_key"]:
        result["api_key"] = "local"
    if runtime == "codex" or provider == "magnitude":
        result["base_url"] = result["base_url"].rstrip("/")
    return result


def endpoint(provider, runtime, doc=None):
    return connection(provider, runtime, doc)["base_url"]


def auto_mode_model(snapshot, provider, runtime, fallback):
    """Compare raw effective URLs before connection() strips Codex slashes."""
    sibling = AUTO_MODE_FLASH_SIBLINGS.get(provider)
    if sibling:
        flash = snapshot.get(sibling, {}).get(runtime)
        if flash and flash["base_url"] == snapshot[provider][runtime]["base_url"]:
            return flash["upstream_model"]
    return fallback


def initialize():
    path = user_path()
    if path.exists() or path.is_symlink():
        load_endpoints()
        return
    data = (json.dumps(factory_document(), indent=2) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)


class NativeExecError(OSError):
    pass


def exec_native(command, env):
    try:
        # Resolve once. execvpe can silently try a later PATH entry if the first
        # executable has a missing interpreter; that is a different CLI instance.
        executable = shutil.which(command[0], path=env.get("PATH", os.defpath))
        if executable is None:
            raise FileNotFoundError(2, "executable not found", command[0])
        os.execve(executable, command, env)
    except OSError as error:
        raise NativeExecError(f"cannot exec {command[0]}: {error}") from None


class FullAccessConflict(ValueError):
    pass


def magnitude_settings(value, runtime):
    # Only launch paths depend on discovery. Sync, shim and validation are offline.
    try:
        from magnitude_discovery import MagnitudeError, codex_settings, resolve
    except ImportError:
        raise NativeExecError("Missing Magnitude helper. Run ./scripts/sync-agent-tools.sh.") from None
    try:
        if runtime == "codex":
            return codex_settings(value, Path(os.environ["CODEX_HOME"]), read_json)
        return resolve(value, runtime, read_json)
    except MagnitudeError as error:
        raise NativeExecError(str(error)) from None


def validate_magpie(value):
    if not isinstance(value, dict) or set(value) != {"base_url", "api_key"}:
        raise ValueError
    url, key = value["base_url"], value["api_key"]
    validate_url(url)
    parts = urlsplit(url)
    host = parts.hostname
    if (parts.path not in ("", "/") or parts.port == 0 or not url.isprintable()
            or "?" in url or "#" in url
            or not re.fullmatch(r"(?:[A-Za-z0-9.-]+|\[[0-9a-fA-F:.]+\])(?::[0-9]+)?", parts.netloc)
            or not isinstance(key, str) or not re.fullmatch(r"[!-~]*", key)):
        raise ValueError
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        if (len(host) > 253 or re.fullmatch(r"[0-9.]+", host)
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                       for label in host.split("."))):
            raise ValueError
        loopback = host == "localhost"
    if not loopback and not key:
        raise NativeExecError("Non-loopback Magpie requires its own Gateway Key in endpoints.json (api_key).")
    return url.rstrip("/"), key, host


def magpie_connection():
    """Only interactive Magpie launches consume this private, cross-runtime pair."""
    try:
        doc = private_document()
        if not isinstance(doc, dict) or "default" not in doc:
            raise ValueError
        selected = None
        for section in ("default", "override"):
            providers = doc.get(section, {})
            if not isinstance(providers, dict):
                raise ValueError
            if "magpie" not in providers:
                continue
            selected = validate_magpie(providers["magpie"])
        if selected is None:
            raise ValueError
        return selected
    except NativeExecError:
        raise
    except (OSError, ValueError, TypeError, RecursionError):
        raise NativeExecError(
            "Missing or invalid Magpie connection. Set default.magpie or override.magpie in "
            "~/.config/agent-tools/endpoints.json (owned file, mode 600) with exactly "
            "base_url (http(s)://host[:port]) and api_key (Gateway Key, empty only for loopback)."
        ) from None


def magpie_bypass(host):
    bypass = {}
    for name in ("NO_PROXY", "no_proxy"):
        targets = os.environ.get(name) or os.environ.get(name.swapcase(), "")
        if targets != "*" and host not in targets.split(","):
            targets = f"{targets},{host}" if targets else host
        bypass[name] = targets
    return bypass


def magpie_catalog(runtime, root, gateway_key, *, raw=False):
    claude = runtime == "claude"
    url = root + ("/v1/models" if claude else "/v1/codex/models")
    headers = b"anthropic-version: 2023-06-01\n" if claude else b"x-openai-actor-authorization: magpie\n"
    if claude and not raw:
        # Magpie serves the IDs used by /model only to Claude Code clients.
        headers += b"User-Agent: claude-cli/2.1.358 (external, cli)\n"
    token = gateway_key or (MAGPIE_CLAUDE_MARKER if claude else "")
    if token:
        headers += f"Authorization: Bearer {token}\n".encode("ascii")
    try:
        result = subprocess.run(
            ["curl", "-q", "--noproxy", "*", "--max-time", "4", "--max-filesize", "33554432",
             "--header", "@-", "--write-out", "%{http_code}", "--", url],
            env={"PATH": os.environ.get("PATH", os.defpath)}, input=headers,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=True)
        if result.stdout[-3:] != b"200":
            raise ValueError
        doc = read_json(result.stdout[:-3])
        rows = doc["data" if claude else "models"]
        if not isinstance(rows, list) or not rows:
            raise ValueError
        supported = {}
        visible = {}
        for row in rows:
            if not isinstance(row, dict) or any(not key.isprintable() for key in row):
                raise ValueError
            name = row["id" if claude else "slug"]
            if (not isinstance(name, str) or not 0 < len(name) <= 512 or not name.isprintable()
                    or name.startswith("-") or name.strip() != name or name in supported):
                raise ValueError
            supported[name] = row.get("supported_in_api", True) is True
            if "priority" in row and type(row["priority"]) is not int:
                raise ValueError
            if supported[name] and row.get("visibility", "list" if claude else None) == "list":
                visible[name] = row.get("priority", float("inf"))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, RecursionError):
        if claude and raw:
            raise NativeExecError(
                "Cannot verify the legacy raw model ID because the regular Magpie model list "
                "could not be read. Refusing to switch models automatically."
            ) from None
        raise NativeExecError("Cannot read the Magpie model list. Check that Magpie is running, "
                              "the address is reachable and the Gateway Key is valid.") from None
    if gateway_key and any(gateway_key in name for name in supported):
        raise NativeExecError("Unsafe Magpie model list. A model ID contains the Gateway Key.")
    return supported, visible


def saved_magpie_claude_model():
    directory = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        settings = read_json((directory / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    model = settings.get("model") if isinstance(settings, dict) else None
    return model if isinstance(model, str) else None


def magpie_model(runtime, root, gateway_key, explicit="", *, native=False, user_settings=True):
    """Preflight the selected gateway. Codex fetches its own full catalog."""
    supported, visible = magpie_catalog(runtime, root, gateway_key)
    if native:
        # Explicit native model flags win even if MAGPIE_MODEL is stale.
        return None
    model = explicit or os.environ.get("MAGPIE_MODEL")
    lookup = model
    if runtime == "claude":
        saved = saved_magpie_claude_model() if not model and user_settings else None
        lookup = model or saved
        if lookup and lookup not in supported:
            # Claude may save a context suffix. Use the base ID only for validation.
            alias = re.fullmatch(r"(anthropic/magpie-[0-9]+)(?:\[1[mM]\])?", lookup)
            if alias:
                lookup = alias.group(1)
            else:
                # Check legacy IDs verbatim. Only the Claude list supplies defaults.
                supported, _ = magpie_catalog(runtime, root, gateway_key, raw=True)
        if saved and supported.get(lookup):
            # Pass the original choice via --model so project settings cannot override it.
            return saved
    if model:
        if lookup not in supported:
            raise NativeExecError("Unknown Magpie model. Check --model or MAGPIE_MODEL against the gateway list.")
        if not supported[lookup]:
            raise NativeExecError("Unsupported Magpie model. Check --model or MAGPIE_MODEL against the gateway list.")
        return model
    # Stable minimum retains gateway order for ties and Claude's ordered list.
    if not visible:
        raise NativeExecError("No visible Magpie model. Specify --model or MAGPIE_MODEL.")
    return min(visible, key=visible.get)


def check_magpie_overrides(args):
    # A later native -c must not redirect the gateway credential or its catalog.
    for index, arg in enumerate(args):
        if arg == "--":
            break
        if arg in ("-c", "--config") and index + 1 < len(args):
            setting = args[index + 1]
        elif arg.startswith(("-c", "--config=")):
            setting = arg.removeprefix("--config=").removeprefix("-c").lstrip("=")
        else:
            continue
        field = setting.partition("=")[0].split(".")[0].strip().strip("'\"")
        if field in ("model_provider", "model_providers", "model_catalog_url", "model_catalog_json"):
            raise NativeExecError("magpie_codex manages provider and catalog settings from endpoints.json.")


def validate_magpie_card(card, *, legacy=False):
    # Codex writes model, effort and TUI preferences back to the active card.
    if (card.get("model_provider") != ("magpie" if legacy else MAGPIE_ID)
            or {"model_providers", "model_catalog_json", "model_catalog_url", "profiles", "profile"}.intersection(card)
            or not isinstance(card.get("tui", {}), dict)
            or any(not isinstance(card[k], str) or not card[k].strip()
                   for k in ("model", "model_reasoning_effort") if k in card)):
        raise ValueError("invalid Magpie card")


def validate_magpie_template(base):
    route = base["model_providers"][MAGPIE_ID]
    # TOML integers such as 0 compare equal to False in Python.
    if (route != MAGPIE_PROVIDER or route["supports_websockets"] is not False
            or route["requires_openai_auth"] is not False):
        raise ValueError("invalid Magpie provider")


def magpie_registry(text):
    """Select managed routes only. Other shared tables may belong to the user."""
    start = "# BEGIN code-is-cheap managed model providers"
    end = "# END code-is-cheap managed model providers"
    base = tomllib.loads(text)
    validate_magpie_template(base)
    if start not in text and end not in text:
        # A standalone registry does not establish ownership of other tables.
        return base, {MAGPIE_ID: MAGPIE_PROVIDER}
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) > text.index(end):
        raise ValueError("invalid registry markers")
    block = tomllib.loads(text.split(start, 1)[1].split(end, 1)[0])
    validate_magpie_template(block)
    if "magpie" in block["model_providers"]:
        raise ValueError("obsolete managed Magpie alias")
    return base, block["model_providers"]


def validate_magpie_app_route(route):
    """Recognize only a complete generated App route for one public gateway."""
    url = route["base_url"]
    if not isinstance(url, str) or not url.endswith("/v1"):
        raise ValueError("invalid gateway")
    root = url.removesuffix("/v1")
    # Use the same origin and loopback rules as discovery, without a credential.
    keyed = "env_key" in route
    validate_magpie({"base_url": root, "api_key": "present" if keyed else ""})
    expected = MAGPIE_PROVIDER | {"base_url": url, "model_catalog_url": url + "/codex/models"}
    if keyed:
        expected["env_key"] = "MAGPIE_API_KEY_" + hashlib.sha256(root.encode()).hexdigest()
    if (root.endswith("/") or route != expected or route["supports_websockets"] is not False
            or route["requires_openai_auth"] is not False):
        raise ValueError("unexpected Magpie App route")


MAGPIE_SYNC = "Run ./scripts/sync-agent-tools.sh and ./scripts/sync-codex-agent.sh, then source ~/.zshrc."


def magpie_codex(mode, explicit, args, app_home):
    try:
        home = Path(os.environ["CODEX_HOME"])
        base, _ = magpie_registry((home / "config.toml").read_text())
        card = home / "magpie.config.toml"
        info = card.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
        validate_magpie_card(tomllib.loads(card.read_text()))
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        raise NativeExecError("Missing or stale Magpie profile. " + MAGPIE_SYNC) from None
    if mode == "app" and not shutil.which("compose-codex-app-config.py"):
        raise NativeExecError("Missing Magpie App composer. " + MAGPIE_SYNC)
    root, key, host = magpie_connection()
    if mode != "app":
        check_magpie_overrides(args)
        if "model_catalog_json" in base or "model_catalog_url" in base:
            raise NativeExecError("Move shared model_catalog_json/model_catalog_url to its owning profile "
                                  "to use Magpie's native catalog.")
    model = magpie_model("codex", root, key, explicit, native=mode == "native")
    options = {"base_url": root + "/v1", "model_catalog_url": root + "/v1/codex/models"}
    bypass = magpie_bypass(host)
    env = {k: v for k, v in os.environ.items() if not k.startswith("MAGPIE_API_KEY")}
    env.update(bypass)
    if key:
        options["env_key"] = "MAGPIE_API_KEY"
        if mode == "app":
            # A late reader of another gateway's shared App config must find no matching key.
            options["env_key"] += "_" + hashlib.sha256(root.encode()).hexdigest()
    if mode == "app":
        # Pin the validated public template even if the shared file changes during discovery.
        if not app_home or not args:
            raise NativeExecError("Missing Magpie App launch arguments.")
        result = subprocess.run([
            "compose-codex-app-config.py", "--base", home / "config.toml",
            "--card", home / "magpie.config.toml", "--out", Path(app_home) / "config.toml",
            "--magpie-model", model, "--magpie-route", json.dumps(MAGPIE_PROVIDER | options),
        ], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            raise NativeExecError("Cannot compose Magpie App configuration. " + MAGPIE_SYNC)
        env["CODEX_HOME"] = env["CODEX_SQLITE_HOME"] = app_home
        # Let ChatGPT inherit the key from open's environment. A bare --env name clears it.
        flags = []
        for name, value in bypass.items():
            flags.extend(["--env", f"{name}={value}"])
        command = [args[0], *flags, *args[1:]]
    else:
        # The launcher positions -p after native subcommands such as exec/resume.
        pos = args.index("-p")
        flags = ["--model", model] if model else []
        for field, value in options.items():
            flags.extend(["-c", f"model_providers.{MAGPIE_ID}.{field}={json.dumps(value)}"])
        command = ["codex", *args[:pos], *flags, *args[pos:]]
    if key:
        env[options["env_key"]] = key
    exec_native(command, env)


def magpie_claude_settings(args):
    explicit = ""
    sources = "user"
    for index, arg in enumerate(args):
        if arg == "--":
            break
        option, equals, value = arg.partition("=")
        if option == "--settings":
            raise NativeExecError("magpie_claude manages --settings for credential isolation")
        if option not in ("--model", "--setting-sources"):
            continue
        if not equals and index + 1 < len(args):
            value = args[index + 1]
        if option == "--setting-sources":
            sources = value
        elif not value or value.startswith("-"):
            raise NativeExecError("Missing Magpie model for --model.")
        else:
            explicit = value
    root, key, host = magpie_connection()
    discovery = os.environ.get("CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY")
    model = magpie_model("claude", root, key, explicit, user_settings="user" in sources.split(","))
    if model and not (explicit or os.environ.get("MAGPIE_MODEL")):
        args = ["--model", model, *args]
        model = None
    # Leave /model, effort and model-specific limits to the client and gateway.
    return {
        **magpie_bypass(host),
        "ANTHROPIC_BASE_URL": root,
        **({"ANTHROPIC_MODEL": model} if model else {}),
        "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY": "0" if discovery == "0" else "1",
        # Claude can load these from settings.json after environment scrubbing.
        "ANTHROPIC_API_KEY": "",
        "ANTHROPIC_CUSTOM_HEADERS": "",
        "CLAUDE_CODE_USE_BEDROCK": "0",
        "CLAUDE_CODE_USE_VERTEX": "0",
        "CLAUDE_CODE_USE_FOUNDRY": "0",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_QUOTA_CHECK": "1",
        "DISABLE_NON_ESSENTIAL_MODEL_CALLS": "1",
    }, key or MAGPIE_CLAUDE_MARKER, args


def claude_connection_settings(provider, compact_window, max_context, api_timeout):
    snapshot = load_endpoints()
    value = connection(provider, "claude", snapshot, require_key=True)
    selected = magnitude_settings(value, "claude") if provider == "magnitude" else None
    model = selected["model"] if selected else value["upstream_model"]
    if selected:
        max_context = str(selected["context"])
        compact_window = str(selected["compact"])
    settings = {
        "ANTHROPIC_BASE_URL": value["base_url"],
        "ANTHROPIC_MODEL": model,
        "CLAUDE_CODE_AUTO_MODE_MODEL": auto_mode_model(snapshot, provider, "claude", model),
        **{
            name: model
            for name in [
                "ANTHROPIC_SMALL_FAST_MODEL",
                "ANTHROPIC_DEFAULT_SONNET_MODEL",
                "ANTHROPIC_DEFAULT_OPUS_MODEL",
                "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                "ANTHROPIC_DEFAULT_FABLE_MODEL",
                "CLAUDE_CODE_SUBAGENT_MODEL",
            ]
        },
        "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1",
        "CLAUDE_CODE_ENABLE_TODO_TOOLS": "1",
        "CLAUDE_CODE_DISABLE_AUTO_TITLE": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_SESSIONMETADATA": "1",
        "CLAUDE_CODE_DISABLE_QUOTA_CHECK": "1",
        "DISABLE_NON_ESSENTIAL_MODEL_CALLS": "1",
        "CLAUDE_CODE_EFFORT_LEVEL": "max",
        "CLAUDE_CODE_AUTO_COMPACT_WINDOW": compact_window,
    }
    if max_context:
        settings["CLAUDE_CODE_MAX_CONTEXT_TOKENS"] = max_context
    if api_timeout:
        settings["API_TIMEOUT_MS"] = api_timeout
    if selected:
        if selected["levels"]:
            settings["CLAUDE_CODE_EFFORT_LEVEL"] = selected["levels"][-1]
        else:
            # Leaving these unset lets Claude default to high effort and
            # adaptive thinking even on models without reasoning support.
            settings["CLAUDE_CODE_EFFORT_LEVEL"] = "auto"
            settings["MAX_THINKING_TOKENS"] = "0"
    return settings, value["api_key"]


def launch_claude(provider, args, compact_window, max_context, api_timeout, full_access=False):
    if full_access:
        for arg in args:
            if arg == "--":
                break
            if arg == "--restricted" or arg.split("=", 1)[0] in {"--settings", "--permission-mode"}:
                raise FullAccessConflict("--full-access conflicts with custom settings/permission mode/restricted mode")
    # The installed helper is also directly callable: enforce the same
    # credential boundary as the shell launcher before adding selected auth.
    credential_parts = (
        "KEY",
        "TOKEN",
        "SECRET",
        "PASSWORD",
        "CREDENTIAL",
        "AUTHORIZATION",
    )
    env = {
        name: content
        for name, content in os.environ.items()
        if not any(part in name.upper() for part in credential_parts)
        and name.upper() not in {
            "ANTHROPIC_CUSTOM_HEADERS", "SSH_AUTH_SOCK", "CLAUDE_CODE_AUTO_MODE_MODEL"
        }
    }
    if provider == "magpie":
        settings, token, args = magpie_claude_settings(args)
        env = {name: val for name, val in env.items()
               if not name.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_", "CLAUDE_CODE_SUBAGENT_MODEL"))
               and name != "CLAUDE_CODE_EFFORT_LEVEL"}
        env.update(settings)
        # Keep user/project preferences, while protecting host auth from saved env.
        env["CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST"] = "1"
    else:
        settings, token = claude_connection_settings(provider, compact_window, max_context, api_timeout)
        if provider == "magnitude":
            for name in settings:
                env.pop(name, None)
            # Magnitude 0.3.48 rejects Anthropic tool_reference blocks.
            env.setdefault("ENABLE_TOOL_SEARCH", "false")
    env["ANTHROPIC_AUTH_TOKEN"] = token
    document = {"env": settings}
    if provider == "magpie":
        # A saved helper can add x-api-key even with a Bearer token.
        document["apiKeyHelper"] = ""
    if full_access:
        document.update(sandbox={"enabled": False}, skipDangerousModePermissionPrompt=True)
        args = ["--permission-mode", "bypassPermissions", *args]
    exec_native(["claude", "--settings", json.dumps(document), *args], env)


def main(error_fd=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner-error-contract", action="store_true")
    parser.add_argument("--exec-native", action="store_true")
    parser.add_argument("--provider")
    parser.add_argument("--runtime", choices=["claude", "codex"])
    parser.add_argument(
        "--field", choices=["base_url", "upstream_model"], default="base_url"
    )
    for flag in ["check", "require-key", "initialize"]:
        parser.add_argument("--" + flag, action="store_true")
    parser.add_argument("--launch-claude")
    parser.add_argument("--magnitude-codex-options", action="store_true")
    parser.add_argument("--magpie-codex", choices=("app", "new", "native"))
    parser.add_argument("--magpie-model", default="")
    parser.add_argument("--magpie-app-home")
    parser.add_argument("--full-access", action="store_true")
    parser.add_argument("--compact-window", default="786432")
    parser.add_argument("--max-context", default="")
    parser.add_argument("--api-timeout", default="")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    try:
        args = parser.parse_args()
    except SystemExit:
        if error_fd is not None:
            os.write(error_fd, b"helper argument parsing failed before native exec; see stderr\n")
        raise
    # Connection queries intentionally return to the launcher during setup.
    # Only the terminal exec invocation owns the error handoff.
    if not (args.exec_native or args.launch_claude or args.magpie_codex):
        error_fd = None
    try:
        if args.runner_error_contract:
            print("pre-exec-error-v1")
        elif args.exec_native:
            command = args.args[1:] if args.args[:1] == ["--"] else args.args
            if not command:
                parser.error("native command required")
            exec_native(command, os.environ)
        elif args.initialize:
            initialize()
        elif args.check and (args.magnitude_codex_options or args.magpie_codex or args.launch_claude):
            parser.error("--check cannot be combined with launch options")
        elif args.magpie_codex:
            magpie_codex(args.magpie_codex, args.magpie_model,
                         args.args[1:] if args.args[:1] == ["--"] else args.args, args.magpie_app_home)
        elif args.magnitude_codex_options:
            value = connection("magnitude", "codex")
            options = magnitude_settings(value, "codex")
            for key, value in options.items():
                print(f"{key}={json.dumps(value, ensure_ascii=False)}")
        elif args.launch_claude:
            launch_claude(
                args.launch_claude,
                args.args[1:] if args.args[:1] == ["--"] else args.args,
                args.compact_window,
                args.max_context,
                args.api_timeout,
                args.full_access,
            )
        elif args.check and not args.provider:
            load_endpoints()
        else:
            if not args.provider or not args.runtime:
                parser.error("--provider and --runtime are required")
            value = connection(
                args.provider, args.runtime, require_key=args.require_key
            )
            if not args.check:
                print(value[args.field])
    except (NativeExecError, MagnitudeConfigError) as error:
        parser.exit(1, str(error) + "\n")
    except FullAccessConflict as error:
        parser.exit(2, str(error) + "\n")
    except (OSError, ValueError, KeyError, TypeError):
        parser.exit(
            1,
            "Cannot use connection settings; check JSON fields, mode 600 and selected api_key.\n",
        )
    finally:
        if error_fd is not None:
            os.write(error_fd, b"helper returned before native exec; see stderr for cause\n")


if __name__ == "__main__":
    # Error-only pipe: never send success or expose the descriptor to native tools.
    error_fd = os.environ.pop("AGENT_RUN_ERROR_FD", None)
    if error_fd is not None:
        error_fd = int(error_fd)
        os.set_inheritable(error_fd, False)
    main(error_fd)
