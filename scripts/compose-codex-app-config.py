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
import hashlib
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
        card = tomllib.loads(card_text)
        if (not magpie_model or card.get("model_provider") != "magpie"
                or {"model_providers", "model_catalog_json", "model_catalog_url"}.intersection(card)):
            raise ValueError("expected the Magpie card and a selected model")
        expected = json.loads(magpie_route or "{}")
        if (not isinstance(expected, dict) or not isinstance(expected.get("base_url"), str)
                or not expected["base_url"].endswith("/v1")
                or expected.get("model_catalog_url") != expected["base_url"] + "/codex/models"):
            raise ValueError("expected a public Magpie route")
        root = expected["base_url"].removesuffix("/v1")
        if ("env_key" in expected
                and expected["env_key"] != "MAGPIE_API_KEY_" + hashlib.sha256(root.encode()).hexdigest()):
            raise ValueError("expected a gateway-specific Magpie environment variable")
        # Replace the entire previous route, including old auth and nested tables.
        section = "model_providers.magpie"
        base_sections = {k: v for k, v in base_sections.items() if not k.startswith(section + ".")}
        options = {k: json.dumps(expected[k]) for k in ("base_url", "model_catalog_url", "env_key") if k in expected}
        shared_sections[section] = apply_scalars(shared_sections[section], options)
        # The CLI's saved model, effort and UI preferences belong to its own home.
        card_sections = {}
        overrides = {"model_provider": '"magpie"', "model": json.dumps(magpie_model, ensure_ascii=False)}
        # These inherited scalar overrides shadow the provider's live catalog.
        stale = {"model_catalog_json", "model_catalog_url", "model_context_window", "model_auto_compact_token_limit"}
        if bootstrap:
            stale.add("model_reasoning_effort")
        base_header = "\n".join(line for line in base_header.splitlines()
                                if not ((m := KEY_RE.match(line.strip())) and m[1] in stale))
    else:
        card_header, card_sections = split_sections(card_text)
        overrides = scalar_overrides(card_header)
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
        provider = actual["model_providers"]["magpie"]
        if (actual.get("model_provider") != "magpie" or actual.get("model") != magpie_model
                or stale.intersection(actual) or provider != expected
                or provider["supports_websockets"] is not False or provider["requires_openai_auth"] is not False):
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
    shared_text = shared_path.read_text()
    bootstrap = not out_path.exists()
    base_text = shared_text if bootstrap else out_path.read_text()
    card_text = Path(args.card).read_text()

    try:
        text = compose_text(shared_text, base_text, card_text, args.card, args.magnitude_options, args.magpie_model,
                            magpie_route=args.magpie_route, bootstrap=bootstrap)
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        if args.magpie_model is not None:
            ap.error("Cannot safely compose Magpie App configuration.")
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
