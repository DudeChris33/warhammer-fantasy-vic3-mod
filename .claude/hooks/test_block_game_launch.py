"""Plain-assert tests for block_game_launch.py (#13977). Run: python .claude/hooks/test_block_game_launch.py

The game's exe names are built by concatenation, never written whole: the hook
reads a script file that a command runs, and this file must not trip it.
"""
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("block_game_launch", os.path.join(HERE, "block_game_launch.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

GAME = "victoria" + "3.exe"
EDITOR = "dows" + "er.exe"
APP = "5293" + "40"
INSTALL = r"C:\Program Files (x86)\Steam\steamapps\common\Victoria 3\binaries" + "\\" + GAME

results = []


def check(name, condition):
    results.append((name, bool(condition)))


def run_hook(event):
    """Exit code main() gives for a PreToolUse event."""
    old_stdin, old_stderr = sys.stdin, sys.stderr
    sys.stdin, sys.stderr = io.StringIO(json.dumps(event)), io.StringIO()
    try:
        return hook.main()
    finally:
        sys.stdin, sys.stderr = old_stdin, old_stderr


def shell(command, cwd, tool="PowerShell"):
    return run_hook({"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd})


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-C", cwd, *args],
        check=True, capture_output=True,
    )


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


with tempfile.TemporaryDirectory() as tmp:
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "core.autocrlf", "false")
    script = os.path.join(repo, "startup_check.ps1")
    write(script, f"Start-Process -FilePath '{INSTALL}' -PassThru\n")
    write(os.path.join(repo, "sub", "keep.txt"), "x\n")
    git(repo, "add", "startup_check.ps1", "sub/keep.txt")
    git(repo, "commit", "-q", "-m", "startup check")

    # Behaviour kept from before #13977.
    check("direct exe blocked", shell(f"& '{INSTALL}'", repo) == 2)
    check("Start-Process exe blocked", shell(f"Start-Process '{INSTALL}'", repo) == 2)
    check("editor exe blocked", shell(f"start {EDITOR}", repo, "Bash") == 2)
    check("steam url blocked", shell(f"start steam://rungameid/{APP}", repo) == 2)
    check("applaunch blocked", shell(f"steam.exe -applaunch {APP}", repo) == 2)
    check("process query allowed", shell(f"Get-Process | Where-Object {{ $_.Path -like '*{GAME}' }}", repo) == 0)
    check("open_application blocked", run_hook({"tool_name": "mcp__computer-use__open_application", "tool_input": {"app": "Victoria 3"}}) == 2)
    check("other app allowed", run_hook({"tool_name": "mcp__computer-use__open_application", "tool_input": {"app": "Notepad"}}) == 0)

    # The approved startup check: main's unedited copy, one command shape.
    for command in (
        r".\startup_check.ps1",
        r".\startup_check.ps1 -SetBaseline",
        r".\startup_check.ps1 -SelfTest",
        r"& .\startup_check.ps1",
        r"powershell -NoProfile -ExecutionPolicy Bypass -File .\startup_check.ps1",
        "powershell -NoProfile -ExecutionPolicy Bypass -File ./startup_check.ps1 -SetBaseline",
    ):
        check(f"approved shape allowed: {command}", shell(command, repo) == 0)
    check("approved shape, Bash tool", shell("powershell -NoProfile -ExecutionPolicy Bypass -File ./startup_check.ps1", repo, "Bash") == 0)
    check("chained after it blocked", shell(r".\startup_check.ps1; Start-Process notepad", repo) == 2)
    check("other flag blocked", shell(r".\startup_check.ps1 -Force", repo) == 2)
    check("bare name without .\\ blocked", shell("powershell -File startup_check.ps1", repo) == 2)
    check("subfolder cwd blocked", shell(r".\startup_check.ps1", os.path.join(repo, "sub")) == 2)

    write(script, f"Start-Process -FilePath '{INSTALL}' -PassThru\n# edited\n")
    check("edited copy blocked", shell(r".\startup_check.ps1", repo) == 2)
    check("edited copy refusal says why", "differs from main" in (hook.startup_check_refusal(repo) or ""))
    git(repo, "update-index", "--assume-unchanged", "startup_check.ps1")
    check("edit hidden by assume-unchanged blocked", shell(r".\startup_check.ps1", repo) == 2)
    git(repo, "update-index", "--no-assume-unchanged", "startup_check.ps1")
    git(repo, "update-index", "--skip-worktree", "startup_check.ps1")
    check("edit hidden by skip-worktree blocked", shell(r".\startup_check.ps1", repo) == 2)
    git(repo, "update-index", "--no-skip-worktree", "startup_check.ps1")
    git(repo, "checkout", "-q", "--", "startup_check.ps1")
    check("restored copy allowed", shell(r".\startup_check.ps1", repo) == 0)
    with open(script, "rb") as handle:
        lf = handle.read()
    with open(script, "wb") as handle:
        handle.write(lf.replace(b"\n", b"\r\n"))
    check("same copy with CRLF line ends allowed", shell(r".\startup_check.ps1", repo) == 0)
    git(repo, "checkout", "-q", "--", "startup_check.ps1")

    branch_only = os.path.join(tmp, "branch")
    os.makedirs(branch_only)
    git(branch_only, "init", "-q", "-b", "main")
    write(os.path.join(branch_only, "readme.txt"), "x\n")
    git(branch_only, "add", "readme.txt")
    git(branch_only, "commit", "-q", "-m", "base")
    git(branch_only, "switch", "-q", "-c", "agent/x")
    write(os.path.join(branch_only, "startup_check.ps1"), f"& '{INSTALL}'\n")
    git(branch_only, "add", "startup_check.ps1")
    git(branch_only, "commit", "-q", "-m", "branch only")
    check("branch-only copy blocked", shell(r".\startup_check.ps1", branch_only) == 2)
    check("branch-only refusal says why", "not committed on main" in (hook.startup_check_refusal(branch_only) or ""))
    git(branch_only, "tag", "main")
    check("branch-only copy behind a tag named main blocked", shell(r".\startup_check.ps1", branch_only) == 2)

    # A script an agent writes and runs is read for launch lines.
    launcher_ps1 = os.path.join(tmp, "launcher.ps1")
    write(launcher_ps1, f"$p = '{INSTALL}'\n& $p\n")
    launcher_py = os.path.join(tmp, "go.py")
    write(launcher_py, f"import subprocess\nsubprocess.Popen([r'{INSTALL}'])\n")
    launcher_bat = os.path.join(tmp, "go.bat")
    write(launcher_bat, f"start \"\" steam://rungameid/{APP}\n")
    query_py = os.path.join(tmp, "query.py")
    write(query_py, f"import subprocess\nsubprocess.run(['tasklist', '/FI', 'IMAGENAME eq {GAME}'])\n")
    plain_py = os.path.join(tmp, "plain.py")
    write(plain_py, "print('hello')\n")

    check("own .ps1 launcher blocked", shell(f"powershell -File \"{launcher_ps1}\"", tmp) == 2)
    check("own .ps1 run directly blocked", shell(r".\launcher.ps1", tmp) == 2)
    check("own .py launcher blocked", shell(f"python \"{launcher_py}\"", tmp, "Bash") == 2)
    check("own .py launcher, relative path blocked", shell("python -I go.py", tmp, "Bash") == 2)
    check("own .bat launcher blocked", shell("cmd /c go.bat", tmp) == 2)
    check("Git Bash /c/ path resolved", list(hook.script_paths("python /c/x/go.py", tmp)) == ["c:/x/go.py"])
    check("script that only queries allowed", shell("python query.py", tmp, "Bash") == 0)
    check("plain script allowed", shell("python plain.py", tmp, "Bash") == 0)
    check("script only named (git add) allowed", shell("git add launcher.ps1 go.py", tmp, "Bash") == 0)
    check("script only read (cat) allowed", shell("cat launcher.ps1", tmp, "Bash") == 0)
    check("launcher passed only as an argument allowed", shell("python plain.py launcher.ps1", tmp, "Bash") == 0)
    check("launcher run with a script argument blocked", shell("python go.py plain.py", tmp, "Bash") == 2)
    check("missing script allowed", shell("python nothere.py", tmp, "Bash") == 0)
    check("startup check run another way is read and blocked", shell("python -c 0; powershell -File startup_check.ps1", repo) == 2)

failed = [name for name, ok in results if not ok]
for name, ok in results:
    print(("PASS " if ok else "FAIL ") + name)
print(f"{len(results) - len(failed)} passed, {len(failed)} failed, {len(results)} total")
sys.exit(1 if failed else 0)
