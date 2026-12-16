"""Shared types for fraktsätt evaluation."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PackageInput:
    length_cm: float
    width_cm: float
    height_cm: float
    weight_kg: float
    colli_count: int
    recipient: str
    delivery_mode: str
    destination: str
    is_pallet: bool


@dataclass
class PackageMetrics:
    longest_cm: float
    middle_cm: float
    shortest_cm: float
    girth_cm: float
    length_plus_girth_cm: float
    volume_m3: float
    volumetric_kg: float
    weight_per_piece_kg: float
    total_weight_kg: float
    colli_count: int