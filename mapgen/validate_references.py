#!/usr/bin/env python3
"""List every reference in the mod that points at nothing, and every definition nothing uses (#12156),
and every text-file bug the engine trips on that no reference shows (#14003).

Read-only. Scans ``common/``, ``events/``, ``gui/``, ``localization/``, ``map_data/``
and ``mapgen/config/`` against the vanilla install (the authority for what a merged
folder still inherits). The rules, the kind inventory and the classes are in
``worldgen/references.py``; the text rules (loc syntax, duplicates and shadows, BOMs,
diplomatic-action loc and lens icons, unread variables, unguarded ``remove_modifier``)
and their severities in ``worldgen/text_checks.py``. Deliberate exceptions live in the
hand-authored ``mapgen/config/reference_allowlist.json`` (each row with a reason and an
item; a text row's ``class`` is ``error`` or ``warning``).

Output: one ``ERROR`` line per live dangling reference and per text error that no
allowlist row covers (exit 1); non-blocking ``WARNING`` lines for stale comments, config
labels, unused mod-authored definitions and loc keys, text warnings, and allowlist rows
that match nothing; then counts per kind and class. A missing vanilla install is exit 2
(fail closed). ``deploy.ps1`` runs it on the tree it deploys and refuses on a non-zero exit.

Usage::

    python mapgen/validate_references.py
    python mapgen/validate_references.py --report     # also scratchpad/reference_report.{md,json}
    python mapgen/validate_references.py --selftest   # synthetic in-memory tree, needs no files
    python mapgen/validate_references.py --vanilla <install>/game
    python mapgen/validate_references.py --root <another checkout or worktree>   # a test-build tree
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from measure_vanilla_frame import VANILLA_ROOT  # noqa: E402
from worldgen import references as rf  # noqa: E402

TOOLS_DIR = Path(__file__).resolve().parent
MOD_ROOT = TOOLS_DIR.parent
SCRATCH_DIR = TOOLS_DIR.parent / "scratchpad"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=MOD_ROOT, help="mod repo root (default: this checkout)")
    ap.add_argument("--vanilla", type=Path, default=VANILLA_ROOT, help="the Victoria 3 install's game folder")
    ap.add_argument("--report", action="store_true", help="write scratchpad/reference_report.{md,json}")
    ap.add_argument("--selftest", action="store_true", help="synthetic in-memory tree, needs no files")
    args = ap.parse_args(argv)
    if args.selftest:
        rf.selftest()
        print("validate_references: selftest ok")
        return 0
    if not (args.vanilla / "common").is_dir() or not (args.vanilla / "localization" / "english").is_dir():
        print(f"validate_references: vanilla install not found at {args.vanilla} (pass --vanilla); "
              "refusing to run without it", file=sys.stderr)
        return 2
    t0 = time.time()
    mod = rf.DiskTree(args.root)
    van = rf.DiskTree(args.vanilla, max_bytes=rf.MAX_VANILLA_BYTES, cache_prefixes=("common/", "events/"))
    res = rf.run(mod, van)
    code, text = rf.render(res)
    sys.stdout.write(text)
    if args.report:
        SCRATCH_DIR.mkdir(exist_ok=True)
        (SCRATCH_DIR / "reference_report.md").write_text(rf.report_md(res), encoding="utf-8", newline="\n")
        doc = {"findings": [f.as_dict() for f in res.findings],
               "counts": {k: dict(sorted(v.items())) for k, v in sorted(res.counts.items())},
               "defined": dict(sorted(res.defined.items())),
               "unmatched_allowlist": res.unmatched_allowlist}
        (SCRATCH_DIR / "reference_report.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                                                           encoding="utf-8", newline="\n")
        print(f"wrote {SCRATCH_DIR / 'reference_report.md'} and reference_report.json")
    print(f"({time.time() - t0:.1f}s)", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
