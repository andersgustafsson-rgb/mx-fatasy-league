"""Carrier product limits — sources and verified dates in each SERVICE entry.

Update limits here; UI and tests read from this module only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

VOLUMETRIC_KG_PER_M3 = 280  # PostNord / DSV / DHL parcel — per carrier notes

Recipient = Literal["private", "business"]
DeliveryMode = Literal["ombud", "home", "business"]
Destination = Literal["se"]  # phase 1
Category = Literal["parcel", "freight"]
StatusKind = Literal["ok", "exceeds", "check_rules", "hidden"]

VerifierdNote = str  # ISO date + URL in source field


@dataclass(frozen=True)
class DimensionLimits:
    min_length_cm: float | None = None
    min_width_cm: float | None = None
    min_height_cm: float | None = None
    max_longest_cm: float | None = None
    max_length_plus_girth_cm: float | None = None
    max_width_cm: float | None = None
    max_height_cm: float | None = None


@dataclass(frozen=True)
class WeightLimits:
    max_kg_per_piece: float | None = None
    max_kg_per_shipment: float | None = None
    min_kg_per_piece: float | None = None
    use_volumetric_billing: bool = False


@dataclass(frozen=True)
class ShipmentRules:
    max_pieces: int | None = None
    requires_pallet: bool = False
    pallet_only: bool = False
    parcel_only: bool = True
    destinations: frozenset[str] = frozenset({"se"})


@dataclass(frozen=True)
class FreightService:
    id: str
    carrier: str
    name: str
    category: Category
    delivery_modes: frozenset[str]
    recipients: frozenset[str]
    dimensions: DimensionLimits
    weight: WeightLimits
    shipment: ShipmentRules = field(default_factory=ShipmentRules)
    source: str = ""
    verified: str = ""  # YYYY-MM-DD
    notes: str = ""
    warnings_doc: tuple[str, ...] = ()


# --- PostNord (företag inrikes paket) ---
# https://www.postnord.se/foretag/forberedelser/matt-och-vikt verified 2025-11-26

_PN_SP = DimensionLimits(
    min_length_cm=15,
    min_width_cm=10,
    min_height_cm=1.5,
    max_longest_cm=150,
    max_length_plus_girth_cm=300,
    max_width_cm=70,
    max_height_cm=115,
)
_PN_HOME_PARCEL = DimensionLimits(
    min_length_cm=15,
    min_width_cm=10,
    min_height_cm=1.5,
    max_longest_cm=175,
    max_length_plus_girth_cm=300,
    max_width_cm=70,
    max_height_cm=115,
)
_PN_WEIGHT = WeightLimits(
    max_kg_per_piece=35.0,
    use_volumetric_billing=True,
)

SERVICES: tuple[FreightService, ...] = (
    FreightService(
        id="postnord_service_point",
        carrier="PostNord",
        name="Service Point",
        category="parcel",
        delivery_modes=frozenset({"ombud"}),
        recipients=frozenset({"private", "business"}),
        dimensions=_PN_SP,
        weight=_PN_WEIGHT,
        shipment=ShipmentRules(max_pieces=None),
        source="https://www.postnord.se/foretag/forberedelser/matt-och-vikt",
        verified="2025-11-26",
        notes="Ombud/leverans till utlämningsställe.",
        warnings_doc=(
            "Skrymmande: längd >120 cm och/eller bredd >60 cm.",
            "Volymvikt 280 kg/m³ kan debiteras om högre än verklig vikt.",
        ),
    ),
    FreightService(
        id="postnord_parcel_locker",
        carrier="PostNord",
        name="Parcel Locker (paketbox)",
        category="parcel",
        delivery_modes=frozenset({"ombud"}),
        recipients=frozenset({"private", "business"}),
        dimensions=DimensionLimits(
            min_length_cm=15,
            min_width_cm=10,
            min_height_cm=1.5,
            max_longest_cm=60,
            max_length_plus_girth_cm=300,
            max_width_cm=39,
            max_height_cm=37,
        ),
        weight=_PN_WEIGHT,
        shipment=ShipmentRules(max_pieces=None),
        source="PostNord paketbox; mått ca 60×39×37 cm",
        verified="2025-11-26",
        notes="Förutsätter boxlås — mindre maxmått än vanligt ombud.",
        warnings_doc=(
            "Smalare maxmått än Service Point — kontrollera om ordern kräver box.",
            "Skrymmande/särskild hantering som vanliga paket.",
        ),
    ),
    FreightService(
        id="postnord_home",
        carrier="PostNord",
        name="Home",
        category="parcel",
        delivery_modes=frozenset({"home"}),
        recipients=frozenset({"private", "business"}),
        dimensions=_PN_HOME_PARCEL,
        weight=_PN_WEIGHT,
        source="https://www.postnord.se/foretag/forberedelser/matt-och-vikt",
        verified="2025-11-26",
        notes="Samma måttgrupp som Parcel på PostNords sida.",
        warnings_doc=(
            "Skrymmande: längd >120 cm och/eller bredd >60 cm.",
            "Volymvikt 280 kg/m³ kan debiteras.",
        ),
    ),
    FreightService(
        id="postnord_parcel",
        carrier="PostNord",
        name="Parcel",
        category="parcel",
        delivery_modes=frozenset({"home", "business"}),
        recipients=frozenset({"private", "business"}),
        dimensions=_PN_HOME_PARCEL,
        weight=_PN_WEIGHT,
        source="https://www.postnord.se/foretag/forberedelser/matt-och-vikt",
        verified="2025-11-26",
        notes="Tekniskt samma maxmått som Home; eget produktnamn vid bokning.",
        warnings_doc=(
            "Skrymmande: längd >120 cm och/eller bredd >60 cm.",
            "Volymvikt 280 kg/m³ kan debiteras.",
        ),
    ),
    # --- DSV ---
    # https://www.dsv.com/sv-se/vara-losningar/transportsatt/vagtransport/paket verified 2025-11-26
    FreightService(
        id="dsv_parcel_servicepoint",
        carrier="DSV",
        name="Parcel Servicepoint",
        category="parcel",
        delivery_modes=frozenset({"ombud"}),
        recipients=frozenset({"private", "business"}),
        dimensions=DimensionLimits(
            max_longest_cm=180,
            max_length_plus_girth_cm=300,
        ),
        weight=WeightLimits(max_kg_per_piece=20.0),
        source="https://www.dsv.com/sv-se/vara-losningar/transportsatt/vagtransport/paket",
        verified="2025-11-26",
        notes="Maxlängd 1,8 m; längd + omkrets 3 m.",
    ),
    FreightService(
        id="dsv_parcel_home",
        carrier="DSV",
        name="Parcel Home",
        category="parcel",
        delivery_modes=frozenset({"home"}),
        recipients=frozenset({"private"}),
        dimensions=DimensionLimits(
            max_longest_cm=200,
            max_length_plus_girth_cm=300,
        ),
        weight=WeightLimits(
            max_kg_per_piece=30.0,
            max_kg_per_shipment=99.0,
        ),
        shipment=ShipmentRules(max_pieces=99),
        source="https://www.dsv.com/sv-se/vara-losningar/transportsatt/vagtransport/paket",
        verified="2025-11-26",
        notes="Max 30 kg/kolli, max 99 kg eller 99 kollin per sändning.",
    ),
    FreightService(
        id="dsv_parcel_business",
        carrier="DSV",
        name="Parcel Business",
        category="parcel",
        delivery_modes=frozenset({"business"}),
        recipients=frozenset({"business"}),
        dimensions=DimensionLimits(),
        weight=WeightLimits(
            max_kg_per_piece=30.0,
            max_kg_per_shipment=99.0,
            use_volumetric_billing=True,
        ),
        shipment=ShipmentRules(max_pieces=None),
        source="https://www.dsv.com/sv-se/vara-losningar/transportsatt/vagtransport/paket",
        verified="2025-11-26",
        notes="Max 0,36 m³ eller 99 kg per sändning; 30 kg/kolli.",
    ),
    # --- DHL Freight (inrikes, off. produktmanual v5.17.2 / prislistor) ---
    FreightService(
        id="dhl_service_point",
        carrier="DHL Freight",
        name="Service Point",
        category="parcel",
        delivery_modes=frozenset({"ombud"}),
        recipients=frozenset({"private", "business"}),
        dimensions=DimensionLimits(
            min_length_cm=15,
            min_width_cm=11,
            min_height_cm=3.5,
            max_longest_cm=150,
            max_length_plus_girth_cm=300,
        ),
        weight=WeightLimits(
            max_kg_per_piece=20.0,
            max_kg_per_shipment=20.0,
            use_volumetric_billing=True,
        ),
        shipment=ShipmentRules(max_pieces=1),
        source="DHL Freight Sweden Product Manual v5.17.2 (Service Point B2C); "
        "dhl.com/se-freight price list ServicePoint",
        verified="2025-11-26",
        notes="Endast enkollisändning. Maskinsorterbart. Ev. box-max 68×48×60 cm.",
        warnings_doc=(
            "Längd >120 cm kan ge avgift (DHL tillval).",
            "Volymvikt 280 kg/m³; maxvolym 0,3 m³.",
        ),
    ),
    FreightService(
        id="dhl_paket",
        carrier="DHL Freight",
        name="Paket",
        category="parcel",
        delivery_modes=frozenset({"business", "home"}),
        recipients=frozenset({"private", "business"}),
        dimensions=DimensionLimits(
            max_longest_cm=200,
            max_length_plus_girth_cm=300,
        ),
        weight=WeightLimits(
            max_kg_per_piece=31.5,
            use_volumetric_billing=True,
        ),
        source="DHL Freight Sweden Product Manual v5.17.2 (DHL PAKET / domestic parcel)",
        verified="2025-11-26",
        notes="Kontrollera exakt produktkod (209–212) i bokningssystem.",
        warnings_doc=("Volymvikt 280 kg/m³ där tillämpligt.",),
    ),
    FreightService(
        id="dhl_home_delivery",
        carrier="DHL Freight",
        name="Home Delivery",
        category="parcel",
        delivery_modes=frozenset({"home"}),
        recipients=frozenset({"private"}),
        dimensions=DimensionLimits(
            max_longest_cm=200,
            max_length_plus_girth_cm=300,
        ),
        weight=WeightLimits(
            max_kg_per_piece=31.5,
            use_volumetric_billing=True,
        ),
        source="DHL Freight Sweden Product Manual v5.17.2 (Doorstep / Home)",
        verified="2025-11-26",
        notes="Hemleverans B2C; gränser liknar Paket — verifiera tillval i portal.",
    ),
    FreightService(
        id="dhl_stycke",
        carrier="DHL Freight",
        name="Stycke",
        category="freight",
        delivery_modes=frozenset({"business", "home"}),
        recipients=frozenset({"private", "business"}),
        dimensions=DimensionLimits(
            max_longest_cm=599,
            max_length_plus_girth_cm=400,
        ),
        weight=WeightLimits(max_kg_per_piece=1000.0),
        shipment=ShipmentRules(
            parcel_only=False,
            requires_pallet=False,
            max_pieces=None,
        ),
        source="DHL Freight Sweden Product Manual v5.17.2 (DHL STYCKE)",
        verified="2025-11-26",
        notes="Godstjänst — inte ombudspaket. Maxvikt/dimensioner per manual.",
        warnings_doc=(
            "Över 35 kg hos PostNord kräver normalt pall — överväg Pall/Parti.",
        ),
    ),
    FreightService(
        id="dhl_pall",
        carrier="DHL Freight",
        name="Pall",
        category="freight",
        delivery_modes=frozenset({"business", "home"}),
        recipients=frozenset({"private", "business"}),
        dimensions=DimensionLimits(
            max_longest_cm=240,
            max_width_cm=120,
            max_height_cm=220,
        ),
        weight=WeightLimits(max_kg_per_piece=1000.0),
        shipment=ShipmentRules(
            parcel_only=False,
            pallet_only=True,
            requires_pallet=True,
        ),
        source="DHL Freight Sweden Product Manual v5.17.2; PostNord pallguide (jämförelse)",
        verified="2025-11-26",
        notes="Kräver pallgods. Helpall max ca 120×80×220 inrikes.",
        warnings_doc=("Privat mottagare: pall max ca 700 kg hos PostNord.",),
    ),
    FreightService(
        id="dhl_parti",
        carrier="DHL Freight",
        name="Parti",
        category="freight",
        delivery_modes=frozenset({"business"}),
        recipients=frozenset({"business"}),
        dimensions=DimensionLimits(),
        weight=WeightLimits(max_kg_per_shipment=24000.0),
        shipment=ShipmentRules(
            parcel_only=False,
            pallet_only=False,
        ),
        source="DHL Freight Sweden Product Manual v5.17.2 (DHL PARTI)",
        verified="2025-11-26",
        notes="Godstjänst / partilast — Kontrollera villkor för exakt volym och hantering.",
    ),
)


def services_for_carrier(carrier: str) -> list[FreightService]:
    return [s for s in SERVICES if s.carrier == carrier]