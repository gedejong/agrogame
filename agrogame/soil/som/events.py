"""SOM decomposition diagnostic events."""

from __future__ import annotations

from dataclasses import dataclass
from agrogame.events import BaseEvent


@dataclass(frozen=True)
class SOMDecomposed(BaseEvent):
    """Diagnostic: SOM decomposition occurred in a layer."""

    layer: int
    pool: str  # "labile", "intermediate", "stable"
    decomposed_c_kg_ha: float
    mineralized_n_kg_ha: float
    # (CO2 + microbial C) / pool C before decomposition; organic P and S are
    # released by this share (#738, ADR-025 clause 3).
    c_loss_fraction: float = 0.0


@dataclass(frozen=True)
class CO2Respired(BaseEvent):
    """Diagnostic: CO2 respired from SOM decomposition."""

    layer: int
    co2_c_kg_ha: float
