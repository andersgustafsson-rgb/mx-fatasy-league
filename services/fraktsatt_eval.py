"""Evaluate parcel/freight inputs against carrier rules."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from services.fraktsatt_rules import (
    VOLUMETRIC_KG_PER_M3,
    FreightService,
    SERVICES,
)
from services.fraktsatt_types import PackageInput, PackageMetrics


def sort_dims(l: float, w: float, h: float) -> tuple[float, float, float]:
    dims = sorted((max(0.0, l), max(0.0, w), max(0.0, h)), reverse=True)
    return dims[0], dims[1], dims[2]


def compute_metrics(inp: PackageInput) -> PackageMetrics:
    lo, mid, sh = sort_dims(inp.length_cm, inp.width_cm, inp.height_cm)
    girth = 2.0 * (mid + sh)
    vol_m3 = (lo * mid * sh) / 1_000_000.0 if lo and mid and sh else 0.0
    vol_kg = vol_m3 * VOLUMETRIC_KG_PER_M3
    colli = max(1, int(inp.colli_count))
    w_piece = max(0.0, float(inp.weight_kg))
    return PackageMetrics(
        longest_cm=lo,
        middle_cm=mid,
        shortest_cm=sh,
        girth_cm=girth,
        length_plus_girth_cm=lo + girth,
        volume_m3=vol_m3,
        volumetric_kg=vol_kg,
        weight_per_piece_kg=w_piece,
        total_weight_kg=w_piece * colli,
        colli_count=colli,
    )


def _billable_kg(metrics: PackageMetrics, use_vol: bool) -> float:
    if not use_vol:
        return metrics.weight_per_piece_kg
    return max(metrics.weight_per_piece_kg, metrics.volumetric_kg)


def _mode_label(mode: str) -> str:
    return {"ombud": "Ombud", "home": "Hem", "business": "Företag"}.get(mode, mode)


def evaluate_service(
    svc: FreightService,
    inp: PackageInput,
    metrics: PackageMetrics,
) -> dict[str, Any]:
    reasons: list[str] = []
    warnings: list[str] = list(svc.warnings_doc)
    status = "ok"

    if inp.destination not in svc.shipment.destinations:
        return {
            "id": svc.id,
            "carrier": svc.carrier,
            "name": svc.name,
            "category": svc.category,
            "delivery_modes": sorted(svc.delivery_modes),
            "status": "hidden",
            "reasons": [],
            "warnings": [],
        }

    if inp.recipient not in svc.recipients:
        return {
            "id": svc.id,
            "carrier": svc.carrier,
            "name": svc.name,
            "category": svc.category,
            "delivery_modes": sorted(svc.delivery_modes),
            "status": "hidden",
            "reasons": [],
            "warnings": [],
        }

    if inp.delivery_mode not in svc.delivery_modes:
        return {
            "id": svc.id,
            "carrier": svc.carrier,
            "name": svc.name,
            "category": svc.category,
            "delivery_modes": sorted(svc.delivery_modes),
            "status": "hidden",
            "reasons": [],
            "warnings": [],
        }

    if svc.shipment.pallet_only and not inp.is_pallet:
        status = "exceeds"
        reasons.append("Tjänsten kräver pallgods — kryssa i att godset är pallastat.")
    if svc.shipment.parcel_only and inp.is_pallet:
        status = "exceeds"
        reasons.append("Pallgods — använd DHL Stycke/Pall/Parti i stället för paketombud.")

    d = svc.dimensions
    if d.min_length_cm is not None and metrics.longest_cm < d.min_length_cm:
        status = "exceeds"
        reasons.append(
            f"Längsta sidan är {metrics.longest_cm:.0f} cm; min är {d.min_length_cm:.0f} cm."
        )
    if d.min_width_cm is not None and metrics.middle_cm < d.min_width_cm:
        status = "exceeds"
        reasons.append(
            f"Medellånga sidan är {metrics.middle_cm:.0f} cm; min bredd/höjd kräver minst {d.min_width_cm:.0f} cm."
        )
    if d.min_height_cm is not None and metrics.shortest_cm < d.min_height_cm:
        status = "exceeds"
        reasons.append(
            f"Kortaste sidan är {metrics.shortest_cm:.1f} cm; min höjd är {d.min_height_cm:.1f} cm."
        )
    if d.max_longest_cm is not None and metrics.longest_cm > d.max_longest_cm:
        status = "exceeds"
        reasons.append(
            f"Längsta sidan är {metrics.longest_cm:.0f} cm; max är {d.max_longest_cm:.0f} cm."
        )
    if d.max_length_plus_girth_cm is not None and metrics.length_plus_girth_cm > d.max_length_plus_girth_cm:
        status = "exceeds"
        reasons.append(
            f"Längd + omkrets är {metrics.length_plus_girth_cm:.0f} cm; max är {d.max_length_plus_girth_cm:.0f} cm."
        )
    if d.max_width_cm is not None and metrics.middle_cm > d.max_width_cm:
        status = "exceeds"
        reasons.append(f"Bredd/höjd (mellan) {metrics.middle_cm:.0f} cm; max bredd {d.max_width_cm:.0f} cm.")
    if d.max_height_cm is not None and metrics.shortest_cm > d.max_height_cm:
        status = "exceeds"
        reasons.append(f"Höjd (kort) {metrics.shortest_cm:.0f} cm; max höjd {d.max_height_cm:.0f} cm.")

    w = svc.weight
    billable = _billable_kg(metrics, w.use_volumetric_billing)
    if w.max_kg_per_piece is not None and billable > w.max_kg_per_piece + 1e-9:
        status = "exceeds"
        if w.use_volumetric_billing and metrics.volumetric_kg > metrics.weight_per_piece_kg:
            reasons.append(
                f"Debiterad vikt (volym {metrics.volumetric_kg:.1f} kg) överskrider max "
                f"{w.max_kg_per_piece:.0f} kg per kolli."
            )
        else:
            reasons.append(
                f"Vikt är {metrics.weight_per_piece_kg:.1f} kg; max {w.max_kg_per_piece:.0f} kg per kolli."
            )

    if w.max_kg_per_shipment is not None and metrics.total_weight_kg > w.max_kg_per_shipment + 1e-9:
        status = "exceeds"
        reasons.append(
            f"Sändning totalt {metrics.total_weight_kg:.1f} kg ({metrics.colli_count} kollin); "
            f"max {w.max_kg_per_shipment:.0f} kg per sändning."
        )

    if svc.shipment.max_pieces == 1 and metrics.colli_count > 1:
        status = "exceeds"
        reasons.append(f"Max 1 kolli per sändning; angivet {metrics.colli_count} kollin.")

    shipment_vol = metrics.volume_m3 * metrics.colli_count
    if svc.id == "dsv_parcel_business" and shipment_vol > 0.36 + 1e-9:
        status = "exceeds"
        reasons.append(
            f"Sändningsvolym {shipment_vol:.3f} m³; max 0,36 m³ (DSV Parcel Business)."
        )

    if svc.id == "dhl_service_point" and metrics.volume_m3 > 0.3 + 1e-9:
        status = "exceeds"
        reasons.append(f"Volym {metrics.volume_m3:.3f} m³; max 0,3 m³ (DHL Service Point).")

    if status == "ok" and not reasons and svc.id == "dhl_parti":
        status = "check_rules"
        reasons.append("Partilast — bekräfta vikt och volym i DHL Freight-portalen.")

    status_labels = {
        "ok": "Godkänd",
        "exceeds": "Överskrider gräns",
        "check_rules": "Kontrollera villkor",
        "hidden": "Döljs",
    }

    return {
        "id": svc.id,
        "carrier": svc.carrier,
        "name": svc.name,
        "category": svc.category,
        "delivery_label": ", ".join(_mode_label(m) for m in sorted(svc.delivery_modes)),
        "status": status,
        "status_label": status_labels.get(status, status),
        "reasons": reasons,
        "warnings": warnings,
        "source": svc.source,
        "verified": svc.verified,
        "notes": svc.notes,
        "metrics": {
            "longest_cm": round(metrics.longest_cm, 1),
            "girth_cm": round(metrics.girth_cm, 1),
            "length_plus_girth_cm": round(metrics.length_plus_girth_cm, 1),
            "volumetric_kg": round(metrics.volumetric_kg, 2),
            "billable_kg_per_piece": round(billable, 2),
        },
    }


def _has_usable_option(rows: list[dict[str, Any]]) -> bool:
    return any(r.get("status") in ("ok", "check_rules") for r in rows if r.get("status") != "hidden")


def _eval_visible(inp: PackageInput, metrics: PackageMetrics) -> list[dict[str, Any]]:
    rows = [evaluate_service(svc, inp, metrics) for svc in SERVICES]
    return [r for r in rows if r.get("status") != "hidden"]


def build_alternatives(inp: PackageInput, metrics: PackageMetrics) -> dict[str, Any]:
    """When chosen delivery has no ok service, suggest other modes/products."""
    current = _eval_visible(inp, metrics)
    if _has_usable_option(current):
        return {"needed": False, "prompt": "", "options": []}

    mode_labels = {"ombud": "Ombud", "home": "Hemleverans", "business": "Företagsleverans"}
    options: list[dict[str, Any]] = []

    for mode in ("ombud", "home", "business"):
        if mode == inp.delivery_mode:
            continue
        alt_inp = replace(inp, delivery_mode=mode)
        rows = _eval_visible(alt_inp, metrics)
        ok_rows = [r for r in rows if r["status"] in ("ok", "check_rules")]
        if mode == "ombud":
            ok_rows = [r for r in ok_rows if r["category"] == "parcel"]
        if not ok_rows:
            continue
        ok_rows.sort(key=lambda r: (0 if r["status"] == "ok" else 1, r["carrier"], r["name"]))
        options.append(
            {
                "delivery_mode": mode,
                "delivery_label": mode_labels.get(mode, mode),
                "services": [
                    {
                        "carrier": r["carrier"],
                        "name": r["name"],
                        "status": r["status"],
                        "status_label": r.get("status_label", ""),
                    }
                    for r in ok_rows
                ],
            }
        )

    freight_rows = [
        evaluate_service(svc, inp, metrics)
        for svc in SERVICES
        if svc.category == "freight"
    ]
    freight_ok = [r for r in freight_rows if r.get("status") in ("ok", "check_rules")]
    if freight_ok and (inp.is_pallet or not options):
        freight_ok.sort(key=lambda r: (0 if r["status"] == "ok" else 1, r["carrier"], r["name"]))
        options.append(
            {
                "delivery_mode": "freight",
                "delivery_label": "Godstjänst (DHL Stycke/Pall/Parti)",
                "services": [
                    {
                        "carrier": r["carrier"],
                        "name": r["name"],
                        "status": r["status"],
                        "status_label": r.get("status_label", ""),
                    }
                    for r in freight_ok
                ],
            }
        )

    chosen = mode_labels.get(inp.delivery_mode, inp.delivery_mode)
    prompt = (
        f"Ingen godkänd ombuds-pakettjänst för «{chosen}» med dessa mått. "
        "Byt leveranssätt — t.ex. hemleverans med DHL Stycke om måtten kräver gods."
        if inp.delivery_mode == "ombud"
        else f"Ingen godkänd pakettjänst för «{chosen}» med dessa mått. "
        "Prova ett av alternativen nedan (ändra leveranssätt eller produkt)."
    )
    if inp.delivery_mode == "ombud" and not options:
        prompt += " Överväg också fler kollin, pall eller lättare emballage."

    return {"needed": bool(options), "prompt": prompt if options else "", "options": options}


def suggested_freight_if_ombud_fails(
    inp: PackageInput,
    metrics: PackageMetrics,
    parcel_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Freight products (e.g. DHL Stycke) that fit when ombud parcel does not."""
    if inp.delivery_mode != "ombud":
        return []
    if _has_usable_option(parcel_rows):
        return []

    mode = "home" if inp.recipient == "private" else "business"
    mode_phrase = {"home": "hemleverans", "business": "företagsleverans"}.get(mode, mode)
    alt_inp = replace(inp, delivery_mode=mode)
    rows: list[dict[str, Any]] = []
    for svc in SERVICES:
        if svc.category != "freight":
            continue
        row = evaluate_service(svc, alt_inp, metrics)
        if row.get("status") not in ("ok", "check_rules"):
            continue
        row = dict(row)
        row["suggested"] = True
        row["suggested_note"] = (
            f"Passar som {mode_phrase} (inte ombud). "
            "Byt leveranssätt i formuläret och boka denna godstjänst."
        )
        row["switch_delivery_mode"] = mode
        rows.append(row)

    def sort_key(r: dict[str, Any]) -> tuple[int, str, str]:
        order = {"ok": 0, "check_rules": 1, "exceeds": 2}
        return (order.get(r["status"], 5), r["carrier"], r["name"])

    rows.sort(key=sort_key)
    return rows


