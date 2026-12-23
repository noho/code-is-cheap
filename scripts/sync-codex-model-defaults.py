#!/usr/bin/env python3
"""Sync Business model cards and the two app defaults in an independent Codex home."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import tempfile
import tomllib
from pathlib import Path


ASTRA_MODEL = "gpt-6.3-astra"
KEYS = ("model", "model_reasoning_effort")
ASSIGNMENT = re.compile(r"^\s*(model|model_reasoning_effort)\s*=")
SECTION = re.compile(r"^\s*\[")


def compose(original: str, card: str) -> str:
    current = tomllib.loads(original)
    values = tomllib.loads(card)
    if values != {"model": ASTRA_MODEL, "model_reasoning_effort": "high"}:
        raise ValueError("business defaults must use the gpt-6-astra high card")

    lines = original.splitlines(keepends=True)
    header_end = next((i for i, line in enumerate(lines) if SECTION.match(line)), len(lines))
    seen: set[str] = set()
    for i in range(header_end):
        match = ASSIGNMENT.match(lines[i])
        if match:
            key = match.group(1)
            lines[i] = f"{key} = {json.dumps(values[key])}\n"
            seen.add(key)

    missing = [f"{key} = {json.dumps(values[key])}\n" for key in KEYS if key not in seen]
    if missing:
        if header_end and not lines[header_end - 1].endswith("\n"):
            lines[header_end - 1] += "\n"
        lines[header_end:header_end] = missing
    result = "".join(lines)
    parsed = tomllib.loads(result)
    if any(parsed.get(key) != value for key, value in values.items()):
        raise ValueError("could not set top-level business model defaults")
    if any(parsed.get(key) != value for key, value in current.items() if key not in KEYS):
        raise ValueError("sync would change unrelated business settings")
    return result


def require_business_home(home: Path) -> None:
    personal = Path.home() / ".codex"
    if (home.parent.is_symlink() or home.is_symlink() or not home.is_dir()
            or (personal.exists() and home.samefile(personal))):
        raise ValueError(f"business home must be an independent directory: {home}")


def read_target(path: Path) -> str | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"config must be an existing regular file without links: {path}")
    return path.read_text()


def sync(config: Path, card: Path) -> bool:
    require_business_home(config.parent)
    original = read_target(config)
    if original is None:
        raise ValueError(f"config must be an existing regular file: {config}")
    result = compose(original, card.read_text())
    if result == original:
        return False

    mode = stat.S_IMODE(config.stat().st_mode)
    replace(config, original, result, mode)
    return True


def replace(config: Path, original: str | None, result: str, mode: int) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".config.toml.", dir=config.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w") as stream:
            stream.write(result)
            stream.flush()
            os.fsync(stream.fileno())
        if read_target(config) != original:
            raise ValueError(f"config changed during sync; retry: {config}")
        os.replace(tmp_name, config)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def sync_business(config: Path, profiles: Path) -> bool:
    home = config.parent
    require_business_home(home)
    cards = {}
    for suffix, effort in (("", "high"), ("-x", "xhigh"), ("-max", "max")):
        source = profiles / f"gpt-6-astra{suffix}" / "config.toml"
        values = tomllib.loads(source.read_text())
        if values != {"model": ASTRA_MODEL, "model_reasoning_effort": effort}:
            raise ValueError(f"unexpected Astra card: {source}")
        dest = home / f"business{suffix}.config.toml"
        original = read_target(dest)
        if original and tomllib.loads(original).keys() - set(KEYS):
            raise ValueError(f"refusing to overwrite unrelated settings in {dest}")
        result = "".join(f"{key} = {json.dumps(values[key])}\n" for key in KEYS)
        if original != result or stat.S_IMODE(dest.stat().st_mode) != 0o600:
            cards[dest] = (original, result)
    changed = sync(config, profiles / "gpt-6-astra/config.toml")
    for dest, (original, result) in cards.items():
        replace(dest, original, result, 0o600)
    return changed or bool(cards)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--profiles", type=Path)
    source.add_argument("--card", type=Path, help="update only the app defaults")
    args = parser.parse_args()
    try:
        changed = sync(args.config, args.card) if args.card else sync_business(args.config, args.profiles)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as exc:
        parser.error(str(exc))
    print(f"{'synced' if changed else 'already current'} business model settings: {args.config}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
