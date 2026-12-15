#!/usr/bin/env python3
"""Keep the map editor's allowed-provinces file in step with the dynamic masks (#13606).

``common/terrain_manipulators/provinces/allowed_provinces.txt`` holds, per dynamic mask
(``mask_dynamic_farmland``, ``_mining``, ``_forestry``), a ``checksum`` of that mask and the
``allowed_provinces`` the terrain manipulators may paint. When the checksum does not match
the mask the game loads, it logs ``terrain_manipulator.cpp:150`` ("go to the map_editor and
hit SAVE") at the main menu and again at game start, and rebuilds the list itself.

Only the map editor can write the file. Measured 2026-12-13 (#13606): the province lists
follow "the province has a mask pixel above 0" (the counts match exactly), but the editor's
province numbering and its checksum were not reproduced offline (not the MD5 of the PNG
file, of its decoded pixels or of its IDAT stream; not the line order of
``province_terrains.txt``, the state-region order, sorted colour or first-seen order). So the
file is editor output, stamped by this script with the MD5 of each mask PNG it was saved
against, and the stamp is what the offline gate checks:

* ``--stamp <file>`` copies the editor-written file into the repo (UTF-8 BOM, LF) with a
  first line ``# masks: farmland=<md5> mining=<md5> forestry=<md5>`` for the masks now in
  ``gfx/map/masks/``. Run it right after the editor SAVE (``mapgen/MAP_RUNBOOK.md``,
  "Allowed provinces"), before any mask changes.
* ``--check`` (the default) fails when the stamp is missing or names other masks than the
  ones on disk, i.e. after any ``generate_dynamic_masks.py`` regen that moved a mask. With
  no repo file it warns and passes: the game then reads the base-game file, stale for this
  map, and the warning stays until the runbook step is done.

Usage::

    python mapgen/check_allowed_provinces.py                 # the gate check
    python mapgen/check_allowed_provinces.py --stamp <editor-written allowed_provinces.txt>
    python mapgen/check_allowed_provinces.py --selftest      # needs no files
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
import tempfile
from pathlib import Path

MOD_ROOT = Path(__file__).resolve().parent.parent
REL_PATH = Path("common/terrain_manipulators/provinces/allowed_provinces.txt")
MASK_DIR = Path("gfx/map/masks")
KINDS = ("farmland", "mining", "forestry")
BOM = "﻿"
STAMP_RE = re.compile(r"^# masks:((?: \w+=[0-9a-f]{32})+)\s*$")
BLOCK_RE = re.compile(r"\bmask_dynamic_(\w+)\s*=\s*\{\s*checksum\s*=\s*\"[0-9a-fA-F]{32}\"")
LFS_POINTER = b"version https://git-lfs"
FIX = "redo the map editor SAVE step (mapgen/MAP_RUNBOOK.md, \"Allowed provinces\")"


def mask_md5s(root: Path) -> dict[str, str]:
    out = {}
    for kind in KINDS:
        data = (root / MASK_DIR / f"mask_dynamic_{kind}.png").read_bytes()
        if data.startswith(LFS_POINTER):
            raise SystemExit(f"check_allowed_provinces: mask_dynamic_{kind}.png is a Git LFS pointer; run git lfs pull")
        out[kind] = hashlib.md5(data).hexdigest()
    return out


def stamp_line(md5s: dict[str, str]) -> str:
    return "# masks: " + " ".join(f"{k}={md5s[k]}" for k in KINDS)


def body_problems(text: str) -> list[str]:
    found = set(BLOCK_RE.findall(text))
    return [f"no mask_dynamic_{k} block with a checksum" for k in KINDS if k not in found]


def stamp(src: Path, root: Path) -> int:
    text = src.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    lines = [ln for ln in text.split("\n") if not STAMP_RE.match(ln)]
    body = "\n".join(lines).strip("\n") + "\n"
    problems = body_problems(body)
    if problems:
        print(f"check_allowed_provinces: {src} is not the editor's file: " + "; ".join(problems), file=sys.stderr)
        return 1
    out = root / REL_PATH
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(BOM + stamp_line(mask_md5s(root)) + "\n" + body, encoding="utf-8", newline="\n")
    print(f"check_allowed_provinces: wrote {REL_PATH} from {src}")
    return 0


def check(root: Path) -> tuple[int, list[str]]:
    path = root / REL_PATH
    if not path.is_file():
        return 0, [f"WARNING: {REL_PATH} is missing, so the game reads the base-game file and logs "
                   f"terrain_manipulator.cpp:150; {FIX}"]
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    first = text.split("\n", 1)[0]
    m = STAMP_RE.match(first)
    errors = [f"ERROR: {p}" for p in body_problems(text)]
    if not m:
        errors.append("ERROR: no '# masks:' stamp on the first line; the file was not written by --stamp")
    else:
        stamped = dict(kv.split("=") for kv in m.group(1).split())
        now = mask_md5s(root)
        for kind in KINDS:
            if stamped.get(kind) != now[kind]:
                errors.append(f"ERROR: mask_dynamic_{kind}.png changed since the editor SAVE "
                              f"(stamped {stamped.get(kind)}, now {now[kind]})")
    if errors:
        errors.append(f"{REL_PATH} is stale for the current masks; {FIX}")
    return (1 if errors else 0), errors


def selftest() -> int:
    body = "".join(f'mask_dynamic_{k}={{\n\tchecksum="{"0" * 32}"\n\tallowed_provinces={{ 1 2 }}\n}}\n'
                   for k in KINDS)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / MASK_DIR).mkdir(parents=True)
        for k in KINDS:
            (root / MASK_DIR / f"mask_dynamic_{k}.png").write_bytes(k.encode())
        assert check(root)[0] == 0 and "missing" in check(root)[1][0]
        src = root / "editor.txt"
        src.write_text(BOM + body.replace("\n", "\r\n"), encoding="utf-8")
        assert stamp(src, root) == 0
        written = (root / REL_PATH).read_bytes()
        assert written.startswith(BOM.encode()) and b"\r\n" not in written
        assert check(root) == (0, [])
        assert stamp(root / REL_PATH, root) == 0 and (root / REL_PATH).read_bytes() == written  # restamp idempotent
        (root / MASK_DIR / "mask_dynamic_mining.png").write_bytes(b"moved")
        code, msgs = check(root)
        assert code == 1 and any("mask_dynamic_mining.png changed" in s for s in msgs), msgs
        (root / REL_PATH).write_text(body, encoding="utf-8")
        assert check(root)[0] == 1
        bad = root / "bad.txt"
        bad.write_text("mask_dynamic_farmland={}\n", encoding="utf-8")
        assert stamp(bad, root) == 1
    print("check_allowed_provinces: selftest ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=MOD_ROOT, help="mod repo root (default: this checkout)")
    ap.add_argument("--stamp", type=Path, metavar="FILE", help="copy the editor-written file in and stamp it")
    ap.add_argument("--selftest", action="store_true", help="synthetic tree, needs no files")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.stamp:
        return stamp(args.stamp, args.root)
    code, msgs = check(args.root)
    for msg in msgs:
        print(msg)
    if code == 0 and not msgs:
        print(f"check_allowed_provinces: {REL_PATH} is current with the three dynamic masks")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
