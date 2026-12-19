<#
.SYNOPSIS
  Mirror the game-read parts of this repo into the Victoria 3 mod folder.

.DESCRIPTION
  The repo lives outside Documents/Paradox Interactive/Victoria 3/mod/ so that
  sources/, mapgen/, .git, planning/ etc. are never part of the Steam Workshop
  upload. The mod folder is a build output: this script copies ONLY the
  allowlisted shipping paths into it (robocopy /MIR per folder, so deletions
  propagate) and removes anything else from it.

  Run it after every change you want to test in-game, and before publishing.
  It refuses while Victoria 3 is running (close the game first); -Pull and
  -WhatIf still work, since neither writes the mod folder.

  Before mirroring (also with -WhatIf, not with -Pull) it runs
  mapgen/validate_references.py on this tree, reference and text checks (#14003),
  and refuses on any ERROR line. It then runs the --check of the six owners of
  the gitignored history and locator files (#13581) with this tree's own mapgen/
  scripts, and refuses if any is out of date, naming the files and the rebuild.
  -SkipChecks deploys without either.

.PARAMETER Dest
  Mod folder to deploy into. Default: <Documents>\Paradox Interactive\Victoria 3\mod\warhammer-fantasy

.PARAMETER WhatIf
  List what would change without copying or deleting.
#>
[CmdletBinding()]
param(
    [string]$Dest = (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Paradox Interactive\Victoria 3\mod\warhammer-fantasy'),
    [switch]$WhatIf,
    # Copy files the game/editor wrote into the mod folder back into the repo (no deploy).
    [switch]$Pull,
    # Deploy even if the mod folder holds newer files; they are discarded.
    [switch]$Force,
    # Deploy without running validate_references.py (#14003) or the generated-file checks (#13581); says so loudly.
    [switch]$SkipChecks
)

$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot

# Folders and files the game (or the launcher) reads. Everything else stays in the repo.
$shipDirs  = @('.metadata', 'common', 'events', 'gfx', 'gui', 'interface', 'localization', 'map_data', 'music')
$shipFiles = @('thumbnail.png')

$repoFull = [IO.Path]::GetFullPath($repo).TrimEnd('\')
$destFull = [IO.Path]::GetFullPath($Dest).TrimEnd('\')
if ($repoFull -ieq $destFull) {
    throw "Dest is the repo itself ($destFull). Move the repo out of the mod folder first."
}
if (Test-Path (Join-Path $destFull '.git')) {
    throw "Dest contains a .git folder - it looks like an old repo checkout, not a deploy target. Move or delete it deliberately first."
}

New-Item -ItemType Directory -Force $destFull | Out-Null

# 0a. Running-game guard. In debug mode the game's file watcher hot-reloads deployed script into
#     the live session, which has corrupted its database and crashed it (#6572, #12167).
if (-not $Pull -and -not $WhatIf -and (Get-Process -Name victoria3 -ErrorAction SilentlyContinue)) {
    throw "Victoria 3 is running. Its file watcher hot-reloads deployed script into the live game, which has corrupted the database and crashed it (#6572, #12167). Close the game, then deploy."
}

# 0. Drift guard. The game and the in-game map editor write INTO the deployed folder
#    (packed heightmap, nodes.dat, generated locators...). Anything there that is
#    newer than, or missing from, the repo would be destroyed by the mirror below.
$drift = @()
foreach ($d in $shipDirs) {
    $src = Join-Path $repoFull $d
    $dst = Join-Path $destFull $d
    if (-not (Test-Path $dst)) { continue }
    if (-not (Test-Path $src)) { $src = Join-Path $env:TEMP 'deploy-empty-src' ; New-Item -ItemType Directory -Force $src | Out-Null }
    # Lists files in Dest that are newer than, or absent from, the repo copy.
    # /XX drops repo-only files from the listing: with /NC they were indistinguishable from drift,
    # so every newly added repo file tripped the guard.
    $out = robocopy $dst $src /L /E /XO /XX /XF .gitkeep /NJH /NJS /NDL /NP /FP /NC /R:0 /W:0
    $drift += $out | Where-Object { $_ -match '\S' } | ForEach-Object { $_.Trim() -replace '^\d+\s+', '' }
}
$drift = $drift | Where-Object { $_ } | Sort-Object -Unique
if ($Pull) {
    foreach ($f in $drift) {
        $rel = $f.Substring($destFull.Length).TrimStart('\')
        $to = Join-Path $repoFull $rel
        if ($WhatIf) { "would pull $rel" } else { New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null; Copy-Item $f $to -Force; "pulled $rel" }
    }
    "Pulled $($drift.Count) file(s) into the repo. Review with git status/diff (restore anything you do not want committed), then deploy."
    $global:LASTEXITCODE = 0
    return
}
if ($drift.Count -gt 0 -and -not $Force) {
    $drift | Select-Object -First 25 | ForEach-Object { "  changed in mod folder: $_" }
    throw "$($drift.Count) file(s) in the mod folder are newer than / missing from the repo (editor or game output?). Run '.\deploy.ps1 -Pull' to copy them into the repo first, or '.\deploy.ps1 -Force' to discard them."
}

# 0b. Terrain guard. Only the material masks are committed; the two detail TGAs are rebuilt from
#     them. Shipping masks without the TGAs would leave vanilla Earth materials under our land.
$terrain = Join-Path $repoFull 'gfx\map\terrain'
if (Get-ChildItem (Join-Path $terrain 'mask_*.png') -ErrorAction SilentlyContinue) {
    $missing = @('detail_index.tga', 'detail_intensity.tga') | Where-Object { -not (Test-Path (Join-Path $terrain $_)) }
    if ($missing) {
        throw "gfx/map/terrain is missing $($missing -join ', '). Run 'mapgen/.venv/Scripts/python.exe mapgen/generate_terrain_masks.py --from-masks' first."
    }
}

# 0c. Reference and text check (#14003) on the tree being deployed: a broken loc line, a missing BOM or
#     a diplomatic action without its loc or lens icon stops the deploy before it reaches a load.
#     The venv is this checkout's, else the main checkout's (a worktree has none).
if ($SkipChecks) {
    Write-Warning "SKIPPED: mapgen/validate_references.py (reference and text check, #14003) did not run on this deploy (-SkipChecks)."
    Write-Warning "SKIPPED: the stale-file checks on the gitignored history and locators (guard 0d, #13581) did not run on this deploy (-SkipChecks)."
} else {
    $py = Join-Path $repoFull 'mapgen\.venv\Scripts\python.exe'
    if (-not (Test-Path $py)) {
        $common = (& git -C $repoFull rev-parse --path-format=absolute --git-common-dir).Trim()
        $py = Join-Path (Split-Path $common -Parent) 'mapgen\.venv\Scripts\python.exe'
    }
    if (-not (Test-Path $py)) { throw "No mapgen/.venv here or in the main checkout; cannot run validate_references.py (pass -SkipChecks to deploy without it)." }
    $check = & $py (Join-Path $repoFull 'mapgen\validate_references.py') --root $repoFull
    $code = $LASTEXITCODE
    $check | Where-Object { $_ -match '^ERROR' -or $_ -match '^validate_references:' }
    if ($code -ne 0) {
        throw "validate_references.py failed (exit $code) on $repoFull; nothing was deployed. Fix the ERROR lines above, allowlist a deliberate exception in mapgen/config/reference_allowlist.json, or pass -SkipChecks."
    }

    # 0d. Stale-file guard (#13581). common/history/* and the map-object locators are gitignored, so a
    #     checkout keeps whatever copies it last generated; on 2026-12-12 a test build shipped Dec 7 state
    #     files beside a new province map. Each owner's --check regenerates in memory from this tree's
    #     tracked inputs (paths from __file__, so it checks this checkout, main included) and compares.
    #     It refuses rather than rebuilds, so a wrong input is seen, not silently baked in.
    $owners = @('generate_state_history.py', 'generate_country_history.py', 'generate_pop_history.py',
                'generate_building_history.py', 'generate_military_history.py', 'generate_map_locators.py')
    $failed = @()
    foreach ($o in $owners) {
        # The owners print stale lines on stderr; PowerShell 5.1 turns those into errors under 'Stop'.
        $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        $out = & $py (Join-Path $repoFull "mapgen\$o") --check 2>&1 | ForEach-Object { "$_" }
        $code = $LASTEXITCODE
        $ErrorActionPreference = $eap
        if ($code -ne 0) {
            $failed += $o
            $hits = @($out | Where-Object { $_ -match 'stale|STALE|ERROR' })
            if (-not $hits) { $hits = @($out | Where-Object { $_ -match '\S' } | Select-Object -Last 5) }
            $hits | Select-Object -First 25 | ForEach-Object { "  stale ($o): $_" }
            if ($hits.Count -gt 25) { "  stale ($o): ... $($hits.Count - 25) more; run mapgen/$o --check for the full list" }
        }
    }
    if ($failed) {
        throw ("Gitignored generated files are out of date for this checkout ($($failed -join ', ') failed --check); nothing was deployed. " +
               "Rebuild them with mapgen/.venv/Scripts/python.exe, in this order: mapgen/generate_state_history.py, generate_country_history.py, " +
               "generate_pop_history.py, generate_building_history.py, generate_military_history.py, generate_pop_history.py (again), " +
               "generate_map_locators.py. Or pass -SkipChecks.")
    }
}

# 1. Mirror shipping folders.
foreach ($d in $shipDirs) {
    $src = Join-Path $repoFull $d
    $dst = Join-Path $destFull $d
    if (-not (Test-Path $src)) {
        if (Test-Path $dst) { if ($WhatIf) { "would remove $dst" } else { Remove-Item $dst -Recurse -Force } }
        continue
    }
    $args = @($src, $dst, '/MIR', '/XF', '.gitkeep', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/R:2', '/W:1')
    if ($WhatIf) { $args += '/L' }
    robocopy @args | Out-Host
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed for $d (exit $LASTEXITCODE)" }
}

# 2. Copy shipping files.
foreach ($f in $shipFiles) {
    $src = Join-Path $repoFull $f
    if (Test-Path $src) {
        if ($WhatIf) { "would copy $f" } else { Copy-Item $src (Join-Path $destFull $f) -Force }
    }
}

# 3. Remove anything in Dest that is not on the allowlist (stale repo leftovers).
$keep = $shipDirs + $shipFiles
Get-ChildItem $destFull -Force | Where-Object { $keep -notcontains $_.Name } | ForEach-Object {
    if ($WhatIf) { "would remove $($_.FullName)" } else { Remove-Item $_.FullName -Recurse -Force }
}

$bytes = (Get-ChildItem $destFull -Recurse -Force -File | Measure-Object Length -Sum).Sum
"Deployed to $destFull ({0:N1} MB)" -f ($bytes / 1MB)
$global:LASTEXITCODE = 0   # robocopy's 1-7 are success codes
