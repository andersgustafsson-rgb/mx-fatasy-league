"""Repair AMA riders whose class was overwritten by early Paris SX seed.

Usage:
  python scripts/repair_ama_stolen_by_paris.py              # dry-run local
  python scripts/repair_ama_stolen_by_paris.py --apply      # apply local
  python scripts/repair_ama_stolen_by_paris.py --prod       # dry-run prod
  python scripts/repair_ama_stolen_by_paris.py --prod --apply
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dotenv import load_dotenv

load_dotenv()


def main() -> int:
    apply = "--apply" in sys.argv
    use_prod = "--prod" in sys.argv
    if use_prod:
        prod = os.getenv("PRODUCTION_DATABASE_URL")
        if not prod:
            print("PRODUCTION_DATABASE_URL missing")
            return 1
        os.environ["DATABASE_URL"] = prod

    # Import after DATABASE_URL is set
    from flask import Flask

    from models import Rider, db
    from services.ama_rider_class_repair import (
        find_stolen_ama_riders,
        repair_stolen_ama_rider_classes,
    )

    uri = os.environ.get("DATABASE_URL") or ""
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = uri
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)

    with app.app_context():
        print("DB:", "PROD" if use_prod else "LOCAL", "|", "APPLY" if apply else "DRY-RUN")
        stolen = find_stolen_ama_riders()
        print(f"\nStolen / missing AMA tippa twins: {len(stolen)}")
        for s in stolen:
            print(
                f"  - {s['name']}: id={s['id']} {s['class_name']} "
                f"wsx_roster={s['on_official_wsx_roster']} → {s['action']}"
            )

        result = repair_stolen_ama_rider_classes(dry_run=not apply)
        print("\nResult summary:", json.dumps(result["summary"], indent=2))
        for a in result["actions"]:
            print(" ", a)

        # Verify Lawrence
        print("\nVerify:")
        for name in ("Jett Lawrence", "Hunter Lawrence", "Aaron Plessinger", "Cooper Webb"):
            rows = Rider.query.filter(Rider.name == name).all()
            print(f"  {name}: {[(r.id, r.class_name, r.rider_number) for r in rows]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
