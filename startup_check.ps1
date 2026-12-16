<#
.SYNOPSIS
  Start Victoria 3 on the deployed build, wait for the main menu, close it, and
  report new error.log lines that name this mod's files or keys (#13977, #14098).

.DESCRIPTION
  The one launch an agent may make (core.md guardrail, Chris 2026-12-15). The
  launch hook allows it only from the repo root, alone, as main's unedited copy:
      powershell -NoProfile -ExecutionPolicy Bypass -File .\startup_check.ps1 [-SetBaseline]
  It never clicks, types or reads the screen. Run it after deploy.ps1 and before
  a load is handed to Chris.

  Steps: refuse if the game, its console build, the map editor or the Paradox
  launcher is running, Steam is not, or content_load.json enables anything but
  the deployed mod; copy Chris's logs; launch; wait for "Transition Empty->Game"
  in debug.log; close the game; copy the new logs; check the mod was mounted;
  diff the error lines against scratchpad/startup_check/baseline.txt.
  Logs are copied, never moved or deleted. Saves are never touched.

  Output: scratchpad/startup_check/<yyyyMMdd-HHmmss>/ with before/, after/ and
  report.md (also printed).

  Exit codes: 0 clean, 1 new lines naming mod files or keys, 2 self-test failed,
  3 refused to start, 4 no main menu in time, 5 mod not mounted, 6 the script
  itself failed.

  It closes the PID it launched. Game or launcher processes started during the
  run are closed only when that PID exited before the menu (a Steam hand-off);
  otherwise they are listed and left alone, in case Chris opened them.

.PARAMETER SetBaseline
  After the run, save its normalised error lines as baseline.txt (the old one is
  kept as baseline.prev.txt). Only once Chris's load of that build has been
  triaged clean.

.PARAMETER SelfTest
  Offline: feed synthetic log lines through the normalise, mount check, mod-file
  filter and baseline diff, and assert exit codes 0, 1 and 5. No launch.
#>
[CmdletBinding()]
param(
    [switch]$SetBaseline,
    [switch]$SelfTest
)

$ErrorActionPreference = 'Stop'
# An unexpected error must not look like exit 1 ("new lines").
trap {
    Write-Output "Startup check failed: $_"
    if ($game) { Write-Output "Closed: launched PID $($game.Id): $(Stop-Started $game)" }
    exit 6
}
$repo = $PSScriptRoot

$docs     = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Paradox Interactive\Victoria 3'
$modDir   = Join-Path $docs 'mod\warhammer-fantasy'
$logDir   = Join-Path $docs 'logs'
$scratch  = Join-Path $repo 'scratchpad\startup_check'
$baseline = Join-Path $scratch 'baseline.txt'

$menuTimeout  = 360   # seconds; 2.5x the slowest logged start (141.85 s)
$pollInterval = 5
$closeTimeout = 60
$gameNames    = @('victoria3', 'victoria3_win_console', 'dowser', 'Paradox Launcher')
$modRoots     = 'common|events|gfx|gui|interface|localization|map_data|music'
# [#14098] keys only this mod uses: wh_ (with or without a lower-case prefix such as je_) and WHCHAR_; case-sensitive
$modKeyPattern = '(?<![A-Za-z0-9])(?:(?:[a-z]+_)*wh_|WHCHAR_)[A-Za-z0-9_]+'

# ---------------------------------------------------------------- analysis (pure)

function ConvertTo-NormalLines([string[]]$Lines) {
    # Strip the leading [hh:mm:ss]; continuation lines of a multi-line error stay as they are.
    $set = New-Object 'System.Collections.Generic.HashSet[string]'
    $out = New-Object 'System.Collections.Generic.List[string]'
    foreach ($line in $Lines) {
        $norm = ($line -replace '^\[\d\d:\d\d:\d\d\]', '').TrimEnd()
        if ($norm -and $set.Add($norm)) { $out.Add($norm) }
    }
    return ,$out.ToArray()
}

function Get-MountLine([string[]]$DebugLines) {
    return $DebugLines | Where-Object { $_ -match 'dlc\.cpp.*Mod Warhammer Fantasy Overhaul .*successfully matched' } | Select-Object -First 1
}

