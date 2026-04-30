#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import platform
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PLUGIN = ROOT / "StudioAgentBridge.rbxm"


def candidate_plugin_dirs() -> list[Path]:
    system = platform.system()
    home = Path.home()
    candidates: list[Path] = []

    if system == "Windows":
        local_app_data = os.environ.get("LOCALAPPDATA")

        if local_app_data:
            candidates.append(Path(local_app_data) / "Roblox" / "Plugins")

        candidates.append(home / "Documents" / "Roblox" / "Plugins")
    elif system == "Darwin":
        candidates.append(home / "Documents" / "Roblox" / "Plugins")
        candidates.append(home / "Library" / "Application Support" / "Roblox" / "Plugins")
    else:
        candidates.append(home / "Roblox" / "Plugins")

    return candidates


def resolve_plugins_dir(explicit_path: str | None) -> Path:
    if explicit_path:
        return Path(explicit_path).expanduser().resolve()

    candidates = candidate_plugin_dirs()

    for candidate in candidates:
        if candidate.exists():
            return candidate

    return candidates[0]


def install_plugin(source: Path, plugins_dir: Path, dry_run: bool) -> Path:
    if not source.exists():
        raise FileNotFoundError(f"Plugin file not found: {source}")

    target = plugins_dir / source.name

    if dry_run:
        return target

    plugins_dir.mkdir(parents=True, exist_ok=True)

    if target.exists():
        backup = target.with_name(target.name + ".bak")
        shutil.copy2(target, backup)

    shutil.copy2(source, target)

    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Install StudioAgentBridge.rbxm into the local Roblox Plugins folder.")
    parser.add_argument("--source", default=str(DEFAULT_PLUGIN), help="Path to StudioAgentBridge.rbxm.")
    parser.add_argument("--plugins-dir", help="Override the Roblox Studio local Plugins folder.")
    parser.add_argument("--dry-run", action="store_true", help="Print the target path without copying.")
    args = parser.parse_args()

    source = Path(args.source).expanduser().resolve()
    plugins_dir = resolve_plugins_dir(args.plugins_dir)
    target = install_plugin(source, plugins_dir, args.dry_run)

    if args.dry_run:
        print(f"Would install {source} to {target}")
    else:
        print(f"Installed {source} to {target}")
        print("Restart Roblox Studio to load the plugin.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
