"""Läs vertikal Visma-stämpel (Namn…Med + .....) från stdin → JSON för simulate."""
from __future__ import annotations

import json
import re
import sys

SEP = re.compile(r"^\.{4,}$")


def main() -> None:
    lines = [ln.strip() for ln in sys.stdin.read().replace("\r\n", "\n").split("\n")]
    if lines and lines[0].lower() == "namn":
        lines = lines[16:]  # hoppa rubrikblock
    records = []
    i = 0
    while i < len(lines):
        while i < len(lines) and (not lines[i] or SEP.match(lines[i])):
            i += 1
        if i >= len(lines):
            break
        vals = []
        while i < len(lines) and not SEP.match(lines[i]) and len(vals) < 16:
            vals.append(lines[i])
            i += 1
        if i < len(lines) and SEP.match(lines[i]):
            i += 1
        while len(vals) < 16:
            vals.append("")
        name, datum, fom, tom, kl_rast, rast, typ, orsak = vals[:8]
        if not name or not re.match(r"^\d{4}-\d{2}-\d{2}$", datum):
            continue
        if orsak.strip().upper() == "A" and vals[8].strip():
            orsak = vals[8]
        rec = {
            "name": name,
            "date": datum,
            "fom": fom,
            "tom": tom,
            "orsak": orsak,
        }
        if kl_rast:
            rec["klRast"] = kl_rast
        if rast:
            rec["rast"] = rast
        if vals[11].strip():
            rec["kto"] = vals[11].strip()
        records.append(rec)
    json.dump(records, sys.stdout, ensure_ascii=False, indent=2)
    sys.stderr.write(f"\n{len(records)} poster\n")


if __name__ == "__main__":
    main()