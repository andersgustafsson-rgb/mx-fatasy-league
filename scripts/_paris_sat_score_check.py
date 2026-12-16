"""One-off: Paris lördag scores + pick diversity."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import create_app
from models import (
    CompetitionResult,
    CompetitionScore,
    HoleshotPick,
    HoleshotResult,
    RacePick,
    Rider,
    User,
)
from paris_fantasy import get_paris_weekend


def main() -> None:
    app = create_app()
    with app.app_context():
        sat = get_paris_weekend(2026)["saturday"]
        if not sat:
            print("no saturday comp")
            return
        cid = int(sat.id)
        print("sat comp", cid, sat.name, sat.phase)

        scores = CompetitionScore.query.filter_by(competition_id=cid).all()
        dist: dict[int, int] = {}
        for s in scores:
            dist[int(s.total_points or 0)] = dist.get(int(s.total_points or 0), 0) + 1
        print("score distribution", dict(sorted(dist.items())))

        fps: dict[tuple, list[str]] = {}
        for u in User.query.filter_by(is_guest=False).all():
            hp = HoleshotPick.query.filter_by(user_id=u.id, competition_id=cid).all()
            rp = RacePick.query.filter_by(user_id=u.id, competition_id=cid).all()
            if not hp and not rp:
                continue
            fp = tuple(
                sorted(
                    [(h.class_name, int(h.rider_id)) for h in hp]
                    + [(int(r.rider_id), int(r.predicted_position or 0)) for r in rp]
                )
            )
            fps.setdefault(fp, []).append(u.username)

        print("unique pick patterns (users with picks)", len(fps))
        for fp, users in sorted(fps.items(), key=lambda x: -len(x[1]))[:10]:
            uid = User.query.filter_by(username=users[0]).first().id
            sc = CompetitionScore.query.filter_by(user_id=uid, competition_id=cid).first()
            print(f"  {len(users)}x pattern, pts={sc.total_points if sc else '?'}", users[:6])

        print("--- official saturday ---")
        for h in HoleshotResult.query.filter_by(competition_id=cid).all():
            name = Rider.query.get(h.rider_id).name if h.rider_id else "?"
            print("  superpole", h.class_name, name)
        for r in CompetitionResult.query.filter_by(competition_id=cid).order_by(
            CompetitionResult.position
        ):
            name = Rider.query.get(r.rider_id).name if r.rider_id else "?"
            print("  result pos", r.position, name, "class", r.class_name)


if __name__ == "__main__":
    main()