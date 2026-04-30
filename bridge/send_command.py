#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


DEFAULT_URL = "http://127.0.0.1:37641"
CLIENT_VERSION = "0.4.2"
PROTOCOL_VERSION = 3

SERVICE_NAMES = {
    "Workspace",
    "Players",
    "Lighting",
    "MaterialService",
    "ReplicatedFirst",
    "ReplicatedStorage",
    "ServerScriptService",
    "ServerStorage",
    "StarterGui",
    "StarterPack",
    "StarterPlayer",
    "Teams",
    "SoundService",
    "Chat",
    "TextChatService",
}

DEFAULT_CHILD_CLASSES = {
    ("StarterPlayer", "StarterPlayerScripts"): "StarterPlayerScripts",
    ("StarterPlayer", "StarterCharacterScripts"): "StarterCharacterScripts",
}

COLOR_PROPERTIES = {
    "Ambient",
    "BackgroundColor3",
    "BorderColor3",
    "Color",
    "FogColor",
    "OutdoorAmbient",
    "TextColor3",
    "TextStrokeColor3",
}

VECTOR3_PROPERTIES = {
    "Orientation",
    "Position",
    "Rotation",
    "Size",
}

ENUM_PROPERTIES = {
    "Material": "Material",
    "Technology": "Technology",
}

SCRIPT_EXTENSIONS = (
    (".server.luau", "Script"),
    (".server.lua", "Script"),
    (".client.luau", "LocalScript"),
    (".client.lua", "LocalScript"),
    (".luau", "ModuleScript"),
    (".lua", "ModuleScript"),
)


