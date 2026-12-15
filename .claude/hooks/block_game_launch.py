"""PreToolUse hook: no AI starts Victoria 3 or its launcher, except main's startup check.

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

The one exception (Chris, 2026-12-15, #13977): `startup_check.ps1` at the repo
root, run alone in one fixed command shape, and only while the file is the
unedited copy committed on `main`. A command that runs any other .ps1, .py,
.bat or .cmd file has that file read, and a launch line in it blocks the call,
so an agent cannot write its own launcher. This is a tripwire, not a sandbox.
"""
import json
import os
import re
import subprocess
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

# In a script file any line naming the exe or the Steam app counts, whatever the
# verb (Popen, os.startfile, ShellExecute...), unless it is a process query.
SCRIPT_LAUNCH = re.compile(rf"\b{EXE}|\b{APP_ID}\b", re.IGNORECASE)
SCRIPT_FILE = re.compile(
    r"\"([^\"]+\.(?:ps1|py|bat|cmd))\"|'([^']+\.(?:ps1|py|bat|cmd))'|([^\s\"';&|<>()]+\.(?:ps1|py|bat|cmd))(?![\w.])",
    re.IGNORECASE,
)

# Commands that run the script file named after them. A file only named (git add,
# cat, a diff) is not read.
INTERPRETERS = {
    "python", "python3", "py", "pythonw", "powershell", "pwsh", "cmd", "bash", "sh",
    "start", "start-process", "saps", "invoke-item", "ii",
}

STARTUP_CHECK = "startup_check.ps1"
# The only command shape that may run it: a fresh -NoProfile PowerShell (a profile could
# redefine cmdlets with no trace in the repo), nothing chained before or after.
APPROVED = re.compile(
    r"^\s*(?:powershell|pwsh)(?:\.exe)?\s+-NoProfile\s+-ExecutionPolicy\s+Bypass\s+-File\s+"
    r"\.[\\/]startup_check\.ps1(?:\s+-(?:SetBaseline|SelfTest))?\s*$",
    re.IGNORECASE,
)

MESSAGE = (
    "Blocked: only humans launch Victoria 3, its launcher or the map editor; no AI "
    "does (Chris, 2026-11-29). "
    "The one exception is the startup check: run `powershell -NoProfile -ExecutionPolicy Bypass "
    "-File .\\startup_check.ps1` alone from the repo root, on main's copy (#13977). "
    "Otherwise deploy if your task allows it, then hand the in-game check to Chris: say what to "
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


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", cwd, *args], capture_output=True, text=True, timeout=20
    )


def startup_check_refusal(cwd: str):
    """None when cwd/startup_check.ps1 is main's unedited copy at the repo root, else why not."""
    if not cwd or not os.path.isfile(os.path.join(cwd, STARTUP_CHECK)):
        return f"no {STARTUP_CHECK} in the working directory {cwd!r}"
    try:
        top = git(cwd, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return "the working directory is not a git checkout"
        if os.path.normcase(os.path.realpath(top.stdout.strip())) != os.path.normcase(os.path.realpath(cwd)):
            return "run it from the repo root, not a subfolder"
        # The branch, never a tag that happens to be called main; and the bytes on disk,
        # never git's view of them (assume-unchanged and skip-worktree hide edits from diff).
        blob = subprocess.run(
            ["git", "-C", cwd, "cat-file", "blob", f"refs/heads/main:{STARTUP_CHECK}"],
            capture_output=True, timeout=20,
        )
        if blob.returncode != 0:
            return f"{STARTUP_CHECK} is not committed on main yet"
        with open(os.path.join(cwd, STARTUP_CHECK), "rb") as handle:
            on_disk = handle.read()
        if on_disk.replace(b"\r\n", b"\n") != blob.stdout.replace(b"\r\n", b"\n"):
            return f"this {STARTUP_CHECK} differs from main's copy"
    except (OSError, subprocess.SubprocessError) as exc:
        return f"git check failed: {exc}"
    return None


def run_scripts(command: str):
    """Script files a command runs: a segment that starts with one, or with an interpreter."""
    for segment in re.split(r"[;\n|]|&&", command):
        segment = re.sub(r"^\s*(?:&|call\b|\.\s)\s*", "", segment, flags=re.IGNORECASE).strip()
        first = re.match(r"\"([^\"]*)\"|'([^']*)'|(\S+)", segment)
        if not first:
            continue
        head = next(g for g in first.groups() if g is not None)
        if SCRIPT_FILE.fullmatch(head) or SCRIPT_FILE.fullmatch(first.group(0)):
            yield from SCRIPT_FILE.finditer(first.group(0))
        elif re.sub(r"\.exe$", "", os.path.basename(head.replace("\\", "/")), flags=re.IGNORECASE).lower() in INTERPRETERS:
            # The first script after the interpreter is the one it runs; later ones are its arguments.
            match = SCRIPT_FILE.search(segment[first.end():])
            if match:
                yield match


def script_paths(command: str, cwd: str):
    for match in run_scripts(command):
        path = next(g for g in match.groups() if g)
        drive = re.match(r"^/([a-zA-Z])/(.*)$", path)  # Git Bash /c/... form
        if drive:
            path = f"{drive.group(1)}:/{drive.group(2)}"
        if not os.path.isabs(path) and cwd:
            path = os.path.join(cwd, path)
        yield path


def script_launches(path: str) -> bool:
    try:
        with open(path, encoding="utf-8", errors="ignore") as handle:
            text = handle.read(4_000_000)
    except OSError:
        return False
    for line in text.splitlines():
        if SCRIPT_LAUNCH.search(line) and not QUERY.search(line):
            return True
    return False


def check_command(command: str, cwd: str):
    """None to allow, else the message to block with."""
    if APPROVED.match(command):
        refusal = startup_check_refusal(cwd)
        if refusal is None:
            return None
        return f"Blocked: the startup check only runs from main's unedited copy: {refusal}.\n"
    if launches(command):
        return MESSAGE
    for path in script_paths(command, cwd):
        if script_launches(path):
            return f"Blocked: {path} contains a line that starts the game. " + MESSAGE
    return None


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    tool = event.get("tool_name", "")
    args = event.get("tool_input") or {}

    if tool in ("Bash", "PowerShell"):
        message = check_command(str(args.get("command", "")), str(event.get("cwd") or os.getcwd()))
        if message:
            sys.stderr.write(message)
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
