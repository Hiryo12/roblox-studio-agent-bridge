#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import zipfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VERSION_SOURCE = ROOT / "bridge" / "server.py"
PACKAGE_FILES = [
    "StudioAgentBridge.rbxm",
    "README.md",
    "INSTALL_WINDOWS_KO.txt",
    "SECURITY.md",
    "CHANGELOG.md",
    "run_bridge_windows.bat",
    "check_bridge_windows.bat",
    "install_plugin_windows.bat",
    "make_release_zip_windows.bat",
    "run_bridge_macos.sh",
    "plugin.project.json",
    "selene.toml",
    "bridge/server.py",
    "bridge/send_command.py",
    "bridge/install_plugin.py",
    "bridge/make_release_zip.py",
    "plugin/src/StudioAgentBridge.server.luau",
]


def read_version() -> str:
    text = VERSION_SOURCE.read_text(encoding="utf-8")
    match = re.search(r'BRIDGE_VERSION\s*=\s*"([^"]+)"', text)

    if not match:
        raise RuntimeError(f"Could not find BRIDGE_VERSION in {VERSION_SOURCE}")

    return match.group(1)


def make_release_zip(output_dir: Path, name: str | None) -> Path:
    version = read_version()
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive_name = name or f"StudioAgentBridge-v{version}-windows-{timestamp}.zip"
    archive_path = output_dir / archive_name
    package_root = f"StudioAgentBridge-v{version}"

    output_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative_name in PACKAGE_FILES:
            source = ROOT / relative_name

            if not source.exists():
                raise FileNotFoundError(f"Package file not found: {source}")

            archive.write(source, f"{package_root}/{relative_name}")

    return archive_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a shareable Studio Agent Bridge ZIP package.")
    parser.add_argument("--output-dir", default=str(ROOT), help="Directory that receives the ZIP package.")
    parser.add_argument("--name", help="Explicit ZIP filename.")
    args = parser.parse_args()

    archive_path = make_release_zip(Path(args.output_dir).expanduser().resolve(), args.name)
    print(f"Created {archive_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