def post_json(url: str, payload: dict[str, Any], path: str = "/enqueue") -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{url}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def get_json(url: str, path: str, query: dict[str, str] | None = None) -> dict[str, Any]:
    encoded_query = ""

    if query:
        encoded_query = "?" + urllib.parse.urlencode(query)

    with urllib.request.urlopen(f"{url}{path}{encoded_query}", timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for_result(url: str, command_id: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        response = get_json(url, "/result", {"id": command_id})
        result = response.get("result")

        if result:
            return result

        time.sleep(0.25)

    raise TimeoutError(f"Timed out waiting for command result: {command_id}")


def wait_for_plugin_poll(url: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        status = get_json(url, "/status")

        if status.get("pluginPolling"):
            return status

        time.sleep(0.25)

    raise TimeoutError("Timed out waiting for the Studio plugin to poll the bridge")


def value_color(values: list[int]) -> dict[str, Any]:
    return {"$type": "Color3", "mode": "rgb", "value": values}


def value_vector(values: list[float]) -> dict[str, Any]:
    return {"$type": "Vector3", "value": values}


def value_vector2(values: list[float]) -> dict[str, Any]:
    return {"$type": "Vector2", "value": values}


def value_udim2(values: list[float]) -> dict[str, Any]:
    return {"$type": "UDim2", "value": values}


def value_cframe(values: list[float]) -> dict[str, Any]:
    return {"$type": "CFrame", "value": values}


def read_json_arg(value: str) -> Any:
    if value == "-":
        return json.loads(sys.stdin.read())

    return json.loads(value)


def typed_segment(name: str, class_name: str | None = None) -> str:
    if not class_name or name in SERVICE_NAMES:
        return name

    return f"{name}<{class_name}>"


def plain_segment(segment: str) -> str:
    return segment.split("<", 1)[0]


def join_path(segments: list[str]) -> str:
    return ".".join(segments)


def script_class_and_name(path: Path) -> tuple[str, str] | None:
    file_name = path.name

    for suffix, class_name in SCRIPT_EXTENSIONS:
        if file_name.endswith(suffix):
            return class_name, file_name[: -len(suffix)]

    return None


def convert_rojo_property(property_name: str, value: Any) -> Any:
    if isinstance(value, list):
        if property_name in COLOR_PROPERTIES and len(value) == 3:
            return {"$type": "Color3", "value": value}

        if property_name in VECTOR3_PROPERTIES and len(value) == 3:
            return value_vector(value)

        if property_name == "CFrame":
            return value_cframe(value)

    if isinstance(value, str) and property_name in ENUM_PROPERTIES:
        return {"$type": "Enum", "enumType": ENUM_PROPERTIES[property_name], "name": value}

    return value


def convert_rojo_properties(properties: dict[str, Any] | None) -> dict[str, Any]:
    return {
        property_name: convert_rojo_property(property_name, value)
        for property_name, value in (properties or {}).items()
    }


def add_file_sync_commands(commands: list[dict[str, Any]], parent_segments: list[str], fs_path: Path) -> None:
    if fs_path.is_file():
        script_info = script_class_and_name(fs_path)

        if script_info:
            class_name, name = script_info
            commands.append(
                {
                    "type": "upsert_script",
                    "payload": {
                        "className": class_name,
                        "parent": join_path(parent_segments),
                        "name": name,
                        "source": fs_path.read_text(encoding="utf-8"),
                        "select": False,
                    },
                }
            )

        return

    if not fs_path.is_dir():
        return

    for child in sorted(fs_path.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())):
        if child.name.startswith("."):
            continue

        if child.is_dir():
            folder_segments = parent_segments + [typed_segment(child.name, "Folder")]
            commands.append(
                {
                    "type": "upsert_instance",
                    "payload": {
                        "className": "Folder",
                        "parent": join_path(parent_segments),
                        "name": child.name,
                        "select": False,
                    },
                }
            )
            add_file_sync_commands(commands, folder_segments, child)
        else:
            add_file_sync_commands(commands, parent_segments, child)


def add_project_tree_commands(
    commands: list[dict[str, Any]],
    project_root: Path,
    node: dict[str, Any],
    path_segments: list[str],
) -> None:
    properties = convert_rojo_properties(node.get("$properties"))

    if path_segments and properties:
        commands.append(
            {
                "type": "set_properties",
                "payload": {
                    "path": join_path(path_segments),
                    "properties": properties,
                    "ignorePropertyErrors": True,
                },
            }
        )

    rojo_path = node.get("$path")
    if rojo_path:
        add_file_sync_commands(commands, path_segments, project_root / rojo_path)

    for child_name, child_node in node.items():
        if child_name.startswith("$"):
            continue

        if not isinstance(child_node, dict):
            continue

        if not path_segments and child_node.get("$className") == "DataModel":
            add_project_tree_commands(commands, project_root, child_node, [])
            continue

        class_name = child_node.get("$className")
        child_segments = path_segments + [child_name]

        if not path_segments and child_name in SERVICE_NAMES:
            add_project_tree_commands(commands, project_root, child_node, child_segments)
            continue

        if not class_name:
            parent_name = plain_segment(path_segments[-1]) if path_segments else ""
            class_name = DEFAULT_CHILD_CLASSES.get((parent_name, child_name), "Folder")

        parent_path = join_path(path_segments) if path_segments else "game"
        commands.append(
            {
                "type": "upsert_instance",
                "payload": {
                    "className": class_name,
                    "parent": parent_path,
                    "name": child_name,
                    "properties": convert_rojo_properties(child_node.get("$properties")),
                    "select": False,
                    "ignorePropertyErrors": True,
                },
            }
        )

        add_project_tree_commands(
            commands,
            project_root,
            child_node,
            path_segments + [typed_segment(child_name, class_name)],
        )


def build_sync_project_command(project_path: Path) -> dict[str, Any]:
    project_root = project_path.parent
    project = json.loads(project_path.read_text(encoding="utf-8"))
    tree = project.get("tree")

    if not isinstance(tree, dict):
        raise ValueError("Project file is missing a tree object")

    commands: list[dict[str, Any]] = []
    add_project_tree_commands(commands, project_root, tree, [])

    return {
        "type": "batch",
        "payload": {
            "stopOnError": True,
            "commands": commands,
        },
    }


def command_from_args(args: argparse.Namespace) -> dict[str, Any]:
    if args.command == "ping":
        return {"type": "ping", "payload": {}}

    if args.command in {"status", "doctor"}:
        return {"type": args.command, "payload": {}}

    if args.command == "snapshot":
        payload: dict[str, Any] = {
            "path": args.path,
            "maxDepth": args.max_depth,
            "maxChildren": args.max_children,
            "includeSource": args.include_source,
        }

        if args.properties:
            payload["properties"] = args.properties

        return {
            "type": "snapshot",
            "payload": payload,
        }

    if args.command == "create-instance":
        return {
            "type": "create_instance",
            "payload": {
                "className": args.class_name,
                "parent": args.parent,
                "name": args.name,
                "properties": read_json_arg(args.properties_json),
                "select": args.select,
            },
        }

    if args.command == "create-part":
        return {
            "type": "create_instance",
            "payload": {
                "className": "Part",
                "parent": args.parent,
                "name": args.name,
                "properties": {
                    "Anchored": args.anchored,
                    "Position": value_vector(args.position),
                    "Size": value_vector(args.size),
                    "Color": value_color(args.color),
                },
                "select": True,
            },
        }

    if args.command == "upsert-instance":
        return {
            "type": "upsert_instance",
            "payload": {
                "className": args.class_name,
                "parent": args.parent,
                "name": args.name,
                "properties": read_json_arg(args.properties_json),
                "select": args.select,
            },
        }

    if args.command == "upsert-script":
        source = args.source
        if args.source_file:
            source = Path(args.source_file).read_text(encoding="utf-8")

        return {
            "type": "upsert_script",
            "payload": {
                "className": args.class_name,
                "parent": args.parent,
                "name": args.name,
                "source": source,
                "select": True,
            },
        }

    if args.command == "ensure-folder":
        return {
            "type": "ensure_folder",
            "payload": {
                "path": args.path,
                "select": args.select,
            },
        }

    if args.command == "set-properties":
        return {
            "type": "set_properties",
            "payload": {
                "path": args.path,
                "properties": read_json_arg(args.properties_json),
            },
        }

    if args.command == "set-attributes":
        return {
            "type": "set_attributes",
            "payload": {
                "path": args.path,
                "attributes": read_json_arg(args.attributes_json),
            },
        }

    if args.command == "get-attributes":
        return {
            "type": "get_attributes",
            "payload": {
                "path": args.path,
            },
        }

    if args.command == "rename-instance":
        return {
            "type": "rename_instance",
            "payload": {
                "path": args.path,
                "name": args.name,
                "select": args.select,
            },
        }

    if args.command == "move-instance":
        return {
            "type": "move_instance",
            "payload": {
                "path": args.path,
                "parent": args.parent,
                "select": args.select,
            },
        }

    if args.command == "duplicate-instance":
        return {
            "type": "duplicate_instance",
            "payload": {
                "path": args.path,
                "parent": args.parent,
                "name": args.name,
                "select": args.select,
            },
        }

    if args.command == "delete-instance":
        return {
            "type": "delete_instance",
            "payload": {
                "path": args.path,
                "confirm": args.confirm,
            },
        }

    if args.command == "get-source":
        return {
            "type": "get_source",
            "payload": {
                "path": args.path,
            },
        }

    if args.command == "set-source":
        source = args.source
        if args.source_file:
            source = Path(args.source_file).read_text(encoding="utf-8")

        return {
            "type": "set_source",
            "payload": {
                "path": args.path,
                "source": source,
                "select": args.select,
            },
        }

    if args.command == "add-tag":
        return {
            "type": "add_tag",
            "payload": {
                "path": args.path,
                "tag": args.tag,
            },
        }

    if args.command == "remove-tag":
        return {
            "type": "remove_tag",
            "payload": {
                "path": args.path,
                "tag": args.tag,
            },
        }

    if args.command == "get-tags":
        return {
            "type": "get_tags",
            "payload": {
                "path": args.path,
            },
        }

    if args.command == "select":
        return {
            "type": "select",
            "payload": {
                "paths": args.paths,
            },
        }

    if args.command == "get-selection":
        return {
            "type": "get_selection",
            "payload": {},
        }

    if args.command == "get-descendants":
        return {
            "type": "get_descendants",
            "payload": {
                "path": args.path,
                "maxResults": args.max_results,
                "includeRoot": args.include_root,
                "includeAttributes": args.include_attributes,
                "includeTags": args.include_tags,
                "includeSourceLength": args.include_source_length,
                "filters": read_json_arg(args.filters_json),
            },
        }

    if args.command == "find-instances":
        return {
            "type": "find_instances",
            "payload": {
                "root": args.root,
                "name": args.name,
                "nameContains": args.name_contains,
                "className": args.class_name,
                "isA": args.is_a,
                "tag": args.tag,
                "pathContains": args.path_contains,
                "maxResults": args.max_results,
                "includeRoot": args.include_root,
                "includeAttributes": args.include_attributes,
                "includeTags": args.include_tags,
                "includeSourceLength": args.include_source_length,
            },
        }

    if args.command == "get-children":
        return {
            "type": "get_children",
            "payload": {
                "path": args.path,
            },
        }

    if args.command == "get-tree":
        return {
            "type": "get_tree",
            "payload": {
                "path": args.path,
                "maxDepth": args.max_depth,
                "maxChildren": args.max_children,
            },
        }

    if args.command == "get-properties":
        return {
            "type": "get_properties",
            "payload": {
                "path": args.path,
                "properties": args.properties,
            },
        }

    if args.command == "get-logs":
        return {
            "type": "get_logs",
            "payload": {
                "limit": args.limit,
            },
        }

    if args.command == "clear-logs":
        return {
            "type": "clear_logs",
            "payload": {},
        }

    if args.command == "start-play":
        return {
            "type": "start_play",
            "payload": {
                "clearLogs": args.clear_logs,
            },
        }

    if args.command == "pause-play":
        return {
            "type": "pause_play",
            "payload": {},
        }

    if args.command == "stop-play":
        return {
            "type": "stop_play",
            "payload": {
                "includeLogs": args.include_logs,
                "logLimit": args.log_limit,
            },
        }

    if args.command == "play-test":
        return {
            "type": "play_test",
            "payload": {
                "duration": args.duration,
                "logLimit": args.log_limit,
            },
        }

    if args.command == "create-basic-gui":
        root_path = f"{args.parent}/{args.name}"
        frame_path = f"{root_path}/MainFrame"

        return {
            "type": "batch",
            "payload": {
                "stopOnError": True,
                "commands": [
                    {
                        "type": "upsert_instance",
                        "payload": {
                            "className": "ScreenGui",
                            "parent": args.parent,
                            "name": args.name,
                            "properties": {
                                "ResetOnSpawn": False,
                                "IgnoreGuiInset": True,
                            },
                        },
                    },
                    {
                        "type": "upsert_instance",
                        "payload": {
                            "className": "Frame",
                            "parent": root_path,
                            "name": "MainFrame",
                            "properties": {
                                "AnchorPoint": value_vector2([0.5, 0.5]),
                                "Position": value_udim2([0.5, 0, 0.5, 0]),
                                "Size": value_udim2([0, args.width, 0, args.height]),
                                "BackgroundColor3": value_color(args.color),
                            },
                        },
                    },
                    {
                        "type": "upsert_instance",
                        "payload": {
                            "className": "TextButton",
                            "parent": frame_path,
                            "name": "PrimaryButton",
                            "properties": {
                                "Position": value_udim2([0.5, -80, 1, -58]),
                                "Size": value_udim2([0, 160, 0, 44]),
                                "Text": args.button_text,
                                "TextScaled": True,
                                "BackgroundColor3": value_color([255, 255, 255]),
                            },
                            "select": True,
                        },
                    },
                ],
            },
        }

    if args.command == "batch-file":
        data = json.loads(Path(args.path).read_text(encoding="utf-8"))

        if isinstance(data, list):
            return {
                "type": "batch",
                "payload": {
                    "commands": data,
                    "stopOnError": args.stop_on_error,
                },
            }

        return data

    if args.command == "sync-project":
        return build_sync_project_command(Path(args.project).resolve())

    if args.command == "delete-matching":
        return {
            "type": "delete_instances_matching",
            "payload": {
                "parent": args.parent,
                "filters": {
                    "name": args.name,
                    "nameContains": args.name_contains,
                    "className": args.class_name,
                    "isA": args.is_a,
                    "tag": args.tag,
                    "pathContains": args.path_contains,
                },
                "includeRoot": args.include_root,
                "maxDeletes": args.max_deletes,
                "confirm": args.confirm,
            },
        }

    if args.command == "raw":
        return read_json_arg(args.json)

    raise ValueError(f"Unknown command: {args.command}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Queue a command for the Studio Agent Bridge.")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--wait", action="store_true", help="Wait for Studio to execute the command.")
    parser.add_argument("--timeout", type=float, default=10.0, help="Seconds to wait with --wait.")
    parser.add_argument("--dry-run", action="store_true", help="Print the command JSON without enqueueing it.")
    parser.add_argument("--output", help="Write the Studio result data to a JSON file. Implies --wait.")

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("ping")

    subparsers.add_parser("status")
    subparsers.add_parser("doctor")

    subparsers.add_parser("server-status", help="Show bridge server status without enqueueing a Studio command.")
    wait_plugin = subparsers.add_parser("wait-plugin", help="Wait until the Studio plugin is polling the bridge.")
    wait_plugin.add_argument("--timeout", dest="plugin_timeout", type=float)
    subparsers.add_parser("list-queue", help="Show pending local bridge commands.")
    list_results = subparsers.add_parser("list-results", help="Show recent local bridge results.")
    list_results.add_argument("--limit", type=int, default=20)
    wait_result = subparsers.add_parser("wait-result", help="Wait for a specific command result by id.")
    wait_result.add_argument("id")
    wait_result.add_argument("--timeout", dest="result_timeout", type=float)
    subparsers.add_parser("clear-queue", help="Clear pending local bridge commands.")
    subparsers.add_parser("clear-results", help="Clear local bridge result history.")

    snapshot = subparsers.add_parser("snapshot")
    snapshot.add_argument("--path", default="game")
    snapshot.add_argument("--max-depth", type=int, default=4)
    snapshot.add_argument("--max-children", type=int, default=100)
    snapshot.add_argument("--include-source", action=argparse.BooleanOptionalAction, default=False)
    snapshot.add_argument("--properties", nargs="+")

    create_instance = subparsers.add_parser("create-instance")
    create_instance.add_argument("--class", dest="class_name", required=True)
    create_instance.add_argument("--parent", default="Workspace")
    create_instance.add_argument("--name", required=True)
    create_instance.add_argument("--properties-json", default="{}")
    create_instance.add_argument("--select", action=argparse.BooleanOptionalAction, default=True)

    create_part = subparsers.add_parser("create-part")
    create_part.add_argument("--parent", default="Workspace")
    create_part.add_argument("--name", default="AgentPart")
    create_part.add_argument("--position", nargs=3, type=float, default=[0, 6, 0])
    create_part.add_argument("--size", nargs=3, type=float, default=[4, 1, 4])
    create_part.add_argument("--color", nargs=3, type=int, default=[255, 80, 80])
    create_part.add_argument("--anchored", action=argparse.BooleanOptionalAction, default=True)

    upsert_instance = subparsers.add_parser("upsert-instance")
    upsert_instance.add_argument("--class", dest="class_name", required=True)
    upsert_instance.add_argument("--parent", default="Workspace")
    upsert_instance.add_argument("--name", required=True)
    upsert_instance.add_argument("--properties-json", default="{}")
    upsert_instance.add_argument("--select", action=argparse.BooleanOptionalAction, default=True)

    upsert_script = subparsers.add_parser("upsert-script")
    upsert_script.add_argument("--class", dest="class_name", default="Script")
    upsert_script.add_argument("--parent", default="ServerScriptService")
    upsert_script.add_argument("--name", required=True)
    upsert_script.add_argument("--source", default="")
    upsert_script.add_argument("--source-file")

    ensure_folder = subparsers.add_parser("ensure-folder")
    ensure_folder.add_argument("--path", required=True)
    ensure_folder.add_argument("--select", action=argparse.BooleanOptionalAction, default=False)

    set_properties = subparsers.add_parser("set-properties")
    set_properties.add_argument("--path", required=True)
    set_properties.add_argument("--properties-json", required=True)

    set_attributes = subparsers.add_parser("set-attributes")
    set_attributes.add_argument("--path", required=True)
    set_attributes.add_argument("--attributes-json", required=True)

    get_attributes = subparsers.add_parser("get-attributes")
    get_attributes.add_argument("--path", required=True)

    rename_instance = subparsers.add_parser("rename-instance")
    rename_instance.add_argument("--path", required=True)
    rename_instance.add_argument("--name", required=True)
    rename_instance.add_argument("--select", action=argparse.BooleanOptionalAction, default=True)

    move_instance = subparsers.add_parser("move-instance")
    move_instance.add_argument("--path", required=True)
    move_instance.add_argument("--parent", required=True)
    move_instance.add_argument("--select", action=argparse.BooleanOptionalAction, default=True)

    duplicate_instance = subparsers.add_parser("duplicate-instance")
    duplicate_instance.add_argument("--path", required=True)
    duplicate_instance.add_argument("--parent")
    duplicate_instance.add_argument("--name")
    duplicate_instance.add_argument("--select", action=argparse.BooleanOptionalAction, default=True)

    delete_instance = subparsers.add_parser("delete-instance")
    delete_instance.add_argument("--path", required=True)
    delete_instance.add_argument("--confirm", required=True)

    get_source = subparsers.add_parser("get-source")
    get_source.add_argument("--path", required=True)

    set_source = subparsers.add_parser("set-source")
    set_source.add_argument("--path", required=True)
    set_source.add_argument("--source", default="")
    set_source.add_argument("--source-file")
    set_source.add_argument("--select", action=argparse.BooleanOptionalAction, default=True)

    add_tag = subparsers.add_parser("add-tag")
    add_tag.add_argument("--path", required=True)
    add_tag.add_argument("--tag", required=True)

    remove_tag = subparsers.add_parser("remove-tag")
    remove_tag.add_argument("--path", required=True)
    remove_tag.add_argument("--tag", required=True)

    get_tags = subparsers.add_parser("get-tags")
    get_tags.add_argument("--path", required=True)

    select = subparsers.add_parser("select")
    select.add_argument("paths", nargs="+")

    subparsers.add_parser("get-selection")

    get_descendants = subparsers.add_parser("get-descendants")
    get_descendants.add_argument("--path", default="game")
    get_descendants.add_argument("--max-results", type=int, default=500)
    get_descendants.add_argument("--include-root", action=argparse.BooleanOptionalAction, default=False)
    get_descendants.add_argument("--include-attributes", action=argparse.BooleanOptionalAction, default=False)
    get_descendants.add_argument("--include-tags", action=argparse.BooleanOptionalAction, default=False)
    get_descendants.add_argument("--include-source-length", action=argparse.BooleanOptionalAction, default=True)
    get_descendants.add_argument("--filters-json", default="{}")

    find_instances = subparsers.add_parser("find-instances")
    find_instances.add_argument("--root", default="game")
    find_instances.add_argument("--name")
    find_instances.add_argument("--name-contains")
    find_instances.add_argument("--class", dest="class_name")
    find_instances.add_argument("--is-a")
    find_instances.add_argument("--tag")
    find_instances.add_argument("--path-contains")
    find_instances.add_argument("--max-results", type=int, default=200)
    find_instances.add_argument("--include-root", action=argparse.BooleanOptionalAction, default=False)
    find_instances.add_argument("--include-attributes", action=argparse.BooleanOptionalAction, default=False)
    find_instances.add_argument("--include-tags", action=argparse.BooleanOptionalAction, default=False)
    find_instances.add_argument("--include-source-length", action=argparse.BooleanOptionalAction, default=True)

    get_children = subparsers.add_parser("get-children")
    get_children.add_argument("--path", default="game")

    get_tree = subparsers.add_parser("get-tree")
    get_tree.add_argument("--path", default="game")
    get_tree.add_argument("--max-depth", type=int, default=3)
    get_tree.add_argument("--max-children", type=int, default=80)

    get_properties = subparsers.add_parser("get-properties")
    get_properties.add_argument("--path", required=True)
    get_properties.add_argument("--properties", nargs="+", required=True)

    get_logs = subparsers.add_parser("get-logs")
    get_logs.add_argument("--limit", type=int, default=50)

    subparsers.add_parser("clear-logs")

    start_play = subparsers.add_parser("start-play")
    start_play.add_argument("--clear-logs", action=argparse.BooleanOptionalAction, default=True)

    subparsers.add_parser("pause-play")

    stop_play = subparsers.add_parser("stop-play")
    stop_play.add_argument("--include-logs", action=argparse.BooleanOptionalAction, default=True)
    stop_play.add_argument("--log-limit", type=int, default=100)

    play_test = subparsers.add_parser("play-test")
    play_test.add_argument("--duration", type=float, default=3)
    play_test.add_argument("--log-limit", type=int, default=100)

    create_basic_gui = subparsers.add_parser("create-basic-gui")
    create_basic_gui.add_argument("--parent", default="StarterGui")
    create_basic_gui.add_argument("--name", default="AgentGui")
    create_basic_gui.add_argument("--width", type=int, default=360)
    create_basic_gui.add_argument("--height", type=int, default=220)
    create_basic_gui.add_argument("--color", nargs=3, type=int, default=[30, 34, 42])
    create_basic_gui.add_argument("--button-text", default="Roll")

    batch_file = subparsers.add_parser("batch-file")
    batch_file.add_argument("path")
    batch_file.add_argument("--stop-on-error", action=argparse.BooleanOptionalAction, default=True)

    sync_project = subparsers.add_parser("sync-project")
    sync_project.add_argument(
        "--project",
        default="default.project.json",
        help="Path to a Rojo project file. Upserts mapped scripts and folders without requiring the Rojo Studio UI.",
    )

    delete_matching = subparsers.add_parser("delete-matching")
    delete_matching.add_argument("--parent", required=True)
    delete_matching.add_argument("--name")
    delete_matching.add_argument("--name-contains")
    delete_matching.add_argument("--class", dest="class_name")
    delete_matching.add_argument("--is-a")
    delete_matching.add_argument("--tag")
    delete_matching.add_argument("--path-contains")
    delete_matching.add_argument("--include-root", action=argparse.BooleanOptionalAction, default=False)
    delete_matching.add_argument("--max-deletes", type=int, default=1)
    delete_matching.add_argument("--confirm", required=True)

    raw = subparsers.add_parser("raw")
    raw.add_argument("json")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "server-status":
        try:
            print(json.dumps(get_json(args.url, "/status"), indent=2))
        except urllib.error.URLError as error:
            print(f"Failed to reach bridge server: {error}", file=sys.stderr)
            return 1

        return 0

    if args.command == "wait-plugin":
        timeout = args.plugin_timeout if args.plugin_timeout is not None else args.timeout

        try:
            status = wait_for_plugin_poll(args.url, timeout)
        except (TimeoutError, urllib.error.URLError) as error:
            print(f"Failed to detect Studio plugin: {error}", file=sys.stderr)
            return 1

        print(json.dumps(status, indent=2))
        return 0

    if args.command == "list-queue":
        try:
            print(json.dumps(get_json(args.url, "/queue"), indent=2))
        except urllib.error.URLError as error:
            print(f"Failed to reach bridge server: {error}", file=sys.stderr)
            return 1

        return 0

    if args.command == "list-results":
        try:
            print(json.dumps(get_json(args.url, "/results", {"limit": str(args.limit)}), indent=2))
        except urllib.error.URLError as error:
            print(f"Failed to reach bridge server: {error}", file=sys.stderr)
            return 1

        return 0

    if args.command == "wait-result":
        timeout = args.result_timeout if args.result_timeout is not None else args.timeout

        try:
            print(json.dumps(wait_for_result(args.url, args.id, timeout), indent=2))
        except (TimeoutError, urllib.error.URLError) as error:
            print(f"Failed to find command result: {error}", file=sys.stderr)
            return 1

        return 0

    if args.command == "clear-queue":
        try:
            print(json.dumps(post_json(args.url, {}, "/admin/clear-queue"), indent=2))
        except urllib.error.URLError as error:
            print(f"Failed to reach bridge server: {error}", file=sys.stderr)
            return 1

        return 0

    if args.command == "clear-results":
        try:
            print(json.dumps(post_json(args.url, {}, "/admin/clear-results"), indent=2))
        except urllib.error.URLError as error:
            print(f"Failed to reach bridge server: {error}", file=sys.stderr)
            return 1

        return 0

    command = command_from_args(args)

    envelope = {
        "clientVersion": CLIENT_VERSION,
        "protocolVersion": PROTOCOL_VERSION,
        "command": command,
    }

    if args.dry_run:
        print(json.dumps(envelope, indent=2))
        return 0

    try:
        health = get_json(args.url, "/health")

        if health.get("protocolVersion") != PROTOCOL_VERSION:
            print(
                "Protocol mismatch: "
                f"client={PROTOCOL_VERSION}, bridge={health.get('protocolVersion')}",
                file=sys.stderr,
            )
            return 1

        response = post_json(args.url, command)
    except urllib.error.URLError as error:
        print(f"Failed to reach bridge server: {error}", file=sys.stderr)
        return 1

    print(json.dumps(response, indent=2))

    if args.wait or args.output:
        command_id = response["command"]["id"]

        try:
            result = wait_for_result(args.url, command_id, args.timeout)
        except (TimeoutError, urllib.error.URLError) as error:
            print(f"Failed to get command result: {error}", file=sys.stderr)
            return 1

        print(json.dumps({"result": result}, indent=2))

        if args.output:
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(result.get("data"), indent=2) + "\n", encoding="utf-8")

        if not result.get("ok"):
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
