# Roblox Studio Agent Bridge

Local bridge for driving Roblox Studio through a Studio plugin.

## Windows Quick Start

1. Install Python 3.
2. Double-click `install_plugin_windows.bat`, or install the plugin manually:
   ```bat
   python bridge\install_plugin.py
   ```
3. Restart Roblox Studio.
4. Double-click `run_bridge_windows.bat` and keep that window open.
5. Allow Roblox Studio plugin access to `http://127.0.0.1:37641` if prompted.
6. Optional: double-click `check_bridge_windows.bat` to verify the server and plugin.

Verify the connection:

```bat
python bridge\send_command.py --wait doctor
```

The result should include `pluginVersion = "0.4.2"`.

## macOS/Linux Quick Start

```sh
python3 bridge/install_plugin.py
python3 bridge/server.py
python3 bridge/send_command.py wait-plugin
python3 bridge/send_command.py --wait doctor
```

## Architecture

- `bridge/server.py` runs an HTTP server on `127.0.0.1:37641`.
- `bridge/send_command.py` enqueues JSON commands for the plugin.
- `plugin/src/StudioAgentBridge.server.luau` runs inside Roblox Studio as a local plugin.
- The plugin polls the local server with `HttpService` and executes allowlisted edit commands.

Roblox Studio must allow the plugin to access `http://127.0.0.1:37641` when prompted.

## Build Plugin

```sh
rojo build plugin.project.json -o StudioAgentBridge.rbxm
```

## Run Server

```sh
python3 bridge/server.py
```

## Send Commands

```sh
python3 bridge/send_command.py --wait ping
python3 bridge/send_command.py server-status
python3 bridge/send_command.py wait-plugin
python3 bridge/send_command.py --wait doctor
python3 bridge/send_command.py list-queue
python3 bridge/send_command.py list-results --limit 10
python3 bridge/send_command.py --wait --output snapshots/place.json snapshot --path game --max-depth 3
python3 bridge/send_command.py --dry-run create-part --name PreviewOnly
python3 bridge/send_command.py --wait get-tree --path game --max-depth 2
python3 bridge/send_command.py --wait ensure-folder --path ReplicatedStorage/Remotes
python3 bridge/send_command.py --wait upsert-instance --class RemoteFunction --parent ReplicatedStorage/Remotes --name RollAura
python3 bridge/send_command.py create-part --name BridgePart --position 0 8 0 --size 4 1 4 --color 255 80 80
python3 bridge/send_command.py upsert-script --class ModuleScript --parent ServerScriptService --name AgentTest --source 'return { ok = true }'
python3 bridge/send_command.py --wait get-source --path ServerScriptService/AgentTest
python3 bridge/send_command.py --wait get-properties --path Workspace/Baseplate --properties Name Position Size Color
python3 bridge/send_command.py --wait find-instances --root StarterPlayer --name Client --max-results 10
python3 bridge/send_command.py --dry-run sync-project --project ../roblox-codex-demo/default.project.json
python3 bridge/send_command.py --wait sync-project --project ../roblox-codex-demo/default.project.json
python3 bridge/send_command.py --wait get-logs --limit 25
python3 bridge/send_command.py clear-queue
python3 bridge/send_command.py clear-results
python3 bridge/send_command.py --wait play-test --duration 3 --log-limit 100
python3 bridge/send_command.py --wait create-basic-gui --name RNGGui --button-text Roll
```

## Package for Sharing

Build the plugin, then create a ZIP package:

```sh
rojo build plugin.project.json -o StudioAgentBridge.rbxm
python3 bridge/make_release_zip.py
```

Windows users can double-click `make_release_zip_windows.bat`.

When duplicate names exist, qualify a path segment with a class name:

```sh
python3 bridge/send_command.py --wait get-children --path 'StarterPlayer.StarterPlayerScripts.Client<Folder>'
```

## Supported Commands

Local bridge utility commands:

- `server-status`
- `wait-plugin`
- `list-queue`
- `list-results`
- `wait-result`
- `clear-queue`
- `clear-results`

Studio commands:

- `ping`
- `status`
- `doctor`
- `snapshot`
- `create_instance`
- `upsert_instance`
- `ensure_folder`
- `find_instances`
- `set_properties`
- `set_attributes`
- `rename_instance`
- `move_instance`
- `duplicate_instance`
- `delete_instance` (requires `confirm = "DELETE"`)
- `delete_instances_matching` (requires `confirm = "DELETE_MATCHES"`)
- `upsert_script`
- `set_source`
- `get_source`
- `add_tag`
- `remove_tag`
- `get_tags`
- `select`
- `get_selection`
- `get_children`
- `get_descendants`
- `get_tree`
- `get_properties`
- `get_attributes`
- `get_logs`
- `clear_logs`
- `start_play`
- `pause_play`
- `stop_play`
- `play_test`
- `batch`

Mutating commands are wrapped with Studio undo waypoints. Destructive commands exist only behind
an explicit confirmation payload and should still require user confirmation before use.