def ombud_failure_notice(
    inp: PackageInput,
    parcel_rows: list[dict[str, Any]],
    suggested_freight: list[dict[str, Any]],
    alternatives: dict[str, Any],
) -> dict[str, Any] | None:
    if inp.delivery_mode != "ombud":
        return None
    if _has_usable_option(parcel_rows):
        return None

    seen: set[str] = set()
    recommendations: list[dict[str, str]] = []
    for row in suggested_freight:
        if row.get("status") != "ok":
            continue
        label = f"{row['carrier']} {row['name']}"
        if label in seen:
            continue
        seen.add(label)
        recommendations.append({"label": label, "delivery_mode": row.get("switch_delivery_mode", "home")})

    mode_labels = {"home": "Hemleverans", "business": "Företagsleverans", "freight": "Godstjänst"}
    for opt in alternatives.get("options") or []:
        mode = opt.get("delivery_mode", "")
        for svc in opt.get("services") or []:
            if svc.get("status") != "ok":
                continue
            label = f"{svc.get('carrier', '')} {svc.get('name', '')}".strip()
            if label in seen:
                continue
            seen.add(label)
            recommendations.append(
                {"label": label, "delivery_mode": mode if mode != "freight" else "home"}
            )

    primary = recommendations[0]["label"] if recommendations else None
    hint = (
        f"Välj t.ex. {primary} med hem- eller företagsleverans (inte ombud)."
        if primary
        else "Byt leveranssätt eller boka gods/pall."
    )
    return {
        "title": "OBS — inga ombud duger",
        "message": (
            "Ingen ombuds-pakettjänst (PostNord Service Point, DSV Servicepoint, "
            "DHL Service Point) klarar måtten du angav."
        ),
        "recommendations": recommendations,
        "primary": primary,
        "hint": hint,
        "delivery_options": [
            {
                "delivery_mode": mode,
                "delivery_label": mode_labels.get(mode, mode),
            }
            for mode in ("home", "business")
            if any(o.get("delivery_mode") == mode for o in (alternatives.get("options") or []))
        ],
    }


