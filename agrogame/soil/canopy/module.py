from __future__ import annotations

import math

from agrogame.events import EventBus
from agrogame.soil.phenology import StageChanged, PhenologyStage
from agrogame.soil.phenology.events import GddAccumulated
from agrogame.plant.stress import compute_water_stress
from agrogame.weather.constants import PAR_FRACTION

from .params import CanopyParams
from .types import CanopyState, CanopyFluxes
from .events import (
    LightIntercepted,
    BiomassAccumulated,
    LAIUpdated,
    Harvested,
    GrainNumberSet,
)


class CanopyModule:
    """Canopy growth and light interception.

    Responsibilities:
    - Compute intercepted PAR via Beer-Lambert law (k, LAI)
    - Convert intercepted PAR to the day's total assimilate pool using RUE and
      stress/temperature factors
    - Partition that single finite pool competitively between root and shoot
      (Σ fractions = 1) so assimilate sent below ground is unavailable to
      shoot/grain — a true source–sink tradeoff, not an additive bolt-on
      (#337; DSSAT CERES root:shoot; WOFOST FR fraction-to-roots; APSIM
      stage-dependent partitioning)
    - Partition the shoot share into leaf and stem fractions by growth stage
    - Update LAI from leaf biomass only, with SLA and senescence
    - Smooth senescence ramp during grain fill (not a step function)

    Units:
    - PAR: MJ m^-2 day^-1
    - Biomass: g m^-2
    - LAI: m^2 leaf per m^2 ground
    """

    def __init__(self, params: CanopyParams, event_bus: EventBus | None = None):
        self.params = params
        self.state = CanopyState(lai=0.0, biomass_g_m2=0.0)
        self.event_bus = event_bus

        if self.event_bus is not None:
            self.event_bus.subscribe(StageChanged, self._on_stage_changed)
            self.event_bus.subscribe(Harvested, self._on_harvest)
            self.event_bus.subscribe(GddAccumulated, self._on_gdd_accumulated)

        self._current_stage: PhenologyStage = PhenologyStage.PLANTED
        self._current_gdd: float = 0.0
        # Grain-fill progress (grain-fill start GDD, the #321 lag-phase
        # biomass anchor and the grain-number freeze flag) lives on
        # CanopyState so it is saved with the canopy (#515).

    @property
    def _grain_fill_start_gdd(self) -> float:
        """Read-only alias of ``state.grain_fill_start_gdd`` (#515).

        Kept because ``tests/integration/test_realism.py`` reads it.
        """
        return self.state.grain_fill_start_gdd

    def _on_gdd_accumulated(self, event: GddAccumulated) -> None:
        self._current_gdd = event.total_gdd

    def _on_stage_changed(self, event: StageChanged) -> None:
        self._current_stage = event.to_stage
        # Bootstrap canopy at emergence
        if event.to_stage == PhenologyStage.EMERGED and self.state.lai <= 0.0:
            self.state.lai = max(self.state.lai, self.params.initial_lai_at_emergence)
        if event.to_stage == PhenologyStage.GRAIN_FILL:
            self.state.grain_fill_start_gdd = event.at_gdd
            # Anchor the peri-anthesis grain-number window (#321): grain
            # number will be set from biomass accrued past this point.
            self.state.lag_start_biomass_g_m2 = self.state.biomass_g_m2
            self.state.grain_number_frozen = False
            self.state.grain_number = 0.0

    @property
    def _senescence_multiplier(self) -> float:
        """Compute senescence multiplier based on current phenological stage.

        Vegetative/emerged: reduced fraction (slow leaf turnover).
        Flowering: moderate (lower canopy leaves begin dying).
        Grain fill: smooth linear ramp from flowering level to
        senescence_grain_fill_max over the grain fill GDD duration.
        Maturity: peak senescence. Only a crop whose green leaf outlives
        maturity (``green_leaf_dies_at_maturity`` false, grape) keeps decaying
        at this rate; a determinate crop loses all green leaf at its first
        MATURITY step in ``update_lai`` (#623).
        """
        stage = self._current_stage
        if stage in (PhenologyStage.EMERGED, PhenologyStage.VEGETATIVE):
            return self.params.senescence_vegetative_fraction
        if stage == PhenologyStage.FLOWERING:
            return self.params.senescence_flowering_fraction
        if stage == PhenologyStage.GRAIN_FILL:
            duration = self.params.grain_fill_duration_gdd
            if duration <= 0.0:
                return self.params.senescence_grain_fill_max
            progress = (self._current_gdd - self.state.grain_fill_start_gdd) / duration
            progress = max(0.0, min(1.0, progress))
            start = self.params.senescence_flowering_fraction
            return start + progress * (self.params.senescence_grain_fill_max - start)
        if stage == PhenologyStage.MATURITY:
            return self.params.senescence_grain_fill_max
        return 1.0

    @property
    def _growth_multiplier(self) -> float:
        """Phenological gate on *net* canopy assimilation (0..1).

        Physiological maturity is a hard growth stop: once the crop enters
        MATURITY the canopy fixes no further net carbon, matching the DSSAT
        and APSIM physiological-maturity convention (Jones et al. 2003, DSSAT
        CERES; Holzworth et al. 2014, APSIM). Before maturity the RUE pool is
        passed through unattenuated (the day's water/N/temperature factors in
        ``calculate_biomass_growth`` already scale it). The canopy still
        intercepts PAR on the first MATURITY day, before ``update_lai`` drops a
        determinate crop's green leaf (#623), and every day after for a crop
        that keeps its leaves (grape), so without this gate it would keep
        accreting biomass through maturity (#433).
        """
        if self._current_stage == PhenologyStage.MATURITY:
            return 0.0
        return 1.0

    @property
    def _leaf_fraction(self) -> float:
        """Fraction of daily biomass allocated to leaves, by growth stage."""
        stage = self._current_stage
        if stage in (
            PhenologyStage.PLANTED,
            PhenologyStage.EMERGED,
            PhenologyStage.VEGETATIVE,
        ):
            return self.params.leaf_fraction_vegetative
        if stage == PhenologyStage.FLOWERING:
            return self.params.leaf_fraction_flowering
        if stage in (PhenologyStage.GRAIN_FILL, PhenologyStage.MATURITY):
            return self.params.leaf_fraction_grain_fill
        return self.params.leaf_fraction_vegetative

    def calculate_light_interception(
        self, incident_shortwave_mj_m2: float
    ) -> CanopyFluxes:
        """Compute intercepted PAR and emit a LightIntercepted event.

        The argument carries the day-tick radiation field, which is raw incoming
        shortwave Rs (ADR-014 boundary invariant). Incident PAR is derived here,
        inside the biomass consumer, as ``PAR_FRACTION · Rs`` (≈0.48·Rs; Monteith
        1977, FAO-56) before Beer-Lambert interception, so RUE downstream
        multiplies intercepted *PAR* — never shortwave.

        Args:
            incident_shortwave_mj_m2: Daily incident shortwave Rs (MJ m^-2), the
                ADR-014 day-tick boundary field (#436 rename of ``par_mj_m2``).

        Returns:
            CanopyFluxes: Intercepted PAR and a zero biomass increment placeholder.
        """
        incident_par = PAR_FRACTION * incident_shortwave_mj_m2
        if self.state.lai <= 0.0 or incident_par <= 0.0:
            if self.event_bus is not None:
                self.event_bus.emit(
                    LightIntercepted(
                        fraction=0.0,
                        incident_par_mj_m2=incident_par,
                        intercepted_par_mj_m2=0.0,
                    )
                )
            return CanopyFluxes(intercepted_par_mj_m2=0.0, biomass_increment_g_m2=0.0)

        k = self.params.extinction_coefficient_k
        fraction = 1.0 - math.exp(-k * self.state.lai)
        intercepted = incident_par * fraction
        if self.event_bus is not None:
            self.event_bus.emit(
                LightIntercepted(
                    fraction=fraction,
                    incident_par_mj_m2=incident_par,
                    intercepted_par_mj_m2=intercepted,
                )
            )
        return CanopyFluxes(
            intercepted_par_mj_m2=intercepted, biomass_increment_g_m2=0.0
        )

    def _on_harvest(self, ev: Harvested) -> None:
        frac = max(0.0, min(1.0, float(ev.fraction_remaining)))
        prev_lai = self.state.lai
        self.state.lai *= frac
        self.state.biomass_g_m2 *= frac
        self.state.stem_biomass_g_m2 *= frac
        self.state.grain_biomass_g_m2 *= frac
        self.state.grain_number *= frac  # reset grain number for next cycle (#321)
        self.state.lag_start_biomass_g_m2 *= frac
        self.state.grain_number_frozen = False
        # Chilling sterility belongs to the cycle just harvested (#495).
        self.state.cold_tt_c_days = 0.0
        self.state.spikelet_fertility = 1.0
        self.state.cold_sterility_closed = False
        self.state.last_water_stress = 1.0  # Reset to no-stress after harvest
        if self.event_bus is not None and abs(self.state.lai - prev_lai) > 1e-9:
            self.event_bus.emit(
                LAIUpdated(previous_lai=prev_lai, new_lai=self.state.lai)
            )

    def calculate_biomass_growth(
        self,
        intercepted_par_mj_m2: float,
        temp_factor: float,
        water_stress: float,
        n_stress: float,
    ) -> float:
        """Compute biomass increment from intercepted PAR.

        biomass = PAR_intercepted * RUE * temp_factor * min(water_stress, n_stress)
        """
        stress = min(max(water_stress, 0.0), 1.0)
        stress = min(stress, max(min(n_stress, 1.0), 0.0))
        rue = self.params.radiation_use_efficiency_g_per_mj
        return intercepted_par_mj_m2 * max(0.0, temp_factor) * rue * stress

    def update_lai(self, new_leaf_biomass_g_m2: float) -> float:
        """Update LAI from new leaf biomass and senescence with logistic taper.

        In MATURITY a determinate crop senesces all green leaf (#623).
        """
        prev = self.state.lai
        growth = (
            max(0.0, new_leaf_biomass_g_m2) * self.params.specific_leaf_area_m2_per_g
        )
        # Logistic-like deceleration as LAI approaches lai_max to shape S-curve
        if self.params.lai_max > 0.0:
            growth *= max(0.0, 1.0 - (self.state.lai / self.params.lai_max))
        sen = (
            self.state.lai
            * self.params.senescence_rate_per_day
            * self._senescence_multiplier
        )
        # #623: a determinate crop carries no green leaf from its first MATURITY
        # step (citations on ``CanopyParams.green_leaf_dies_at_maturity``). The
        # gate reads the stage, which a loaded save restores, so a pre-#623 save
        # with a green mature canopy is zeroed too, with no runtime memory
        # (#585). ET, rain interception and the client follow LAI.
        if (
            self.params.green_leaf_dies_at_maturity
            and self._current_stage == PhenologyStage.MATURITY
        ):
            sen = self.state.lai
        self.state.lai = min(
            self.params.lai_max, max(0.0, self.state.lai + growth - sen)
        )
        if self.event_bus is not None and abs(self.state.lai - prev) > 1e-9:
            self.event_bus.emit(LAIUpdated(previous_lai=prev, new_lai=self.state.lai))
        return self.state.lai

    def _update_grain_number(self) -> None:
        """Set (then freeze) potential grain number over the critical window.

        Grain number is proportional to assimilate accrued during the
        post-anthesis lag/critical window (Andrade et al. 1999 for maize;
        Fischer 1985 for wheat; DSSAT CERES G1 coefficient analogue). Cold,
        water and N stress all lower it via the reduced source growth. A floor
        proportional to the biomass present when the window opens
        (``grain_set_floor_frac``) stands for grains initiated on pre-anthesis
        spike/ear structures, so a fully stressed window still sets a small
        population (Ritchie & Otter 1985). Once the window
        (``grain_set_window_gdd``) closes the number is frozen, so later
        filling changes kernel weight, never grain number.
        """
        p = self.params
        window_end = self.state.grain_fill_start_gdd + p.grain_set_window_gdd
        if self._current_gdd <= window_end:
            lag_start = self.state.lag_start_biomass_g_m2
            lag_growth = self.state.biomass_g_m2 - lag_start
            floor = p.grains_per_g_source * p.grain_set_floor_frac * lag_start
            # Cold sterility (#495) multiplies the whole expression; 1.0 for
            # a crop without a chilling response.
            self.state.grain_number = self.state.spikelet_fertility * max(
                floor, p.grains_per_g_source * max(0.0, lag_growth)
            )
        elif not self.state.grain_number_frozen:
            self.state.grain_number_frozen = True
            if self.event_bus is not None:
                self.event_bus.emit(
                    GrainNumberSet(
                        grain_number=self.state.grain_number,
                        window_source_g_m2=self.state.grain_number
                        / p.grains_per_g_source,
                        at_gdd=self._current_gdd,
                    )
                )

    def _partition_grain(self, biomass_inc: float, leaf_fraction: float) -> None:
        """Partition the day's non-leaf increment (and reserves) into grain/stem.

        Sink-source model (``grains_per_g_source > 0``): a daily genotypic fill
        *potential* (single-kernel rate x grain number, bounded by the
        remaining total sink = number x potential kernel weight) is met from
        current assimilate first, then topped up from remobilised reserves.
        Stress lowers grain via a shorter fill window and depleted reserves
        (CERES-style; Andrade et al. 1999; Fischer 1985). Grain number sets
        total yield and the fill rate governs kernel weight. There is no heat
        term here: a per-day cap on the current-assimilate share was refilled
        from reserves (#434; Blum 1998) and was retired in #664.
        Falls back to the legacy fixed-HI split for non-grain /
        un-migrated presets. Mutates grain and stem in place.
        """
        p = self.params
        nonleaf = biomass_inc * (1.0 - leaf_fraction)
        in_grain_fill = self._current_stage == PhenologyStage.GRAIN_FILL
        if p.grains_per_g_source <= 0.0:
            self._partition_grain_legacy(biomass_inc, nonleaf)
            return
        if not in_grain_fill:
            self.state.stem_biomass_g_m2 += nonleaf
            return
        self._update_grain_number()
        total_sink = self.state.grain_number * p.potential_kernel_weight_mg * 1e-3
        remaining_total = max(0.0, total_sink - self.state.grain_biomass_g_m2)
        # Genotypic potential fill today = single-kernel rate x number (CERES
        # G2), never beyond the remaining sink.
        potential_demand = min(
            self.state.grain_number * p.kernel_fill_rate_mg_per_grain_day * 1e-3,
            remaining_total,
        )
        # Current assimilate meets the potential first; remobilised reserves
        # top grain up toward the full potential rate (Blum 1998; Yang & Zhang
        # 2006; Gebbing & Schnyder 1999).
        from_source = min(nonleaf, potential_demand)
        self.state.stem_biomass_g_m2 += nonleaf - from_source
        deficit = potential_demand - from_source
        remob = self._draw_reserves(deficit) if deficit > 0.0 else 0.0
        self.state.grain_biomass_g_m2 += from_source + remob

    def _partition_grain_legacy(self, biomass_inc: float, nonleaf: float) -> None:
        """Legacy fixed harvest-index allocation (grains_per_g_source == 0).

        A fixed share of the daily increment goes to grain during grain fill,
        followed by the daily stem remobilisation. Non-grain presets (grape,
        HI 0) use this path; the ``hi_max`` cap applied after partitioning
        bounds the compounding remobilisation for any preset that keeps it.
        """
        p = self.params
        in_grain_fill = self._current_stage == PhenologyStage.GRAIN_FILL
        grain_inc = biomass_inc * p.harvest_index if in_grain_fill else 0.0
        stem = nonleaf - grain_inc
        if stem < 0.0:  # keep stem >= 0 when HI > (1 - leaf_fraction)
            grain_inc += stem
            stem = 0.0
        self.state.grain_biomass_g_m2 += grain_inc
        self.state.stem_biomass_g_m2 += stem
        if (
            in_grain_fill
            and p.remobilization_fraction > 0.0
            and self.state.stem_biomass_g_m2 > 0.0
        ):
            remob = self.state.stem_biomass_g_m2 * p.remobilization_fraction
            self.state.stem_biomass_g_m2 -= remob
            self.state.grain_biomass_g_m2 += remob

    def _draw_reserves(self, deficit: float) -> float:
        """Remobilise stem then senescing-leaf reserves to meet grain demand.

        Gebbing & Schnyder 1999: 30-50% of grain carbon comes from
        pre-anthesis reserves (stem) plus remobilised flag-leaf/canopy protein
        as leaves senesce. Internal transfer (total biomass unchanged); drawn
        only up to the day's unmet demand. Returns the mass moved to grain.
        """
        p = self.params
        drawn = 0.0
        if p.remobilization_fraction > 0.0 and self.state.stem_biomass_g_m2 > 0.0:
            take = min(
                self.state.stem_biomass_g_m2 * p.remobilization_fraction, deficit
            )
            if take > 0.0:
                self.state.stem_biomass_g_m2 -= take
                drawn += take
        if p.leaf_remob_fraction > 0.0 and drawn < deficit:
            # Implied leaf pool = total - stem - grain; moving it to grain
            # reduces the implied leaf automatically (mass conserved).
            leaf = (
                self.state.biomass_g_m2
                - self.state.stem_biomass_g_m2
                - self.state.grain_biomass_g_m2
            )
            if leaf > 0.0:
                take = min(leaf * p.leaf_remob_fraction, deficit - drawn)
                if take > 0.0:
                    drawn += take
        return drawn

    def _apply_harvest_index_cap(self) -> None:
        """Bound cumulative grain to ``hi_max`` x total biomass.

        Ceiling on the emergent harvest index for both grain paths: the
        sink-source model under low-stress / high-N conditions, and the legacy
        fixed-``harvest_index`` path, whose daily stem remobilisation would
        otherwise compound past the crop's physiological maximum. The surplus
        is returned to stem so total biomass is conserved. A non-positive
        ``hi_max`` disables the cap (non-grain presets keep HI 0 regardless).
        """
        p = self.params
        if p.hi_max <= 0.0:
            return
        max_grain = p.hi_max * self.state.biomass_g_m2
        excess = self.state.grain_biomass_g_m2 - max_grain
        if excess > 0.0:
            self.state.grain_biomass_g_m2 = max_grain
            self.state.stem_biomass_g_m2 += excess

    def daily_step(
        self,
        incident_shortwave_mj_m2: float,
        temp_factor: float,
        water_stress: float,
        n_stress: float,
        root_allocation_fraction: float = 0.0,
    ) -> CanopyFluxes:
        """Grow the canopy for one day from a single finite assimilate pool.

        The RUE step yields the day's *total* assimilate (``gross_inc``). It is
        partitioned competitively into a below-ground share
        (``root_allocation_fraction × gross``) and a shoot share (the
        remainder); the two sum to the pool, so allocating more to roots
        directly reduces the shoot/grain increment (a true source–sink
        tradeoff) and roots never inflate total NPP (#337). Only the shoot
        share drives leaf/stem/grain partitioning and LAI. The below-ground
        share is returned on ``CanopyFluxes.root_increment_g_m2`` for the
        caller to route to the root module. ``root_allocation_fraction``
        defaults to 0.0, which reproduces the pre-#337 shoot-only behaviour.

        Refs: DSSAT CERES root:shoot; WOFOST FR fraction-to-roots (Boogaard
        et al. 2014); APSIM stage-dependent biomass partitioning.
        """
        self.state.last_water_stress = water_stress
        fx = self.calculate_light_interception(incident_shortwave_mj_m2)
        gross_inc = self.calculate_biomass_growth(
            fx.intercepted_par_mj_m2, temp_factor, water_stress, n_stress
        )
        # Gate net assimilation at physiological maturity (#433). The RUE
        # formula stays pure (it is exercised directly in the unit tests); the
        # phenological stop is applied here so a senescing, still-PAR-
        # intercepting canopy fixes no further net carbon in MATURITY. The LAI
        # step below ends a determinate crop's green leaf at maturity (#623).
        gross_inc *= self._growth_multiplier
        # Split the single finite pool root vs shoot before any shoot
        # partitioning, so the root share is genuinely withheld from shoot/grain.
        root_frac = min(max(root_allocation_fraction, 0.0), 1.0)
        root_inc = root_frac * gross_inc
        biomass_inc = gross_inc - root_inc  # shoot share = (1 - root_frac) × gross
        self.state.biomass_g_m2 += biomass_inc
        # Partition the shoot share into leaf, stem, and grain so sub-pools sum
        # to the shoot total. Grain only accumulates during GRAIN_FILL; net
        # assimilation into all sub-pools is already zero in MATURITY via the
        # growth gate above (DSSAT/APSIM physiological-maturity convention).
        leaf_fraction = self._leaf_fraction
        leaf_biomass = biomass_inc * leaf_fraction
        self._partition_grain(biomass_inc, leaf_fraction)
        self._apply_harvest_index_cap()
        self.update_lai(new_leaf_biomass_g_m2=leaf_biomass)
        if self.event_bus is not None and gross_inc > 0.0:
            self.event_bus.emit(
                BiomassAccumulated(
                    increment_g_m2=biomass_inc,
                    total_g_m2=self.state.biomass_g_m2,
                    root_increment_g_m2=root_inc,
                )
            )
        return CanopyFluxes(
            intercepted_par_mj_m2=fx.intercepted_par_mj_m2,
            biomass_increment_g_m2=biomass_inc,
            root_increment_g_m2=root_inc,
        )

    def daily_step_with_transpiration(
        self,
        incident_shortwave_mj_m2: float,
        temp_factor: float,
        actual_transpiration_mm: float,
        potential_transpiration_mm: float,
        n_stress: float,
        root_allocation_fraction: float = 0.0,
    ) -> CanopyFluxes:
        """Variant that derives water stress from ET supply/demand.

        Computes water stress via compute_water_stress(actual, demand) and
        delegates to daily_step (forwarding the root partition fraction, #337).
        """
        ws = compute_water_stress(actual_transpiration_mm, potential_transpiration_mm)
        return self.daily_step(
            incident_shortwave_mj_m2=incident_shortwave_mj_m2,
            temp_factor=temp_factor,
            water_stress=ws,
            n_stress=n_stress,
            root_allocation_fraction=root_allocation_fraction,
        )
