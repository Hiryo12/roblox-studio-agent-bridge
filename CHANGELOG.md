# Changelog

## 0.4.2

- Added bridge server status reporting at `/status`.
- Added plugin polling detection so users can tell whether Roblox Studio is connected.
- Added CLI helper commands: `server-status`, `wait-plugin`, `list-queue`, `list-results`, `wait-result`, `clear-queue`, and `clear-results`.
- Added `bridge/install_plugin.py` to install `StudioAgentBridge.rbxm` into the local Roblox Plugins folder.
- Added `install_plugin_windows.bat` for double-click plugin installation on Windows.
- Added `bridge/make_release_zip.py` and `make_release_zip_windows.bat` for repeatable ZIP packaging.
- Added `check_bridge_windows.bat` for Windows users to verify server and plugin connectivity.
- Added `run_bridge_macos.sh` for macOS users.
- Added a local-origin guard for browser-originated POST requests to the bridge server.

## 0.4.1

- Enabled automatic plugin polling on Studio startup.
- Added direct Rojo project synchronization through `sync-project`.
- Added typed path segments such as `Client<Folder>` for duplicate-name handling.
