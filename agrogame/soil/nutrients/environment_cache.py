"""Shared per-layer environmental cache for the nutrient cycles (#322).

The nutrient cycles read the same slowly-varying per-layer signals, kept
fresh by the same domain events:

- nitrogen: pH (default 7.0) and root fractions, renormalised to sum 1;
- phosphorus and sulfur: pH (default 6.8) and root fractions, padded but
  not renormalised;
- micronutrients: pH only (default 6.8); the root handler is not subscribed.

No cycle reads the microbial activity index or the fungal:bacterial fraction
(ADR-025 clause 2), so the cache does not hold them.

``EnvironmentalCache`` owns those caches and their event handlers and wires
them to the bus. Cycles compose it and read the cached lists directly.
The initial pH and the root-fraction normalisation are set per cycle.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from agrogame.events import EventBus
from agrogame.params.memory import RuntimeMemory

if TYPE_CHECKING:
    from agrogame.plant.roots.events import RootDistributionUpdated
    from agrogame.soil.chemistry.events import SoilPHUpdated


class EnvironmentalCache(RuntimeMemory):
    """Per-layer environmental signals shared across nutrient cycles.

    Owns the pH and root-fraction caches and the two event handlers that
    keep them current, subscribing the requested subset to the bus.

    The cached lists are exposed as public attributes so the owning cycle
    can read (and, for the historical test hooks, mutate) them in place:

    - ``ph_by_layer``: list[float], length ``n_layers``.
    - ``root_fractions``: list[float] | None — ``None`` until the first
      ``RootDistributionUpdated`` is seen.

    Args:
        event_bus: Bus to subscribe the enabled handlers to.
        n_layers: Number of soil layers.
        initial_ph: Default pH seeded into every layer (7.0 for N, 6.8 for
            P, S and micronutrients).
        normalize_root_fractions: When ``True`` (nitrogen), incoming root
            fractions are clamped to non-negative, renormalised to sum 1.0
            and trimmed/padded to ``n_layers``. When ``False`` (P and S),
            fractions are stored as received, padded (never trimmed) to at
            least ``n_layers``.
        subscribe_ph: Subscribe the pH handler.
        subscribe_roots: Subscribe the root-distribution handler.
    """

    # Saved with the owning cycle (#577); restored in place, so a cycle that
    # aliases one of these lists keeps the alias. A save from before #738
    # also carries the removed microbe names; restore ignores them.
    _MEMORY = ("ph_by_layer", "root_fractions")
    # The root fractions reset with the crop; the soil signals survive it (#583).
    _CROP_MEMORY = ("root_fractions",)

    def __init__(
        self,
        event_bus: EventBus,
        n_layers: int,
        *,
        initial_ph: float = 7.0,
        normalize_root_fractions: bool = True,
        subscribe_ph: bool = True,
        subscribe_roots: bool = True,
    ) -> None:
        # Local imports avoid a package-init import cycle: importing the
        # chemistry/roots event packages at module load time would
        # pull their ``__init__`` chains (chemistry → phosphorus → nutrients)
        # before this package finishes initialising (#322).
        from agrogame.plant.roots.events import RootDistributionUpdated
        from agrogame.soil.chemistry.events import SoilPHUpdated

        self._n_layers = n_layers
        self._normalize_root_fractions = normalize_root_fractions

        self.ph_by_layer: list[float] = [initial_ph] * n_layers
        self.root_fractions: list[float] | None = None

        if subscribe_ph:
            event_bus.subscribe(SoilPHUpdated, self._on_soil_ph_updated)
        if subscribe_roots:
            event_bus.subscribe(RootDistributionUpdated, self._on_root_distribution)

    # --- Event handlers -------------------------------------------------
    def _on_soil_ph_updated(self, event: SoilPHUpdated) -> None:
        if 0 <= event.layer < self._n_layers:
            self.ph_by_layer[event.layer] = float(event.ph)

    def _on_root_distribution(self, event: RootDistributionUpdated) -> None:
        if self._normalize_root_fractions:
            fracs = [max(0.0, f) for f in event.fractions]
            s = sum(fracs) or 1.0
            fracs = [f / s for f in fracs]
            if len(fracs) >= self._n_layers:
                self.root_fractions = fracs[: self._n_layers]
            else:
                pad = [0.0] * (self._n_layers - len(fracs))
                self.root_fractions = fracs + pad
        else:
            fracs = list(event.fractions)
            if len(fracs) < self._n_layers:
                fracs = fracs + [0.0] * (self._n_layers - len(fracs))
            self.root_fractions = fracs
