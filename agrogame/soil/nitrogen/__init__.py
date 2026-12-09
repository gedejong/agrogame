"""Soil nitrogen cycle: mineralization, nitrification, denitrification, NH3
volatilization, leaching, uptake and the N-cycle proton budget.

Docs: https://github.com/gedejong/agrogame/blob/main/docs/nitrogen.md
"""

from __future__ import annotations

from .events import (
    MassFlowNSupplyComputed,
    NutrientLeached,
    NitrificationOccurred,
    ProtonLoadOccurred,
    VolatilizationOccurred,
)
from .params import NitrogenRateParams
from .state import SoilNitrogenState
from .types import NitrogenFluxes
from .module import NitrogenCycle

__all__ = [
    "MassFlowNSupplyComputed",
    "NutrientLeached",
    "NitrificationOccurred",
    "ProtonLoadOccurred",
    "VolatilizationOccurred",
    "NitrogenRateParams",
    "SoilNitrogenState",
    "NitrogenFluxes",
    "NitrogenCycle",
]
