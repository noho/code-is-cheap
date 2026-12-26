#!/usr/bin/env python3
"""Resolve private default/override connections; sync never writes user data."""

import argparse
import copy
import json
import os
import re
import shutil
import stat
from pathlib import Path
from urllib.parse import urlsplit

FIELDS = {"base_url", "upstream_model", "api_key"}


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


def load_endpoints():
    """Return one effective snapshot, replacing whole runtime connections."""
    try:
        factory = factory_document()
        path = user_path()
        try:
            info = path.lstat()
        except FileNotFoundError:
            local = {"default": {}, "override": {}}
        else:
            if (
                not stat.S_ISREG(info.st_mode)
                or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_uid != os.getuid()
            ):
                raise ValueError(
                    "private file must be an owned regular file with mode 600"
                )
            local = read_json(path.read_text())
        local = validate_document(local, factory["default"])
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


def launch_claude(provider, args, compact_window, max_context, api_timeout, full_access=False):
    if full_access:
        for arg in args:
            if arg == "--":
                break
            if arg == "--restricted" or arg.split("=", 1)[0] in {"--settings", "--permission-mode"}:
                raise FullAccessConflict("--full-access conflicts with custom settings/permission mode/restricted mode")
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
    if selected:
        for name in settings:
            env.pop(name, None)
        # Magnitude 0.3.48 rejects Anthropic tool_reference blocks.
        env.setdefault("ENABLE_TOOL_SEARCH", "false")
    env["ANTHROPIC_AUTH_TOKEN"] = value["api_key"]
    document = {"env": settings}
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
    if not (args.exec_native or args.launch_claude):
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
        elif args.check and (args.magnitude_codex_options or args.launch_claude):
            parser.error("--check cannot be combined with launch options")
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
