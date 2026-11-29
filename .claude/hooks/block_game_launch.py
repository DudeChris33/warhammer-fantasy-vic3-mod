"""PreToolUse hook: no AI starts Victoria 3 or its launcher.

Only humans launch the game (Chris, 2026-11-29): no Claude session, sub-agent,
Maestro agent or other AI. A session that launched it on its
own, after a deploy, started a second copy while Chris was in the map editor;
the editor ran out of memory and crashed. core.md's build gate used to say
"launch Victoria 3", which is how it happened.

Blocks a Bash/PowerShell command that runs victoria3.exe or the Paradox
launcher, or opens the game through Steam (app id 529340), and a computer-use
open_application of the game (which starts a second copy when one is running).
Queries stay allowed: Get-Process, tasklist, Win32_Process filters, reading
logs. Exit 2 blocks the call and hands stderr back to the agent.
"""
import json
import re
import sys

APP_ID = "529340"

EXE = r"(?:victoria3|dowser)\.exe"
# A segment whose command IS the exe: optional call operator, then the path
# (quoted, or unquoted without spaces) ending in the exe name.
RUN_EXE = re.compile(
    rf"^\s*(?:&\s*)?(?:\"[^\"]*\b{EXE}\"|'[^']*\b{EXE}'|[^\s\"']*\b{EXE})(?:\s|$)",
    re.IGNORECASE,
)
# A launcher verb with the exe anywhere after it in the same segment.
VERB_EXE = re.compile(
    rf"\b(?:start|Start-Process|saps|Invoke-Item|ii|explorer(?:\.exe)?|cmd(?:\.exe)?\s+/c)\b.*\b{EXE}",
    re.IGNORECASE,
)
STEAM = re.compile(rf"steam://(?:rungameid|run|launch)/{APP_ID}|-applaunch\s+{APP_ID}", re.IGNORECASE)
# Read-only process queries mention the exe name without running it.
QUERY = re.compile(
    r"\b(?:Get-Process|Get-CimInstance|Get-WmiObject|tasklist|Stop-Process|taskkill|Wait-Process)\b",
    re.IGNORECASE,
)

MESSAGE = (
    "Blocked: only humans launch Victoria 3, its launcher or the map editor; no AI "
    "does (Chris, 2026-11-29). "
    "Deploy if your task allows it, then hand the in-game check to Chris: say what to "
    "load and what to look at, and move the item to review with the check listed.\n"
)


def launches(command: str) -> bool:
    if STEAM.search(command):
        return True
    for segment in re.split(r"[;\n|]|&&", command):
        if QUERY.search(segment):
            continue
        if RUN_EXE.search(segment) or VERB_EXE.search(segment):
            return True
    return False


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    tool = event.get("tool_name", "")
    args = event.get("tool_input") or {}

    if tool in ("Bash", "PowerShell"):
        if launches(str(args.get("command", ""))):
            sys.stderr.write(MESSAGE)
            return 2
        return 0

    if tool.endswith("open_application"):
        app = str(args.get("app") or args.get("application") or args.get("name") or "")
        if re.search(r"victoria|paradox launcher", app, re.IGNORECASE):
            sys.stderr.write(MESSAGE)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