function Test-NamesModFile([string]$Line, [string]$ModFolder) {
    foreach ($m in [regex]::Matches($Line, "(?<![\w/])(?:$modRoots)/[^\s'`"<>|*?,:;]+")) {
        $rel = $m.Value.TrimEnd('.', ')', ']')
        if (Test-Path -LiteralPath (Join-Path $ModFolder ($rel -replace '/', '\')) -PathType Leaf) { return $true }
    }
    return $false
}

function Test-NamesModKey([string]$Line) {
    return [regex]::IsMatch($Line, $modKeyPattern)
}

function Invoke-Analysis([string[]]$DebugLines, [string[]]$ErrorLines, [string[]]$BaselineLines, [string]$ModFolder) {
    $mount = Get-MountLine $DebugLines
    $known = New-Object 'System.Collections.Generic.HashSet[string]'
    foreach ($b in @($BaselineLines)) { if ($b) { [void]$known.Add($b) } }
    $norm = ConvertTo-NormalLines $ErrorLines
    $new = @($norm | Where-Object { -not $known.Contains($_) })
    $newMod = @($new | Where-Object { (Test-NamesModFile $_ $ModFolder) -or (Test-NamesModKey $_) })
    $newOther = @($new | Where-Object { $newMod -notcontains $_ })
    $code = if (-not $mount) { 5 } elseif ($newMod.Count) { 1 } else { 0 }
    return [pscustomobject]@{
        MountLine = $mount; Normal = $norm; NewMod = $newMod; NewOther = $newOther; ExitCode = $code
    }
}

# ---------------------------------------------------------------- self-test

if ($SelfTest) {
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("startup_check_selftest_" + [guid]::NewGuid().ToString('N'))
    $failed = 0
    try {
        $fakeMod = Join-Path $tmp 'mod'
        New-Item -ItemType Directory -Force (Join-Path $fakeMod 'localization\english') | Out-Null
        Set-Content -LiteralPath (Join-Path $fakeMod 'localization\english\wh_test_l_english.yml') -Value 'l_english:'

        $mounted = @(
            '[23:26:57][dlc.cpp:748]: Mod Warhammer Fantasy Overhaul (3812292509) version 1.15.3 successfully matched game version 1.15.3.',
            '[23:28:52][pdx_transition_task.cpp:328]: Transition Empty->Game took: 117.99383 seconds'
        )
        $notMounted = @('[23:28:52][pdx_transition_task.cpp:328]: Transition Empty->Game took: 117.99383 seconds')
        $modLine   = "[23:26:59][localization_reader.cpp:445]: Invalid character '`$' in key name 'X' at line 31 and column 0 in localization/english/wh_test_l_english.yml"
        $otherLine = '[23:27:01][jomini_script_system.cpp:1]: Something in common/not_in_the_mod/file.txt'
        $keyLine     = '[23:27:02][diplomatic_action_type.cpp:1903]: Missing localization key for diplomatic action! Key: wh_test_name'
        $prefixLine  = '[23:27:03][journal_entry_type.cpp:703]: Journal entry has redundant loc for je_wh_test_goal'
        $vanillaLine = '[23:27:04][jomini_eventmanager.cpp:376]: Event single_party_state.9 is orphaned'
        $nearMiss    = '[23:27:05][diplomatic_action_type.cpp:1903]: Missing localization key for diplomatic action! Key: rowh_test'
        $errors = @($modLine, $otherLine, 'continuation line of a multi-line error', $keyLine, $prefixLine, $vanillaLine, $nearMiss)
        $baselineHit = ConvertTo-NormalLines @(($modLine -replace '^\[\d\d:\d\d:\d\d\]', '[01:02:03]'), $otherLine, $keyLine, $prefixLine)

        $cases = @(
            @{ Name = 'new mod-file line, no baseline -> 1'; Debug = $mounted; Base = @(); Want = 1 },
            @{ Name = 'same line in baseline (other timestamp) -> 0'; Debug = $mounted; Base = $baselineHit; Want = 0 },
            @{ Name = 'mod not mounted -> 5'; Debug = $notMounted; Base = $baselineHit; Want = 5 }
        )
        foreach ($c in $cases) {
            $r = Invoke-Analysis $c.Debug $errors $c.Base $fakeMod
            $ok = $r.ExitCode -eq $c.Want
            if (-not $ok) { $failed++ }
            Write-Output ("{0} {1} (got {2})" -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $c.Name, $r.ExitCode)
        }
        $r = Invoke-Analysis $mounted $errors @() $fakeMod
        $checks = @(
            @{ Name = 'timestamp stripped'; Ok = ($r.Normal -contains ($modLine -replace '^\[\d\d:\d\d:\d\d\]', '')) },
            @{ Name = 'three mod lines (one file, two keys)'; Ok = ($r.NewMod.Count -eq 3) },
            @{ Name = 'path not in the mod folder is not a mod line'; Ok = ($r.NewOther -contains ($otherLine -replace '^\[\d\d:\d\d:\d\d\]', '')) },
            @{ Name = 'wh_ key line is a mod line'; Ok = ($r.NewMod -contains ($keyLine -replace '^\[\d\d:\d\d:\d\d\]', '')) },
            @{ Name = 'je_wh_ key line is a mod line'; Ok = ($r.NewMod -contains ($prefixLine -replace '^\[\d\d:\d\d:\d\d\]', '')) },
            @{ Name = 'vanilla line and near-miss rowh_ stay other'; Ok = (($r.NewOther -contains ($vanillaLine -replace '^\[\d\d:\d\d:\d\d\]', '')) -and ($r.NewOther -contains ($nearMiss -replace '^\[\d\d:\d\d:\d\d\]', ''))) },
            @{ Name = 'mount line read'; Ok = [bool]$r.MountLine }
        )
        foreach ($c in $checks) {
            if (-not $c.Ok) { $failed++ }
            Write-Output ("{0} {1}" -f $(if ($c.Ok) { 'PASS' } else { 'FAIL' }), $c.Name)
        }
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
    }
    Write-Output ("self-test: {0} failed" -f $failed)
    exit $(if ($failed) { 2 } else { 0 })
}

# ---------------------------------------------------------------- run helpers

function Read-Shared([string]$Path) {
    # The game keeps its logs open; read without locking them.
    $stream = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite, Delete')
    try { $reader = New-Object IO.StreamReader($stream); return $reader.ReadToEnd() -split "`r?`n" }
    finally { $stream.Dispose() }
}

function Get-RunLogs([string]$Folder, [string]$Stem, [datetime]$Since) {
    # error.log, error.1.log ...: the game rotates them a few seconds into a session.
    return @(Get-ChildItem -LiteralPath $Folder -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match "^$Stem(\.\d+)?\.log$" -and $_.LastWriteTime -ge $Since } |
        Sort-Object LastWriteTime)
}

function Get-GameInstall {
    $roots = @()
    $steam = (Get-ItemProperty -Path 'HKCU:\Software\Valve\Steam' -Name SteamPath -ErrorAction SilentlyContinue).SteamPath
    if ($steam) {
        $roots += $steam
        $vdf = Join-Path $steam 'steamapps\libraryfolders.vdf'
        if (Test-Path -LiteralPath $vdf) {
            foreach ($m in [regex]::Matches((Get-Content -LiteralPath $vdf -Raw), '"path"\s+"([^"]+)"')) { $roots += ($m.Groups[1].Value -replace '\\\\', '\') }
        }
    }
    foreach ($r in $roots) {
        $exe = Join-Path $r 'steamapps\common\Victoria 3\binaries\victoria3.exe'
        if (Test-Path -LiteralPath $exe) { return $exe }
    }
    return $null
}

function Get-GameProcesses([datetime]$Since) {
    return @(Get-Process -Name $gameNames -ErrorAction SilentlyContinue | Where-Object {
        try { $_.StartTime -ge $Since } catch { $true }
    })
}

function Stop-Started($Proc) {
    # CloseMainWindow first, then Stop-Process on that one PID only.
    $Proc.Refresh()
    if ($Proc.HasExited) { return 'had already exited' }
    if ($Proc.CloseMainWindow() -and $Proc.WaitForExit($closeTimeout * 1000)) { return 'CloseMainWindow' }
    Stop-Process -Id $Proc.Id -Force -ErrorAction SilentlyContinue
    [void]$Proc.WaitForExit(15000)
    return "Stop-Process (no exit within $closeTimeout s of CloseMainWindow)"
}

function Copy-Logs([string]$To, [Nullable[datetime]]$Since) {
    New-Item -ItemType Directory -Force $To | Out-Null
    foreach ($f in Get-ChildItem -LiteralPath $logDir -Filter '*.log' -File) {
        if ($Since -and $f.LastWriteTime -lt $Since) { continue }
        Copy-Item -LiteralPath $f.FullName -Destination (Join-Path $To $f.Name)
    }
}

$report = New-Object 'System.Collections.Generic.List[string]'
function Say([string]$Text) { $report.Add($Text); Write-Output $Text }

function Finish([int]$Code, [string]$Folder) {
    Say ''
    Say "Exit code: $Code"
    if ($Folder) {
        New-Item -ItemType Directory -Force $Folder | Out-Null
        Set-Content -LiteralPath (Join-Path $Folder 'report.md') -Value $report -Encoding UTF8
        Write-Output "Report: $(Join-Path $Folder 'report.md')"
    }
    exit $Code
}

# ---------------------------------------------------------------- 1. refuse to start

Say '# Startup check'
Say ''
$running = @(Get-Process -Name $gameNames -ErrorAction SilentlyContinue)
if ($running) {
    Say "Refused: already running: $(($running | ForEach-Object { "$($_.ProcessName) ($($_.Id))" }) -join ', '). Close the game, map editor or launcher first."
    Finish 3 $null
}
if (-not (Get-Process -Name steam -ErrorAction SilentlyContinue)) {
    Say 'Refused: Steam is not running.'
    Finish 3 $null
}
$exe = Get-GameInstall
if (-not $exe) {
    Say 'Refused: victoria3.exe not found in any Steam library.'
    Finish 3 $null
}
if (-not (Test-Path -LiteralPath (Join-Path $modDir '.metadata\metadata.json'))) {
    Say "Refused: no deployed mod at $modDir. Run deploy.ps1 first."
    Finish 3 $null
}
$contentLoad = Join-Path $docs 'content_load.json'
try { $content = Get-Content -LiteralPath $contentLoad -Raw | ConvertFrom-Json } catch { $content = $null }
$enabled = @($content.enabledMods | ForEach-Object { $_.path })
$ugc = @($content.enabledUGC)
$want = [IO.Path]::GetFullPath($modDir).TrimEnd('\')
$only = ($enabled.Count -eq 1) -and ($ugc.Count -eq 0) -and $enabled[0] -and
    ([IO.Path]::GetFullPath($(if ([IO.Path]::IsPathRooted($enabled[0])) { $enabled[0] } else { Join-Path $docs $enabled[0] })).TrimEnd('\') -ieq $want)
if (-not $only) {
    Say "Refused: content_load.json must enable exactly the deployed mod ($want) and nothing else. It enables: $($enabled -join '; ') $(if ($ugc.Count) { "plus $($ugc.Count) workshop item(s)" })"
    Finish 3 $null
}

# ---------------------------------------------------------------- 2. save Chris's logs

$stamp  = Get-Date -Format 'yyyyMMdd-HHmmss'
$folder = Join-Path $scratch $stamp
Copy-Logs (Join-Path $folder 'before') $null
Say "Run folder: scratchpad/startup_check/$stamp (logs before the launch copied to before/)"

# ---------------------------------------------------------------- 3. launch

$start = Get-Date
$game = Start-Process -FilePath $exe -WorkingDirectory (Split-Path $exe) -PassThru
Say "Launched: $exe, PID $($game.Id), at $($start.ToString('HH:mm:ss'))"

# ---------------------------------------------------------------- 4. wait for the main menu

$menuLine = $null
$deadline = $start.AddSeconds($menuTimeout)
while (-not $menuLine -and (Get-Date) -lt $deadline) {
    Start-Sleep -Seconds $pollInterval
    foreach ($f in Get-RunLogs $logDir 'debug' $start) {
        $hit = Read-Shared $f.FullName | Where-Object { $_ -match 'Transition Empty->Game' } | Select-Object -First 1
        if ($hit) { $menuLine = $hit; break }
    }
}
$seen = Get-Date
$others = @(Get-GameProcesses $start | Where-Object { $_.Id -ne $game.Id })
$game.Refresh()
$handedOff = $game.HasExited
Say "Launched process: $(if ($handedOff) { "exited (code $($game.ExitCode))" } else { 'still running' })"
Say "Other game or launcher processes started since the launch: $(if ($others) { ($others | ForEach-Object { "$($_.ProcessName) ($($_.Id))" }) -join ', ' } else { 'none' })"
# Close only what this run started: the launched PID, and the processes started since
# only when the launched PID exited first (Steam handed the start to another process).
# A copy Chris opens during the run is never touched while our PID still runs.
$toClose = if ($handedOff) { $others } else { @() }
if ($others -and -not $handedOff) { Say 'Left running: the other processes above (the launched PID was still running, so they are not this run''s).' }

if (-not $menuLine) {
    Say "No 'Transition Empty->Game' line within $menuTimeout s."
    Say "Closed: launched PID: $(Stop-Started $game)"
    foreach ($p in $toClose) { Say "Closed: $($p.ProcessName) ($($p.Id)): $(Stop-Started $p)" }
    Copy-Logs (Join-Path $folder 'after') $start
    Finish 4 $folder
}
$took = if ($menuLine -match 'took: ([\d.]+)') { $Matches[1] } else { '?' }
Say "Main menu: '$($menuLine.Trim())'"
Say "Seconds from launch to seeing it: $([int]($seen - $start).TotalSeconds) (polled every $pollInterval s); the engine's own 'took:' value: $took"

# ---------------------------------------------------------------- 5. close

Say "Closed: launched PID $($game.Id): $(Stop-Started $game)"
foreach ($p in $toClose) { Say "Closed: $($p.ProcessName) ($($p.Id)): $(Stop-Started $p)" }
Copy-Logs (Join-Path $folder 'after') $start

# ---------------------------------------------------------------- 6-8. mount check and diff

$debugLines = @(); foreach ($f in Get-RunLogs $logDir 'debug' $start) { $debugLines += Read-Shared $f.FullName }
$errorFiles = Get-RunLogs $logDir 'error' $start
$errorLines = @(); foreach ($f in $errorFiles) { $errorLines += Read-Shared $f.FullName }
$baseLines = if (Test-Path -LiteralPath $baseline) { @(Get-Content -LiteralPath $baseline -Encoding UTF8) } else { $null }
$result = Invoke-Analysis $debugLines $errorLines $baseLines $modDir

Say "Error logs read: $(($errorFiles | ForEach-Object { $_.Name }) -join ', ')"
if (-not $result.MountLine) {
    Say 'MOD NOT MOUNTED: no dlc.cpp "Mod Warhammer Fantasy Overhaul ... successfully matched" line in this run''s debug logs.'
} else {
    Say "Mount line: '$($result.MountLine.Trim())'"
}
Say "Baseline: $(if ($null -ne $baseLines) { "scratchpad/startup_check/baseline.txt, $($baseLines.Count) lines" } else { 'none, so every line counts as new' })"
Say ''
Say "## New lines naming mod files or keys ($($result.NewMod.Count))"
foreach ($l in $result.NewMod) { Say "- $l" }
Say ''
Say "## Other new lines ($($result.NewOther.Count))"
foreach ($l in $result.NewOther) { Say "- $l" }

# ---------------------------------------------------------------- 9. baseline

if ($SetBaseline) {
    New-Item -ItemType Directory -Force $scratch | Out-Null
    if (Test-Path -LiteralPath $baseline) { Copy-Item -LiteralPath $baseline -Destination (Join-Path $scratch 'baseline.prev.txt') -Force }
    Set-Content -LiteralPath $baseline -Value $result.Normal -Encoding UTF8
    Say ''
    Say "Baseline set: $($result.Normal.Count) lines (previous kept as baseline.prev.txt)"
}

Finish $result.ExitCode $folder
