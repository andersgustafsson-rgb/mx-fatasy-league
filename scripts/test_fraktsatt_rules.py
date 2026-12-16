"""Tests for fraktsätt dimensions and carrier rules."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.fraktsatt_eval import compute_metrics, evaluate_all, sort_dims
from services.fraktsatt_types import PackageInput
from services.fraktsatt_rules import SERVICES


def _svc(sid: str):
    for s in SERVICES:
        if s.id == sid:
            return s
    raise KeyError(sid)


def test_sort_dims_longest():
    lo, mid, sh = sort_dims(40, 200, 30)
    assert lo == 200
    assert mid == 40
    assert sh == 30


def test_girth_and_length_plus_girth():
    m = compute_metrics(
        PackageInput(
            length_cm=100,
            width_cm=40,
            height_cm=40,
            weight_kg=10,
            colli_count=1,
            recipient="business",
            delivery_mode="ombud",
            destination="se",
            is_pallet=False,
        )
    )
    assert m.girth_cm == 160
    assert m.length_plus_girth_cm == 260


def test_postnord_service_point_boundary():
    data = evaluate_all({
        "length_cm": 60,
        "width_cm": 40,
        "height_cm": 40,
        "weight_kg": 20,
        "colli_count": 1,
        "recipient": "business",
        "delivery_mode": "ombud",
        "destination": "se",
        "is_pallet": False,
    })
    assert data["ok"]
    sp = next(r for r in data["services"] if r["id"] == "postnord_service_point")
    assert sp["status"] == "ok"


def test_postnord_exceeds_longest():
    data = evaluate_all({
        "length_cm": 151,
        "width_cm": 10,
        "height_cm": 10,
        "weight_kg": 5,
        "colli_count": 1,
        "recipient": "business",
        "delivery_mode": "ombud",
        "destination": "se",
        "is_pallet": False,
    })
    sp = next(r for r in data["services"] if r["id"] == "postnord_service_point")
    assert sp["status"] == "exceeds"
    assert any("151" in x for x in sp["reasons"])


def test_dhl_service_point_one_colli():
    data = evaluate_all({
        "length_cm": 50,
        "width_cm": 40,
        "height_cm": 30,
        "weight_kg": 10,
        "colli_count": 2,
        "recipient": "private",
        "delivery_mode": "ombud",
        "destination": "se",
        "is_pallet": False,
    })
    dhl = next(r for r in data["services"] if r["id"] == "dhl_service_point")
    assert dhl["status"] == "exceeds"


def test_postnord_skrymmande_warning_not_block():
    data = evaluate_all({
        "length_cm": 121,
        "width_cm": 50,
        "height_cm": 20,
        "weight_kg": 15,
        "colli_count": 1,
        "recipient": "business",
        "delivery_mode": "ombud",
        "destination": "se",
        "is_pallet": False,
    })
    sp = next(r for r in data["services"] if r["id"] == "postnord_service_point")
    assert sp["status"] == "ok"
    assert sp.get("warnings")


def test_postnord_locker_exceeds_wide_box():
    data = evaluate_all({
        "length_cm": 50,
        "width_cm": 45,
        "height_cm": 30,
        "weight_kg": 5,
        "colli_count": 1,
        "recipient": "private",
        "delivery_mode": "ombud",
        "destination": "se",
        "is_pallet": False,
    })
    locker = next(r for r in data["services"] if r["id"] == "postnord_parcel_locker")
    sp = next(r for r in data["services"] if r["id"] == "postnord_service_point")
    assert locker["status"] == "exceeds"
    assert sp["status"] == "ok"


def test_dhl_sp_exceeds_when_volumetric_over_max():
    data = evaluate_all({
        "length_cm": 60,
        "width_cm": 45,
        "height_cm": 45,
        "weight_kg": 4.6,
        "colli_count": 1,
        "recipient": "private",
        "delivery_mode": "ombud",
        "destination": "se",
        "is_pallet": False,
    })
    dhl = next(r for r in data["services"] if r["id"] == "dhl_service_point")
    assert dhl["status"] == "exceeds"
    assert dhl["metrics"]["volumetric_kg"] > 20


def test_wide_ombud_suggests_dhl_stycke():
    data = evaluate_all({
        "length_cm": 116,
        "width_cm": 83.5,
        "height_cm": 15,
        "weight_kg": 7,
        "colli_count": 1,
        "recipient": "private",
        "delivery_mode": "ombud",
        "destination": "se",
        "is_pallet": False,
    })
    assert data["alternatives"]["needed"]
    notice = data.get("ombud_notice")
    assert notice and notice["primary"] == "DHL Freight Stycke"
    stycke = next(
        (s for s in data["suggested_freight"] if s["id"] == "dhl_stycke"),
        None,
    )
    assert stycke and stycke["status"] == "ok"
    assert stycke["switch_delivery_mode"] == "home"


def test_alternatives_when_ombud_fails():
    # All ombud parcel products exceed; home/business should still offer freight-capable options.
    data = evaluate_all({
        "length_cm": 185,
        "width_cm": 40,
        "height_cm": 40,
        "weight_kg": 10,
        "colli_count": 1,
        "recipient": "business",
        "delivery_mode": "ombud",
        "destination": "se",
        "is_pallet": False,
    })
    ombud = [s for s in data["services"] if s["status"] != "hidden"]
    assert ombud and all(s["status"] == "exceeds" for s in ombud)
    assert data["alternatives"]["needed"]
    modes = {o["delivery_mode"] for o in data["alternatives"]["options"]}
    assert "home" in modes or "business" in modes or "freight" in modes


def main() -> int:
    tests = [
        test_sort_dims_longest,
        test_girth_and_length_plus_girth,
        test_postnord_service_point_boundary,
        test_postnord_exceeds_longest,
        test_dhl_service_point_one_colli,
        test_postnord_skrymmande_warning_not_block,
        test_postnord_locker_exceeds_wide_box,
        test_dhl_sp_exceeds_when_volumetric_over_max,
        test_wide_ombud_suggests_dhl_stycke,
        test_alternatives_when_ombud_fails,
    ]
    for fn in tests:
        fn()
        print(f"OK {fn.__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())