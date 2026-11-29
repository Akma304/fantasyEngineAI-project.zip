"""Zero-dependency CLI: `python -m app.cli <command>`

  meta | captain [--strategy protect|chase] | traps | diffs | hit OUT IN [--ft N]
  | chips | squad     (squad/chips with no ids use an auto-built demo squad)
"""
from __future__ import annotations

import argparse
import json
import sys

from .engine.core import FantasyEngine


def auto_squad(e: FantasyEngine) -> list[int]:
    return e.auto_squad()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fantasy-engine")
    ap.add_argument("cmd", choices=["meta", "captain", "traps", "diffs", "hit", "chips", "squad", "entry"])
    ap.add_argument("ids", nargs="*", type=int)
    ap.add_argument("--strategy", default="balanced")
    ap.add_argument("--ft", type=int, default=1)
    ap.add_argument("--top", type=int, default=8)
    a = ap.parse_args(argv)

    e = FantasyEngine()
    if e.meta()["is_demo"]:
        print("⚠️  DEMO DATA (synthetic) - not real FPL players\n", file=sys.stderr)
    if a.cmd == "meta":
        out = e.meta()
    elif a.cmd == "captain":
        out = e.captain(top=a.top, strategy=a.strategy)
    elif a.cmd == "traps":
        out = e.traps(top=a.top)
    elif a.cmd == "diffs":
        out = e.differentials(top=a.top)
    elif a.cmd == "hit":
        if len(a.ids) < 2 or len(a.ids) % 2:
            ap.error("hit needs OUT IN [OUT IN ...] player ids")
        out = e.hit(list(zip(a.ids[::2], a.ids[1::2])), a.ft)
    elif a.cmd == "entry":
        if len(a.ids) != 1:
            ap.error("entry needs one Team ID")
        out = e.import_entry(a.ids[0])
    elif a.cmd == "chips":
        out = e.chips(a.ids or auto_squad(e))
    else:
        out = e.analyze_squad(a.ids or auto_squad(e), bank=0.5, free_transfers=a.ft)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
