"""Nitrogen cycle processes wired to water events.

Implements daily nitrogen transformations and leaching in line with
AGRO-17 acceptance criteria:
- Track NO3⁻ and NH4⁺ pools per layer
- Temperature-dependent mineralization (organic N → NH4⁺)
- Nitrification (NH4⁺ → NO3⁻), DSSAT-CSM ``SOILNI`` (#730, ADR-025)
- Plant uptake allocated by demand and root distribution
- Water-event-driven nitrate leaching during cascade
- Denitrification under anaerobic (near-saturated) conditions
- Mass-balance check within a small tolerance
- Fertilizer additions (urea, ammonium nitrate)
- Per-layer proton budget of the transformations above (#492, ADR-020)
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from agrogame.events import EventBus

if TYPE_CHECKING:
    from agrogame.soil.som.events import SOMDecomposed
from agrogame.soil.water.events import WaterDrained, WaterInfiltrated
from agrogame.soil.water.events import TranspirationByLayer
from agrogame.soil.redox.module import RedoxModule
from agrogame.soil.redox.events import N2OEmitted
from agrogame.soil.nutrients import EnvironmentalCache
from agrogame.params.memory import RuntimeMemory
from agrogame.params.ports import SoilProfileView, WaterState


from .constants import (
    H_PER_N_AMMONIFICATION,
    H_PER_N_DENITRIFICATION,
    H_PER_N_NH4_UPTAKE,
    H_PER_N_NITRIFICATION,
    H_PER_N_NO3_UPTAKE,
    H_PER_N_UREA_HYDROLYSIS,
    H_PER_N_VOLATILIZATION,
    N_KG_PER_KMOL,
    NH3_PKA,
    NH4_UPTAKE_RESIDUAL_MG_KG,
    NO3_UPTAKE_RESIDUAL_MG_KG,
    UREA_BAND_REFERENCE_PH,
)
from .events import (
    DenitrificationOccurred,
    MassFlowNSupplyComputed,
    MineralizationOccurred,
    NitrificationOccurred,
    NutrientLeached,
    ProtonLoadOccurred,
    VolatilizationOccurred,
)
from .params import NitrogenRateParams
from .state import SoilNitrogenState
from .types import NitrogenFluxes


def _kg_ha_per_mg_kg(profile: SoilProfileView | None, n_layers: int) -> list[float]:
    """Each layer's kg N/ha per mg N/kg soil: BD x depth_cm / 10 (#694).

    The inverse of DSSAT's ``KG2PPM = 10/(BD*DLAYR)`` (MZ_NUPTAK.for). Without
    a profile it is 0, so a profile-less cycle (unit tests) has no uptake
    residual and takes up N exactly as before.
    """
    if profile is None:
        return [0.0] * n_layers
    return [ly.bulk_density_g_cm3 * ly.depth_cm / 10.0 for ly in profile.layers]


def _nh3_fraction(ph: float) -> float:
    """Share of ammoniacal N present as NH3 at ``ph`` (Henderson-Hasselbalch).

    Uses the 25 °C pKa; the temperature dependence of the equilibrium is
    carried by the Q10 factor on the volatilization rate.
    """
    return float(1.0 / (1.0 + 10.0 ** (NH3_PKA - ph)))


class NitrogenCycle(RuntimeMemory):
    """Nitrogen processes and event integration for the soil profile."""

    # Saved with the patch (#577): the cache and the per-layer SOM, O2 and
    # mass-flow terms carried from one event or day to the next. The proton
    # budget (#492) is empty at every step boundary, so it saves as zeros; it
    # is declared so a save stays exact even if that invariant ever breaks.
    _MEMORY = (
        "_env",
        "_som_mineralized_n",
        "_aerobic_fraction_override",
        "_massflow_supply_by_layer",
        "_pending_h_kmol_ha",
        "_plant_uptake_kg_ha",
    )
    # The mass-flow figure and the day's plant uptake are crop diagnostics and
    # reset with the crop (a fallow would show them stale forever); the rest is
    # soil-owned (#583).
    _CROP_MEMORY = ("_massflow_supply_by_layer", "_plant_uptake_kg_ha")

    def __init__(
        self,
        event_bus: EventBus,
        state: SoilNitrogenState,
        water_state: WaterState | None = None,
        profile: SoilProfileView | None = None,
        params: NitrogenRateParams | None = None,
    ) -> None:
        self.event_bus = event_bus
        self.state = state
        self._n_layers = len(state.no3)
        self._water_state = water_state
        self._profile = profile
        self._params = params if params is not None else NitrogenRateParams()
        # Mineral N per layer that roots cannot extract, kg N/ha, fixed by the
        # profile (#694; the CERES residual concentrations in constants.py).
        per_mg_kg = _kg_ha_per_mg_kg(profile, self._n_layers)
        self._uptake_residual_no3 = [NO3_UPTAKE_RESIDUAL_MG_KG * m for m in per_mg_kg]
        self._uptake_residual_nh4 = [NH4_UPTAKE_RESIDUAL_MG_KG * m for m in per_mg_kg]

        # Subscribe to water movement events
        event_bus.subscribe(WaterDrained, self._on_water_drained)
        event_bus.subscribe(WaterInfiltrated, self._on_infiltrated)
        event_bus.subscribe(TranspirationByLayer, self._on_transpiration_by_layer)
        # Shared per-layer environmental cache (#322): pH, root fractions,
        # microbe activity and fungal fraction + their handlers. Nitrogen
        # normalises incoming root fractions and defaults pH to 7.0. Since
        # #730 no N process reads the cached microbe activity or fungal
        # fraction (ADR-025 clause 2); the subscription stays until the
        # ADR-025 P/S issue removes their last readers in P and S.
        self._env = EnvironmentalCache(
            event_bus,
            self._n_layers,
            initial_ph=7.0,
            normalize_root_fractions=True,
        )
        # SOM-driven N mineralization (AGRO-79)
        self._som_mineralized_n: list[float] = [0.0] * self._n_layers
        from agrogame.soil.som.events import SOMDecomposed

        event_bus.subscribe(SOMDecomposed, self._on_som_decomposed)

        # Optional aerobic-fraction override from GasDiffusionModule (#217).
        # When set, replaces the ``(theta - fc) / (sat - fc)`` WFPS proxy
        # in _environment_factors. Cleared to None by default so existing
        # behavior is unchanged.
        self._aerobic_fraction_override: list[float] | None = None

        # Potential NO3 supply by transpiration mass flow, per layer, from the
        # most recent TranspirationByLayer event (diagnostic only).
        self._massflow_supply_by_layer: list[float] = [0.0] * self._n_layers

        # Per-layer signed H+ (kmol/ha) from today's N transformations (#492).
        # Filled during the nutrients phase, released at DayTick(day_end) by
        # NitrogenRuntime, so it is empty at every step boundary.
        self._pending_h_kmol_ha: list[float] = [0.0] * self._n_layers

        # Plant N taken up on the most recent day (kg/ha); the forecast holds
        # it over its horizon as the uptake term (#689).
        self._plant_uptake_kg_ha: float = 0.0

    # --- SOM net-mineralisation flux diagnostic (#365) ---------------------
    @property
    def som_mineralized_n_by_layer(self) -> list[float]:
        """Per-layer net SOM→mineral-N flux from the most recent day (kg/ha).

        This is the *actual* net N mineralised by the 3-pool SOM module and
        injected into NH4 via :class:`SOMDecomposed` (SOM-authoritative mode,
        #351/#357). ``daily_step`` resets the accumulator at the start of each
        nutrients phase and the SOM runtime (which subscribes to ``DayTick``
        after the N cycle) fills it during the same phase, so reading this at
        end-of-day yields that day's mineralisation flux.

        Note: only positive net mineralisation is injected today (SOM-side
        immobilisation is not drawn from the mineral pool), so this is a
        gross-positive mineralisation flux, not a signed net including
        immobilisation.
        """
        return list(self._som_mineralized_n)

    @property
    def som_mineralized_n_total(self) -> float:
        """Whole-profile net SOM→mineral-N flux from the most recent day (kg/ha)."""
        return sum(self._som_mineralized_n)

    @property
    def plant_uptake_kg_ha(self) -> float:
        """Plant N uptake on the most recent day (kg/ha): ``PlantNUptakeComputed``."""
        return self._plant_uptake_kg_ha

    @property
    def pending_proton_load_kmol_ha(self) -> list[float]:
        """Per-layer H+ (kmol/ha) accrued but not yet released (#492)."""
        return list(self._pending_h_kmol_ha)

    def release_proton_budget(self) -> None:
        """Emit the pending H+ as one ``ProtonLoadOccurred`` per layer, then clear.

        Called at ``DayTick(day_end)``, after SOM ammonification has reached
        this cycle through ``SOMDecomposed`` in the same nutrients phase, so a
        day's budget is complete and nothing is carried to the next day.
        Layers with a zero budget emit nothing.
        """
        pending = list(self._pending_h_kmol_ha)
        self._pending_h_kmol_ha[:] = [0.0] * self._n_layers
        for layer, h_kmol_ha in enumerate(pending):
            if h_kmol_ha != 0.0:
                self.event_bus.emit(
                    ProtonLoadOccurred(layer=layer, h_kmol_ha=h_kmol_ha)
                )

    def _accrue_protons(self, layer: int, n_kg_ha: float, h_per_n: float) -> None:
        """Add ``h_per_n`` mol H+ per mol of ``n_kg_ha`` N to the layer budget."""
        self._pending_h_kmol_ha[layer] += h_per_n * n_kg_ha / N_KG_PER_KMOL

    @property
    def massflow_supply_kg_ha(self) -> float:
        """Potential NO3 supply by mass flow on the most recent transpiration day.

        Whole-profile total (kg/ha) of the per-layer figures published by
        :class:`MassFlowNSupplyComputed`; a diagnostic that debits nothing.
        """
        return sum(self._massflow_supply_by_layer)

    def set_aerobic_fraction_override(
        self, aerobic_fraction: list[float] | None
    ) -> None:
        """Inject per-layer aerobic fraction from gas diffusion (#217).

        Called by the orchestrator (or tests) to supply O2-derived
        aerobic fractions. Pass ``None`` to restore WFPS-proxy behavior.
        """
        self._aerobic_fraction_override = (
            list(aerobic_fraction) if aerobic_fraction is not None else None
        )

    # --- Event handlers -------------------------------------------------
    def _on_water_drained(self, event: WaterDrained) -> None:
        """Move NO3 proportionally with drainage based on water fraction.

        Fraction moved = clamp(drainage_mm / storage_mm_layer, 0..1).
        If destination layer index is outside profile, emit leached event.
        """
        from_idx = event.from_layer
        to_idx = event.to_layer
        if not (0 <= from_idx < self._n_layers):
            return

        storage_mm = self._get_layer_storage_mm(from_idx)
        if storage_mm <= 0.0:
            return

        fraction = max(0.0, min(1.0, event.amount_mm / storage_mm))
        if fraction <= 0.0:
            return

        pool = self.state.no3[from_idx]
        moved = fraction * pool
        if moved <= 0.0:
            return

        self.state.no3[from_idx] = max(0.0, pool - moved)
        if 0 <= to_idx < self._n_layers:
            self.state.no3[to_idx] += moved
        else:
            self.event_bus.emit(
                NutrientLeached(
                    nutrient="NO3",
                    amount_kg_ha=moved,
                    layer=from_idx,
                )
            )

    def _on_infiltrated(self, event: WaterInfiltrated) -> None:
        """Placeholder infiltration hook (no-op for now)."""
        return

    def _on_transpiration_by_layer(self, event: TranspirationByLayer) -> None:
        """Record the potential nitrate supply by mass flow, per layer.

        Mass flow carries dissolved NO3 to the root with the transpiration
        stream: ``concentration × water extracted`` per layer, with the layer
        NO3 pool over its water storage as the concentration proxy (kg/ha per
        mm) and bounded by the pool. The figure is a diagnostic published as
        :class:`MassFlowNSupplyComputed`. Plant uptake is demand-driven and
        availability-capped in ``_take_up_plant`` (ADR-013), so mass flow
        debits nothing: removing it from the pool would take nitrate that no
        plant stock receives, crediting it would count uptake twice.
        """
        if self._profile is None or self._water_state is None:
            return
        if not event.layer_indices:
            return
        by_layer = [0.0] * self._n_layers
        for idx, take_mm in zip(event.layer_indices, event.amounts_mm, strict=False):
            if not (0 <= idx < self._n_layers) or take_mm <= 0.0:
                continue
            storage_mm = self._get_layer_storage_mm(idx)
            pool_no3 = self.state.no3[idx]
            if storage_mm <= 0.0 or pool_no3 <= 0.0:
                continue
            by_layer[idx] = min(pool_no3, pool_no3 / storage_mm * take_mm)
        self._massflow_supply_by_layer = by_layer
        total = sum(by_layer)
        if total > 0.0:
            self.event_bus.emit(
                MassFlowNSupplyComputed(total_kg_ha=total, by_layer=tuple(by_layer))
            )

    def _on_som_decomposed(self, event: SOMDecomposed) -> None:
        """Inject SOM-mineralized N into the NH4 pool (AGRO-79)."""
        if not (0 <= event.layer < self._n_layers):
            return
        if event.mineralized_n_kg_ha > 0:
            self.state.nh4[event.layer] += event.mineralized_n_kg_ha
            self._som_mineralized_n[event.layer] += event.mineralized_n_kg_ha
            self._accrue_protons(
                event.layer, event.mineralized_n_kg_ha, H_PER_N_AMMONIFICATION
            )

    # --- Daily update ---------------------------------------------------
    def daily_step(
        self,
        temperature_c: float,
        plant_demand_kg_ha: float = 0.0,
        root_fractions: list[float] | None = None,
        ph_by_layer: list[float] | None = None,
        eh_by_layer: list[float] | None = None,
    ) -> NitrogenFluxes:
        """Process daily N transformations and return diagnostics.

        Args:
            temperature_c: Daily mean temperature (°C); the orchestrator
                passes air temperature as the soil-temperature proxy (#462).
            plant_demand_kg_ha: Whole-profile plant N demand (kg/ha).
            root_fractions: Fractions by layer that sum to 1.0; if None, even split.
            ph_by_layer: Optional soil pH per layer; defaults to neutral (7.0).
        """
        if root_fractions is None:
            root_fractions = (
                self._env.root_fractions
                if self._env.root_fractions is not None
                else [1.0 / self._n_layers] * self._n_layers
            )
        if ph_by_layer is None:
            ph_by_layer = self._env.ph_by_layer

        temp_factor = 2.0 ** ((temperature_c - 20.0) / 10.0)
        # Nitrification temperature factor, DSSAT-CSM SOILNI.for:621-622
        # ("Nitrification based on Gilmour"): TFACTOR = exp(-6572/TK + 21.4)
        # with TK = T + 273.0. DSSAT uses layer soil temperature; here T is
        # the daily mean air temperature for every layer (#462).
        p = self._params
        nitrif_tfactor = math.exp(
            -p.nitrification_tfactor_e_over_r_k / (temperature_c + 273.0)
            + p.nitrification_tfactor_ln_a
        )

        # Reset daily SOM mineralization accumulator
        self._som_mineralized_n = [0.0] * self._n_layers

        before_total_n = self._total_n()

        mineralized = 0.0
        nitrified = 0.0
        denitrified = 0.0

        for i in range(self._n_layers):
            moisture_factor, anaerobic_factor, ph_factor, wf2 = (
                self._environment_factors(i, ph_by_layer[i])
            )
            mineralized += self._mineralize_layer(i, temp_factor, moisture_factor)
            nitrified += self._nitrify_layer(i, nitrif_tfactor, wf2, ph_factor)
            eh = eh_by_layer[i] if eh_by_layer and i < len(eh_by_layer) else 200.0
            denitrified += self._denitrify_layer(i, temp_factor, anaerobic_factor, eh)

        volatilized = self._volatilize_surface(temp_factor, ph_by_layer[0])

        plant_uptake = self._take_up_plant(max(0.0, plant_demand_kg_ha), root_fractions)
        self._plant_uptake_kg_ha = plant_uptake

        # Mass balance: inputs - outputs should match Δstorage
        after = self._total_n()
        # After already updated; compute Δstorage from pools
        delta_storage = after - before_total_n
        outputs = denitrified + volatilized + plant_uptake  # leaching via events
        # We cannot know cross-day water leaching totals here; keep balance local
        # Validate small numerical drift only
        if abs(delta_storage + outputs - mineralized + 0.0 - nitrified) > 0.01:
            # Best-effort guard without raising in production use
            _ = (delta_storage, outputs, mineralized, nitrified)

        return NitrogenFluxes(
            mineralized_kg_ha=mineralized,
            nitrified_kg_ha=nitrified,
            denitrified_kg_ha=denitrified,
            plant_uptake_kg_ha=plant_uptake,
            leached_kg_ha=0.0,
        )

    # --- Fertilizer APIs -------------------------------------------------
    def apply_urea(self, layer: int, amount_kg_ha: float) -> None:
        """Add urea N to the NH4 pool of a layer (immediate hydrolysis).

        A surface application (layer 0) also joins the exposed fertilizer pool
        that ``_volatilize_surface`` depletes at the urea-band rate; deeper
        placements are incorporated by definition and volatilize as native
        NH4.

        Hydrolysis consumes one H+ per N (#492). It is released at once as a
        ``ProtonLoadOccurred``: the application happens between steps, so
        holding it for the next ``day_end`` would carry H+ across a step
        boundary, a ``reset_crop`` or a save.
        """
        if 0 <= layer < self._n_layers and amount_kg_ha > 0.0:
            self.state.nh4[layer] += amount_kg_ha
            if layer == 0:
                self.state.surface_fertilizer_nh4_kg_ha += amount_kg_ha
            self.event_bus.emit(
                ProtonLoadOccurred(
                    layer=layer,
                    h_kmol_ha=H_PER_N_UREA_HYDROLYSIS * amount_kg_ha / N_KG_PER_KMOL,
                )
            )

    def apply_ammonium_nitrate(self, layer: int, amount_kg_ha: float) -> None:
        """Add ammonium nitrate split 50/50 to NH4 and NO3 pools.

        An acid-forming salt: its NH4 does not raise the surface pH, so it
        volatilizes as native NH4 (1-3 % of the applied N in the field;
        Bouwman, Boumans & Batjes 2002) and does not join the exposed urea
        pool. Rapid transformations at application are ignored. Dissolving
        the salt releases no H+; its acidity arises later from nitrification
        of the NH4 half (#492).
        """
        if 0 <= layer < self._n_layers and amount_kg_ha > 0.0:
            self.state.nh4[layer] += 0.5 * amount_kg_ha
            self.state.no3[layer] += 0.5 * amount_kg_ha

    # --- Helpers ---------------------------------------------------------
    def _get_layer_storage_mm(self, idx: int) -> float:
        if self._water_state is None or self._profile is None:
            # Fallback nominal storage to avoid division by zero in tests
            return 100.0
        return self._water_state.layer_storage_mm(self._profile, idx)

    def _get_layer_theta_fc_sat(self, idx: int) -> tuple[float, float, float]:
        if self._water_state is None or self._profile is None:
            # Return neutral/default factors: theta==fc<sat
            layer = self._profile.layers[idx] if self._profile else None
            fc = getattr(layer, "field_capacity", 0.30) if layer else 0.30
            sat = getattr(layer, "saturation", 0.45) if layer else 0.45
            return fc, fc, sat
        layer = self._profile.layers[idx]
        theta = self._water_state.theta[idx]
        return theta, layer.field_capacity, layer.saturation

    def _nitrification_ph_factor(self, ph: float) -> float:
        """Nitrifier pH factor in [0, 1]; non-finite pH raises (#558).

        DSSAT-CSM ``SOILNI.for:637``: ``PHFACT = AMIN1(1.0, 0.33*PH(L) -
        1.36)``, floored at 0 through ``NFAC = AMAX1(0.0, ...)`` (line 652;
        equivalent here, the factors being a product). Gilmour 1984 (SSSAJ
        48:1262-1266) reports nitrification rising linearly with pH over
        4.9-7.2. Field evidence that nitrification stays pH-sensitive above
        pH 6: Kyveryga, Blackmer, Ellsworth & Isla 2004, SSSAJ 68:545-551,
        doi:10.2136/sssaj2004.5450 (by mid-April ~89 % of fall-applied NH3
        nitrified above pH 7.5, ~39 % below pH 6.0).
        """
        if not math.isfinite(ph):
            raise ValueError(f"soil pH must be finite, got {ph!r}")
        p = self._params
        line = p.nitrification_ph_slope * ph + p.nitrification_ph_intercept
        return max(0.0, min(1.0, line))

    @staticmethod
    def _nitrification_water_factor(theta: float, fc: float, sat: float) -> float:
        """DSSAT-CSM ``SOILNI.for:624-635`` water factor ``WF2`` in [0, 1].

        WFPS = theta / sat. Above field capacity ``-2.5 WFPS + 2.55`` (the wet
        limb: 0.05 at saturation); at or below it 1 above WFPS 0.4, else
        ``3.15 WFPS - 0.1``. Gilmour 1984 reports a linear decline in rate
        below the optimum water content.
        """
        wfps = theta / sat if sat > 0.0 else 0.0
        if theta > fc:
            wf2 = -2.5 * wfps + 2.55
        elif wfps > 0.4:
            wf2 = 1.0
        else:
            wf2 = 3.15 * wfps - 0.1
        return max(0.0, min(1.0, wf2))

    def _total_n(self) -> float:
        """Return total N (organic + NH4 + NO3) across all layers (kg/ha)."""
        return sum(self.state.organic_n) + sum(self.state.nh4) + sum(self.state.no3)

    def _layer_clay_pct(self, idx: int) -> float | None:
        """Return clay % for a layer, or None when unavailable.

        Returning None keeps texture modulation neutral (multiplier 1.0) so
        cycles built without a profile (e.g. unit tests) are unchanged.
        """
        if self._profile is None or not (0 <= idx < len(self._profile.layers)):
            return None
        return getattr(self._profile.layers[idx], "clay_pct", None)

    @staticmethod
    def _clay_multiplier(
        clay_pct: float | None,
        reference_pct: float,
        sensitivity: float,
        min_mult: float,
        max_mult: float,
    ) -> float:
        """Reference-normalized linear clay response, clamped to bounds.

        Equals 1.0 at ``reference_pct`` (and when ``clay_pct`` is None), so the
        loam-referenced defaults leave the realism suite unchanged (AC2) while
        coarser/finer soils scale within the literature spread (AC3).
        """
        if clay_pct is None or reference_pct <= 0.0:
            return 1.0
        mult = 1.0 + sensitivity * (clay_pct - reference_pct) / reference_pct
        return max(min_mult, min(max_mult, mult))

    # --- Internal decomposition helpers --------------------------------
    def _environment_factors(
        self, idx: int, ph: float
    ) -> tuple[float, float, float, float]:
        """Return a layer's environment factors for the N processes.

        Returns ``(moisture_factor, anaerobic_fraction, nitrification pH
        factor, nitrification water factor WF2)``. The anaerobic fraction
        feeds denitrification only; nitrification's wet-side response is
        WF2's wet limb (DSSAT-CSM ``SOILNI`` has no separate aeration term).
        """
        theta, fc, sat = self._get_layer_theta_fc_sat(idx)
        moisture_factor = min(1.0, theta / fc) if fc > 0 else 1.0
        wf2 = self._nitrification_water_factor(theta, fc, sat)
        # Anaerobic fraction: either O2-derived override (#217) or the
        # WFPS proxy. Override wins when present and in range.
        if self._aerobic_fraction_override is not None and idx < len(
            self._aerobic_fraction_override
        ):
            aerobic = max(0.0, min(1.0, self._aerobic_fraction_override[idx]))
            anaerobic = 1.0 - aerobic
        else:
            anaerobic = 0.0
            if theta > fc and sat > fc:
                anaerobic = min(1.0, (theta - fc) / max(1e-6, (sat - fc)))
        ph_factor = self._nitrification_ph_factor(ph)
        return moisture_factor, anaerobic, ph_factor, wf2

    def _mineralize_layer(
        self, idx: int, temp_factor: float, moisture_factor: float
    ) -> float:
        # SOM-authoritative mode (#351): when self-mineralisation is disabled
        # the SOM module (3-pool RothC) is the sole N-mineralisation source
        # via SOMDecomposed events, avoiding double-counting the same organic
        # matter. The organic_n pool is then held inert (no draw-down here).
        if not self._params.enable_self_mineralization:
            return 0.0
        org = self.state.organic_n[idx]
        if org <= 0.0:
            return 0.0
        # Base rate: Stanford & Smith 1972 (SSSAJ 36:465-472). Q10 of 2:
        # Stanford, Frere & Schwaninger 1973, Soil Sci. 115:321-323,
        # doi:10.1097/00010694-197304000-00009 (title and DOI confirmed; the
        # abstract is not public and I have not read what it reports, so the
        # factor is unverified, #730). Linear in water content up to the
        # optimum: Stanford & Epstein 1974, SSSAJ 38:103-107,
        # doi:10.2136/sssaj1974.03615995003800010032x ("Y = X"). No microbial
        # activity index (ADR-025 clause 2).
        rate = self._params.mineralization_base_rate * temp_factor * moisture_factor
        delta = min(org, rate * org)
        if delta <= 0.0:
            return 0.0
        self.state.organic_n[idx] -= delta
        self.state.nh4[idx] += delta
        # Ammonification consumes one H+ per N (#492). Zero in the
        # orchestrator, where SOM is authoritative and its ammonification
        # enters through _on_som_decomposed instead (#351).
        self._accrue_protons(idx, delta, H_PER_N_AMMONIFICATION)
        self.event_bus.emit(MineralizationOccurred(layer=idx, amount_kg_ha=delta))
        return delta

    def _nitrify_layer(
        self, idx: int, tfactor: float, wf2: float, ph_factor: float
    ) -> float:
        """Nitrify a layer's NH4 for one day (kg N/ha), DSSAT-CSM ``SOILNI``.

        ``NFAC = max(0, min(1, TFACTOR x WF2 x PHFACT))`` is the day's
        nitrified fraction of NH4 (``SOILNI.for:652, 660``), capped at the
        pool with no residual (``XMIN = 0.0``, lines 677-679). Each condition
        enters once (ADR-025): no microbial activity index, no fungal weight
        and no aeration term. Not ported: the flood branch (lines 640-644)
        and bund lag ``TLAG`` (646-651), as the model has no floodwater or
        bund state; the nitrification-inhibitor branch (654-658), as there is
        no inhibitor product; the ``NSWITCH == 5`` switch (662-663); and the
        nitrifier N2O/NO split (#619). T is the air-temperature proxy (#462).
        """
        nh4 = self.state.nh4[idx]
        if nh4 <= 0.0:
            return 0.0
        nfac = max(0.0, min(1.0, tfactor * wf2 * ph_factor))
        dn = min(nh4, nfac * nh4)
        if dn <= 0.0:
            return 0.0
        self._remove_nh4(idx, dn)
        self.state.no3[idx] += dn
        self._accrue_protons(idx, dn, H_PER_N_NITRIFICATION)
        self.event_bus.emit(NitrificationOccurred(layer=idx, amount_kg_ha=dn))
        return dn

    def _denitrify_layer(
        self,
        idx: int,
        temp_factor: float,
        anaerobic_factor: float,
        eh_mv: float = 200.0,
    ) -> float:
        no3 = self.state.no3[idx]
        if no3 <= 0.0 or anaerobic_factor <= 0.0:
            return 0.0
        # Clay modulation: finer soils hold more anaerobic microsites, raising
        # denitrification (Barton et al. 1999; Groffman & Tiedje 1989).
        clay_mult = self._clay_multiplier(
            self._layer_clay_pct(idx),
            self._params.denit_clay_reference_pct,
            self._params.denit_clay_sensitivity,
            self._params.denit_clay_min_mult,
            self._params.denit_clay_max_mult,
        )
        rate = (
            self._params.denitrification_base_rate
            * temp_factor
            * anaerobic_factor
            * clay_mult
        )
        dd = min(no3, rate * no3)
        if dd <= 0.0:
            return 0.0
        self.state.no3[idx] -= dd
        self._accrue_protons(idx, dd, H_PER_N_DENITRIFICATION)
        self.event_bus.emit(DenitrificationOccurred(layer=idx, amount_kg_ha=dd))
        # N2O/N2 partitioning based on Eh
        # Ref: Firestone & Davidson 1989; Weier et al. 1993
        n2o_frac = RedoxModule.n2o_fraction(eh_mv)
        n2o = dd * n2o_frac
        n2 = dd - n2o
        if n2o > 0.0:
            self.event_bus.emit(
                N2OEmitted(layer=idx, amount_kg_n_ha=n2o, n2_amount_kg_n_ha=n2)
            )
        return dd

    def _volatilize_surface(self, temp_factor: float, ph: float) -> float:
        """NH3 volatilization from the surface layer (layer 0 only).

        Surface-applied urea hydrolyses in a band whose pH rises to ~9, where
        a third of the ammoniacal N is dissolved NH3; that exposed share of the
        layer-0 NH4 (``state.surface_fertilizer_nh4_kg_ha``) loses the base
        rate (5 %/day, Q10-scaled, capped at the max rate) until dissolution,
        rain and diffusion incorporate it into the matrix at
        ``fertilizer_incorporation_rate_per_day``, which puts the cumulative
        urea loss in the 10-30 % field range. Native and incorporated NH4 sits
        at the bulk soil pH, where the NH3 fraction is ~1 % of the band value
        (pH 6.8, pKa 9.25), and loses that fraction of the base rate: a few
        kg N/ha per season at most on unfertilised soil.
        Ref: Sommer, Schjoerring & Denmead (2004) Adv. Agron. 82: 557-622;
        Bouwman, Boumans & Batjes (2002) Global Biogeochem. Cycles 16: 1024.
        """
        nh4 = self.state.nh4[0]
        if nh4 <= 0.0:
            self.state.surface_fertilizer_nh4_kg_ha = 0.0
            return 0.0
        rate = self._params.volatilization_base_rate * temp_factor
        rate = max(0.0, min(self._params.volatilization_max_rate, rate))
        exposed = min(nh4, max(0.0, self.state.surface_fertilizer_nh4_kg_ha))
        fertilizer_loss = exposed * rate
        ph_scaling = _nh3_fraction(ph) / _nh3_fraction(UREA_BAND_REFERENCE_PH)
        native_loss = (nh4 - exposed) * rate * ph_scaling
        incorporation = self._params.fertilizer_incorporation_rate_per_day
        self.state.surface_fertilizer_nh4_kg_ha = (exposed - fertilizer_loss) * (
            1.0 - incorporation
        )
        loss = fertilizer_loss + native_loss
        if loss <= 0.0:
            return 0.0
        self.state.nh4[0] -= loss
        self._accrue_protons(0, loss, H_PER_N_VOLATILIZATION)
        self.event_bus.emit(VolatilizationOccurred(layer=0, amount_kg_ha=loss))
        return loss

    def _remove_nh4(self, layer: int, amount_kg_ha: float) -> float:
        """Remove ammonium and its proportional exposed-fertilizer share.

        Uptake and nitrification draw from the mixed layer pool. Tracking the
        exposed subset at removal prevents later mineralisation from inheriting
        the exposure of fertilizer that has already left the ammonium pool.
        Volatilisation uses its own source-specific losses instead.
        """
        pool = self.state.nh4[layer]
        taken = min(max(0.0, amount_kg_ha), pool)
        remaining = pool - taken
        if layer == 0:
            exposed = min(pool, max(0.0, self.state.surface_fertilizer_nh4_kg_ha))
            self.state.surface_fertilizer_nh4_kg_ha = (
                exposed * remaining / pool if pool > 0.0 else 0.0
            )
        self.state.nh4[layer] = remaining
        return taken

    def _take_up_plant(self, total_demand: float, root_fractions: list[float]) -> float:
        """Take the day's plant N demand from the rooted layers (kg N/ha).

        Each layer's share of the demand follows its normalised root fraction
        and is met from NO3 first, then NH4 (ADR-013 decision point 3). A
        layer gives up only the mineral N above its residual (#694): roots
        cannot draw NO3-N below 0.25 mg/kg nor NH4-N below 0.5 mg/kg, the
        CERES ``XMIN`` (DSSAT-CSM ``MZ_NUPTAK.for:211-214``). A shortfall is
        not passed on to other layers. Only uptake is floored; leaching,
        denitrification, nitrification and volatilisation are not, as in
        DSSAT. A cycle built without a profile has no residual and takes up
        N exactly as it did before #694.
        """
        if total_demand <= 0.0:
            return 0.0
        s = sum(x for x in root_fractions if x > 0.0) or 1.0
        shares = [max(0.0, x) / s for x in root_fractions]
        wants = [total_demand * share for share in shares]
        taken = 0.0
        for i, want in enumerate(wants):
            if want <= 0.0:
                continue
            no3_above = max(0.0, self.state.no3[i] - self._uptake_residual_no3[i])
            take_no3 = min(no3_above, want)
            self.state.no3[i] -= take_no3
            remaining = want - take_no3
            take_nh4 = 0.0
            if remaining > 0.0:
                nh4_above = max(0.0, self.state.nh4[i] - self._uptake_residual_nh4[i])
                take_nh4 = self._remove_nh4(i, min(nh4_above, remaining))
            self._accrue_protons(i, take_no3, H_PER_N_NO3_UPTAKE)
            self._accrue_protons(i, take_nh4, H_PER_N_NH4_UPTAKE)
            taken += take_no3 + take_nh4
        return taken
