#!/usr/bin/env python3
"""Compose a desktop-app CODEX_HOME config from the shared base + a model card.

The ChatGPT desktop app reads `$CODEX_HOME/config.toml` in full and has no `-p`
card layering (app instances are launched via `open`, not `codex app`), so each
managed app instance gets its own real directory whose config is the shared
base text with the agent's model-card keys overlaid (card wins).

The overlay is textual and idempotent: re-running refreshes card-owned top-level
keys and the shared base's provider registry while preserving anything else in
the destination (including state the app has written since).

Usage:
  compose-codex-app-config.py --base ~/.codex/config.toml \
    --card ~/.codex/kimi.config.toml --out <app-home>/config.toml
  compose-codex-app-config.py --business-tier business-x
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import secrets
import stat
import sys
import tempfile
import tomllib
from contextlib import ExitStack, suppress
from pathlib import Path

SECTION_RE = re.compile(r"^\[([^\]]+)\]\s*$")
KEY_RE = re.compile(r"^([A-Za-z0-9_]+)\s*=")


def split_sections(text: str) -> tuple[str, dict[str, str]]:
    """Split TOML text into (header, {section_name: section_text})."""
    header_lines: list[str] = []
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        m = SECTION_RE.match(line.strip())
        if m:
            name = m.group(1)
            current = name
            sections.setdefault(name, []).append(line)
        elif current is None:
            header_lines.append(line)
        else:
            sections[current].append(line)
    return "\n".join(header_lines), {k: "\n".join(v) for k, v in sections.items()}


def scalar_overrides(card_header: str) -> dict[str, str]:
    """Top-level `key = value` assignments from the card header (comments skipped)."""
    out: dict[str, str] = {}
    for line in card_header.splitlines():
        m = KEY_RE.match(line.strip())
        if m:
            out[m.group(1)] = line.strip()[len(m.group(1)) :].lstrip()[1:].strip()
    return out


def apply_scalars(header: str, overrides: dict[str, str]) -> str:
    lines = header.splitlines()
    seen: set[str] = set()
    for i, line in enumerate(lines):
        m = KEY_RE.match(line.strip())
        if m and m.group(1) in overrides:
            lines[i] = f"{m.group(1)} = {overrides[m.group(1)]}"
            seen.add(m.group(1))
    missing = [f"{k} = {v}" for k, v in overrides.items() if k not in seen]
    return "\n".join(lines + missing)


def compose_text(shared_text: str, base_text: str, card_text: str, card_name: str,
                 magnitude_options: str | None = None, magpie_model: str | None = None,
                 *, magpie_route: str | None = None, bootstrap: bool = False) -> str:
    base_header, base_sections = split_sections(base_text)
    _, shared_sections = split_sections(shared_text)

    if magpie_model is not None:
        # Use the launcher's exact card, origin and auth contract, including when
        # re-reading the shared config after gateway discovery.
        helper = Path(__file__).resolve().with_name("agent-endpoint.py")
        spec = importlib.util.spec_from_file_location("app_endpoint", helper)
        endpoint = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(endpoint)
        endpoint.validate_magpie_card(tomllib.loads(card_text))
        shared, _ = endpoint.magpie_registry(shared_text)
        provider_id = endpoint.MAGPIE_ID
        expected = json.loads(magpie_route or "{}")
        endpoint.validate_magpie_app_route(expected)
        if not magpie_model:
            raise ValueError("expected a selected model")

        # Only a dedicated App's selected, generated route may be retired or
        # refreshed. Never infer ownership from the table name alone.
        previous = tomllib.loads(base_text)
        routes = previous.setdefault("model_providers", {})
        if not bootstrap:
            selected = previous.get("model_provider")
            legacy = routes.get("magpie")
            if (selected != "magpie" and isinstance(legacy, dict)
                    and legacy.get("http_headers") == endpoint.MAGPIE_PROVIDER["http_headers"]
                    and legacy != shared["model_providers"].get("magpie")):
                raise ValueError("unselected legacy Magpie route")
            if selected == "magpie":
                if provider_id in routes or not isinstance(previous.get("model"), str) or not previous["model"]:
                    raise ValueError("ambiguous Magpie App providers")
                endpoint.validate_magpie_app_route(routes.pop("magpie"))
                del base_sections["model_providers.magpie"]
            elif provider_id in routes:
                if selected != provider_id:
                    raise ValueError("conflicting Magpie App provider")
                endpoint.validate_magpie_app_route(routes[provider_id])
            elif selected == provider_id:
                raise ValueError("missing Magpie App provider")

        section = f"model_providers.{provider_id}"
        options = {k: json.dumps(expected[k]) for k in ("base_url", "model_catalog_url", "env_key") if k in expected}
        shared_sections[section] = apply_scalars(shared_sections[section], options)
        # The CLI's saved model, effort and UI preferences belong to its own home.
        card_sections = {}
        overrides = {"model_provider": json.dumps(provider_id), "model": json.dumps(magpie_model, ensure_ascii=False)}
        # These inherited scalar overrides shadow the provider's live catalog.
        stale = {"model_catalog_json", "model_catalog_url", "model_context_window", "model_auto_compact_token_limit"}
        if bootstrap:
            stale.add("model_reasoning_effort")
        base_header = "\n".join(line for line in base_header.splitlines()
                                if not ((m := KEY_RE.match(line.strip())) and m[1] in stale))
    else:
        card_header, card_sections = split_sections(card_text)
        overrides = scalar_overrides(card_header)
        if "model_providers.mpgate" in shared_sections:
            # Other App homes get the inert registry template. A new managed
            # ID must not displace an existing private route in those homes.
            shared_routes = tomllib.loads(shared_text)["model_providers"]
            local_routes = tomllib.loads(base_text).get("model_providers", {})
            if ("mpgate" in tomllib.loads(card_text).get("model_providers", {})
                    or ("mpgate" in local_routes and local_routes["mpgate"] != shared_routes["mpgate"])):
                raise ValueError("conflicting model_providers.mpgate in App configuration")
    if magnitude_options:
        options = tomllib.loads(magnitude_options)
        allowed = {"model", "model_context_window", "model_auto_compact_token_limit",
                   "model_catalog_json", "model_reasoning_effort"}
        if set(options) - allowed or not isinstance(options.get("model"), str):
            raise ValueError("invalid Magnitude model options")
        if "model_reasoning_effort" not in options:
            # Do not inherit another profile's effort on a non-reasoning model.
            base_header = "\n".join(line for line in base_header.splitlines()
                                    if not re.match(r"^\s*model_reasoning_effort\s*=", line))
            overrides.pop("model_reasoning_effort", None)
        overrides.update({k: json.dumps(v, ensure_ascii=False) for k, v in options.items()})
    header = apply_scalars(base_header, overrides)
    for name, body in shared_sections.items():
        if name.startswith("model_providers."):
            # A private magpie route (including subtables) belongs to its home.
            # Never reintroduce the retired alias during a legacy upgrade.
            if "magpie" in tomllib.loads(f"[{name}]")["model_providers"]:
                continue
            base_sections[name] = body
    for name, body in card_sections.items():
        if name.startswith("model_providers."):
            # During an upgrade the installed card may still use the old format.
            # Its model_provider ID may be shared by gateway variants, so keep
            # the old card's route until sync-codex-agent.sh replaces the card.
            base_sections[name] = body
            print(f"warning: legacy provider table in {card_name}; re-sync Codex cards", file=sys.stderr)

    parts = [header.rstrip()]
    parts += [body.rstrip() for body in base_sections.values()]
    text = "\n\n".join(p for p in parts if p) + "\n"
    if magpie_model is not None:
        # Quoted keys or commented table headers can evade the textual replacement.
        actual = tomllib.loads(text)
        routes.update({k: v for k, v in shared["model_providers"].items() if k != "magpie"})
        routes[provider_id] = expected
        for key in stale:
            previous.pop(key, None)
        previous.update(model_provider=provider_id, model=magpie_model)
        endpoint.validate_magpie_app_route(actual["model_providers"][provider_id])
        if actual != previous:
            raise ValueError("unsafe Magpie App configuration")
    return text


def check_private(info: os.stat_result, name: str) -> None:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"expected an independent regular file: {name}")
    if name == "auth.json" and not info.st_size:
        raise ValueError("empty Business auth.json")


def read_private(directory: int, name: str) -> bytes:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        check_private(info, name)
        data = stream.read()
        if len(data) != info.st_size:
            raise ValueError(f"file changed while reading: {name}")
        return data


def publish_private(directory: int, name: str, data: bytes, *, replace: bool) -> None:
    # Publish only complete files. A login created concurrently always wins.
    tmp = f".{name}.{secrets.token_hex(12)}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(fd)
        if replace:
            os.replace(tmp, name, src_dir_fd=directory, dst_dir_fd=directory)
        else:
            os.link(tmp, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
    finally:
        with suppress(FileNotFoundError):
            os.unlink(tmp, dir_fd=directory)


def compose_business(tier: str) -> Path:
    # Pin each directory before touching the next component, including on first use.
    with ExitStack() as stack:
        def directory(parent: int | None, name: str, *, create: bool = False) -> int:
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=parent)
                except FileExistsError:
                    pass
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, fd)
            return fd

        root_path = Path.home() / ".codex-agent"
        root = directory(None, str(root_path))
        source = directory(root, "business")
        shared = read_private(source, "config.toml").decode()
        card_name = f"{tier}.config.toml"
        card = read_private(source, card_name).decode()
        app_home = root_path
        app = root
        for component in ("app-data", tier, "home"):
            app = directory(app, component, create=True)
            app_home /= component
        try:
            base = read_private(app, "config.toml").decode()
        except FileNotFoundError:
            base = shared
        text = compose_text(shared, base, card, card_name)
        settings = tomllib.loads(text)
        expected = tomllib.loads(card)
        effort = "xhigh" if tier == "business-x" else "max"
        if (expected.get("model_reasoning_effort") != effort or not expected.get("model")
                or any(settings.get(k) != v for k, v in expected.items())):
            raise ValueError(f"invalid {card_name}, run sync-codex-agent.sh")

        # An existing login belongs to the app. Only inspect its metadata.
        try:
            check_private(os.stat("auth.json", dir_fd=app, follow_symlinks=False), "auth.json")
        except FileNotFoundError:
            auth = read_private(source, "auth.json")
            publish_private(app, "auth.json", auth, replace=False)
        publish_private(app, "config.toml", text.encode(), replace=True)
        return app_home


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--base", help="shared-home base config.toml")
    ap.add_argument("--card", help="model card to overlay")
    ap.add_argument("--out", help="destination config.toml (composed app home)")
    selection = ap.add_mutually_exclusive_group()
    selection.add_argument("--magnitude-options", help="launcher-selected Magnitude TOML settings")
    selection.add_argument("--magpie-model", help="initial model for the shared Magpie App home")
    ap.add_argument("--magpie-route", help="expected public Magpie provider including route overrides")
    ap.add_argument("--business-tier", choices=("business-x", "business-max"),
                    help="compose from the Business account and seed a private app login")
    args = ap.parse_args()
    if args.magpie_route and not args.magpie_model:
        ap.error("--magpie-route requires --magpie-model")
    if args.business_tier:
        if any((args.base, args.card, args.out, args.magnitude_options, args.magpie_model)):
            ap.error("--business-tier uses fixed Business paths and its own model card")
        try:
            print(compose_business(args.business_tier))
        except (OSError, ValueError) as exc:
            ap.error(f"{args.business_tier}: {exc}")
        return 0
    if not all((args.base, args.card, args.out)):
        ap.error("expected --base, --card and --out")

    out_path = Path(args.out)
    shared_path = Path(args.base)
    if not shared_path.is_file():
        ap.error(f"shared base config missing: {shared_path}; run sync-codex-agent.sh")
    if args.magpie_model is not None:
        relative = ".codex-agent/app-data/magpie/home/config.toml"
        if (out_path != Path.home() / relative or out_path.resolve() != Path.home().resolve() / relative
                or out_path.resolve() == shared_path.resolve()):
            ap.error("Expected the dedicated Magpie App home.")
    shared_text = shared_path.read_text()
    bootstrap = not out_path.exists()
    base_text = shared_text if bootstrap else out_path.read_text()
    card_text = Path(args.card).read_text()

    try:
        text = compose_text(shared_text, base_text, card_text, args.card, args.magnitude_options, args.magpie_model,
                            magpie_route=args.magpie_route, bootstrap=bootstrap)
    except (ValueError, KeyError, TypeError, RecursionError, OSError, AttributeError) as exc:
        if args.magpie_model is not None:
            ap.error("Cannot safely compose Magpie App configuration. Run sync-agent-tools.sh and sync-codex-agent.sh.")
        ap.error(str(exc))
    if args.magnitude_options:
        tomllib.loads(text)
    if args.magnitude_options or args.magpie_model:
        with tempfile.NamedTemporaryFile(mode="w", dir=out_path.parent, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(text)
                f.close()
                os.replace(tmp, out_path)
            finally:
                tmp.unlink(missing_ok=True)
    else:
        out_path.write_text(text)
    print(f"composed {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
