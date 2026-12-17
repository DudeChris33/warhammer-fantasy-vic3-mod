"""PreToolUse hook: refuse a maestro create_board_item that carries no Horizon.

The board's Horizon column has slug `moscow` (purpose "horizon"); the standing
Operations board's has slug `horizon`. Items filed without one land in the
board's "No Horizon" group (2026-11-29: 37 items).
Covers direct calls and calls routed through invoke_tool. Exit 2 blocks the
call and hands stderr back to the agent.

Checked: a create on the configured board, and a create that names no board
(`project=` or `workspace=`, the filing paths of a workspace moved to projects).
Skipped: a create that names some other board, i.e. another workspace's.
"""
import json
import os
import sys

COLUMNS = ("moscow", "horizon")
ALLOWED = {"now", "next", "later", "wont"}


def as_dict(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return {}


def configured_board():
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        with open(os.path.join(root, ".claude", "maestro.json"), encoding="utf-8") as fh:
            return str(json.load(fh).get("board", ""))
    except (OSError, ValueError):
        return ""


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    tool = event.get("tool_name", "")
    args = event.get("tool_input") or {}

    if tool.endswith("__invoke_tool"):
        if args.get("name") != "create_board_item":
            return 0
        args = as_dict(args.get("arguments")) or {}
    elif not tool.endswith("__create_board_item"):
        return 0

    board = configured_board()
    named = str(args.get("board") or "")
    if board and named and named != board:
        return 0

    values = as_dict(args.get("values"))
    if values is None:
        return 0  # unparseable values: let the server report it
    if any(values.get(column) in ALLOWED for column in COLUMNS):
        return 0

    sys.stderr.write(
        "Blocked: every board item needs a Horizon. Add \"moscow\" to values "
        "(\"horizon\" on the Operations board): \"next\" (standard work) by "
        "default; \"now\" only when Chris says pick it up immediately; "
        "\"later\" for an idea he wants written down but not built yet. A "
        "sub-item takes its parent's horizon.\n"
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
