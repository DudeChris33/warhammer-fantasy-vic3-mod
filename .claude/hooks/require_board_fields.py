"""PreToolUse hook: every maestro board item keeps a Horizon and a Stage.

Blocks
- a create_board_item whose values lack a valid Horizon or a valid Stage;
- an update_board_item whose values clear either one (null or "").

The Horizon column has slug `moscow` on the region boards and `horizon` on the
work boards (Bugs, Operations); the Stage column is `stage` on every board.
Items without one land in the board's "No Horizon" group (2026-11-29: 37
items) or in no stage column at all (2026-12-17: 7 without a horizon, 12
without a stage, fixed by hand).
Covers direct calls and calls routed through invoke_tool. Exit 2 blocks the
call and hands stderr back to the agent.

Checked: a create on the configured board, and a create that names no board
(`project=` or `workspace=`, the filing paths of a workspace moved to projects).
Skipped: a create that names some other board, i.e. another workspace's.
Items filed by a person in the Maestro web app never pass through here.
"""
import json
import os
import sys

HORIZON_COLUMNS = ("moscow", "horizon")
HORIZONS = {"now", "next", "later", "wont"}
STAGE_COLUMN = "stage"
STAGES = {"inbox", "accepted", "planned", "building", "review", "done", "parked", "rejected"}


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


def check_create(args):
    board = configured_board()
    named = str(args.get("board") or "")
    if board and named and named != board:
        return []
    values = as_dict(args.get("values"))
    if values is None:
        return []  # unparseable values: let the server report it
    missing = []
    if not any(values.get(column) in HORIZONS for column in HORIZON_COLUMNS):
        missing.append(
            "a Horizon: \"moscow\" (\"horizon\" on Bugs and Operations) = \"next\" "
            "(standard work) by default; \"now\" only when Chris says pick it up "
            "immediately; \"later\" for an idea he wants written down but not "
            "built yet. A sub-item takes its parent's horizon"
        )
    if values.get(STAGE_COLUMN) not in STAGES:
        missing.append(
            "a Stage: \"stage\" = \"inbox\" for new work (\"done\" for a born-done "
            "history item)"
        )
    return missing


def check_update(args):
    values = as_dict(args.get("values"))
    if not values:
        return []
    cleared = [
        column
        for column in HORIZON_COLUMNS + (STAGE_COLUMN,)
        if column in values and values[column] in (None, "")
    ]
    if cleared:
        return ["its " + " and ".join(cleared) + " (this update would clear it; set a value instead)"]
    return []


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    tool = event.get("tool_name", "")
    args = event.get("tool_input") or {}

    name = tool.rsplit("__", 1)[-1]
    if name == "invoke_tool":
        name = args.get("name")
        args = as_dict(args.get("arguments")) or {}

    if name == "create_board_item":
        problems = check_create(args)
    elif name == "update_board_item":
        problems = check_update(args)
    else:
        return 0
    if not problems:
        return 0

    sys.stderr.write(
        "Blocked: every board item needs a Horizon and a Stage. Missing "
        + "; ".join(problems)
        + ".\n"
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