def evaluate_all(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        inp = PackageInput(
            length_cm=float(payload.get("length_cm") or 0),
            width_cm=float(payload.get("width_cm") or 0),
            height_cm=float(payload.get("height_cm") or 0),
            weight_kg=float(payload.get("weight_kg") or 0),
            colli_count=int(payload.get("colli_count") or 1),
            recipient=str(payload.get("recipient") or "business").lower(),
            delivery_mode=str(payload.get("delivery_mode") or "ombud").lower(),
            destination=str(payload.get("destination") or "se").lower(),
            is_pallet=bool(payload.get("is_pallet")),
        )
    except (TypeError, ValueError) as e:
        return {"ok": False, "error": f"Ogiltiga indata: {e}"}

    if inp.length_cm <= 0 or inp.width_cm <= 0 or inp.height_cm <= 0:
        return {"ok": False, "error": "Ange längd, bredd och höjd större än 0."}
    if inp.weight_kg <= 0:
        return {"ok": False, "error": "Ange vikt större än 0."}

    metrics = compute_metrics(inp)
    results = [evaluate_service(svc, inp, metrics) for svc in SERVICES]
    visible = [r for r in results if r["status"] != "hidden"]

    def sort_key(r: dict[str, Any]) -> tuple[int, str, str]:
        order = {"ok": 0, "check_rules": 1, "exceeds": 2, "hidden": 9}
        return (order.get(r["status"], 5), r["carrier"], r["name"])

    visible.sort(key=sort_key)

    parcel_rows = [r for r in visible if r.get("category") == "parcel"]
    suggested_freight = suggested_freight_if_ombud_fails(inp, metrics, parcel_rows)

    alternatives = build_alternatives(inp, metrics)
    ombud_notice = ombud_failure_notice(inp, parcel_rows, suggested_freight, alternatives)

    return {
        "ok": True,
        "input": {
            "recipient": inp.recipient,
            "delivery_mode": inp.delivery_mode,
            "destination": inp.destination,
            "is_pallet": inp.is_pallet,
            "colli_count": inp.colli_count,
        },
        "dimensions": {
            "longest_cm": round(metrics.longest_cm, 1),
            "middle_cm": round(metrics.middle_cm, 1),
            "shortest_cm": round(metrics.shortest_cm, 1),
            "girth_cm": round(metrics.girth_cm, 1),
            "length_plus_girth_cm": round(metrics.length_plus_girth_cm, 1),
            "volume_m3": round(metrics.volume_m3, 4),
            "volumetric_kg": round(metrics.volumetric_kg, 2),
        },
        "services": visible,
        "suggested_freight": suggested_freight,
        "ombud_notice": ombud_notice,
        "alternatives": alternatives,
    }