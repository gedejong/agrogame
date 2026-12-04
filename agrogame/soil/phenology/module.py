from __future__ import annotations

from agrogame.events import EventBus
from .params import CropPhenologyParams
from .types import PhenologyStage, PhenologyState
from .events import GddAccumulated, StageChanged


_VERNALIZING_STAGES = (PhenologyStage.EMERGED, PhenologyStage.VEGETATIVE)


def vernalization_rate(
    tmin_c: float,
    tmax_c: float,
    rate_table_c: tuple[float, float, float, float] = (-4.0, 3.0, 10.0, 17.0),
) -> float:
    """Daily vernalization rate VERNR (vernalization days per day).

    WOFOST ``VERNRTB`` of the daily mean temperature T = (tmin + tmax) / 2:
    0 at or below the first break point, linear to 1 at the second, 1 to the
    third, linear to 0 at the fourth, 0 above. PCSE ``pcse/crop/phenology.py``
    @3b8dee7, ``Vernalisation.calc_rates`` (``VERNR = VERNRTB(TEMP)``), whose
    docstring credits Van Bussel (2011, Wageningen PhD thesis,
    edepot.wur.nl/180295) and Wang & Engel (1998, Agric. Syst. 58:1-24).
    Break points -4/3/10/17 degC: ``wheat.yaml`` @31b217f, ecotype
    ``winterwheat`` (github.com/ajwdewit/WOFOST_crop_parameters).
    """
    t0, t1, t2, t3 = rate_table_c
    temp = (tmin_c + tmax_c) / 2.0
    if temp <= t0 or temp >= t3:
        return 0.0
    if temp < t1:
        return (temp - t0) / (t1 - t0)
    if temp <= t2:
        return 1.0
    return (t3 - temp) / (t3 - t2)


class PhenologyModule:
    """Thermal-time phenology with optional photoperiod and vernalization.

    - Accumulates GDD using base and max temperature caps
    - Optional photoperiod sensitivity (linear around 12h)
    - Optional WOFOST vernalization: from emergence to anthesis the daily GDD
      is multiplied by VERNFAC, so ``accumulated_gdd`` is development thermal
      time there; nothing gates a stage, so nothing is banked (#576)
    - Emits GddAccumulated and StageChanged events via EventBus
    """

    def __init__(self, params: CropPhenologyParams, event_bus: EventBus | None = None):
        self.params = params
        self.state: PhenologyState = PhenologyState(
            accumulated_gdd=0.0, stage=PhenologyStage.PLANTED, vernalization_units=0.0
        )
        self.event_bus = event_bus

    def _daily_gdd(
        self, tmin_c: float, tmax_c: float, photoperiod_h: float | None
    ) -> float:
        tmin = max(tmin_c, self.params.base_temperature_c)
        tmax = min(tmax_c, self.params.max_temperature_c)
        tmean = (tmin + tmax) / 2.0
        gdd = max(0.0, tmean - self.params.base_temperature_c)
        if (
            photoperiod_h is not None
            and self.params.photoperiod_sensitivity is not None
        ):
            # Simple linear adjustment around 12h daylength
            adj = 1.0 + self.params.photoperiod_sensitivity * (
                (photoperiod_h - 12.0) / 12.0
            )
            gdd *= max(0.0, adj)
        return gdd

    def _vernalized(self) -> bool:
        """WOFOST ISVERNALISED, derived from start-of-day state (#576).

        True without a requirement, once VERN >= VERNSAT, or once the
        emergence-to-anthesis stage DVS_v reaches VERNDVS (forced; PCSE
        ``Vernalisation.calc_rates``/``integrate`` @3b8dee7). Both inputs are
        monotone, so no flag is stored.
        """
        p = self.params
        if p.vernalization_required_units is None:
            return True
        if self.state.vernalization_units >= p.vernalization_required_units:
            return True
        thr = p.thresholds
        span = thr.flowering_gdd - thr.emergence_gdd
        if span <= 0.0:
            return True
        dvs_v = (self.state.accumulated_gdd - thr.emergence_gdd) / span
        return dvs_v >= p.vernalization_critical_dvs

    def _vernalization_factor(self) -> float:
        """VERNFAC = limit(0, 1, (VERN - VERNBASE) / (VERNSAT - VERNBASE)).

        From yesterday's VERN, as PCSE ``Vernalisation.calc_rates`` @3b8dee7.
        Only called while not vernalized, so a requirement is set.
        """
        p = self.params
        required = p.vernalization_required_units
        if required is None:
            return 1.0
        base = p.vernalization_base_units
        frac = (self.state.vernalization_units - base) / (required - base)
        return min(1.0, max(0.0, frac))

    def development_stage(self) -> float:
        """Continuous development stage (DVS) on the WOFOST scale.

        0.0 at sowing, 1.0 at anthesis, 2.0 at physiological maturity,
        piecewise-linear in accumulated GDD between the stage thresholds
        (Van Diepen et al. 1989; Supit et al. 1994). The pre-flowering
        branch is capped just below 1.0 so a pre-anthesis stage never reports
        anthesis; the reproductive branch then runs from the flowering to the
        maturity threshold. For a crop with a vernalization requirement the
        pre-anthesis GDD is already VERNFAC-weighted (#576).
        """
        thr = self.params.thresholds
        gdd = max(self.state.accumulated_gdd, 0.0)
        pre_flowering = (
            PhenologyStage.PLANTED,
            PhenologyStage.EMERGED,
            PhenologyStage.VEGETATIVE,
        )
        if self.state.stage in pre_flowering:
            if thr.flowering_gdd <= 0.0:
                return 0.99
            return min(gdd / thr.flowering_gdd, 0.99)
        if self.state.stage == PhenologyStage.MATURITY:
            return 2.0
        span = thr.maturity_gdd - thr.flowering_gdd
        if span <= 0.0:
            return 2.0
        frac = (gdd - thr.flowering_gdd) / span
        return 1.0 + min(max(frac, 0.0), 1.0)

    def _resolve_next_stage(self) -> PhenologyStage | None:
        thr = self.params.thresholds
        gdd = self.state.accumulated_gdd
        transitions: list[tuple[PhenologyStage, float, PhenologyStage]] = [
            (PhenologyStage.PLANTED, thr.emergence_gdd, PhenologyStage.EMERGED),
            (PhenologyStage.EMERGED, thr.emergence_gdd, PhenologyStage.VEGETATIVE),
            (PhenologyStage.VEGETATIVE, thr.flowering_gdd, PhenologyStage.FLOWERING),
            (PhenologyStage.FLOWERING, thr.flowering_gdd, PhenologyStage.GRAIN_FILL),
            (PhenologyStage.GRAIN_FILL, thr.maturity_gdd, PhenologyStage.MATURITY),
        ]
        for from_stage, threshold, to_stage in transitions:
            if self.state.stage == from_stage and gdd >= threshold:
                return to_stage
        return None

    def daily_step(
        self,
        tmin_c: float,
        tmax_c: float,
        photoperiod_h: float | None = None,
    ) -> PhenologyState:
        gdd = self._daily_gdd(tmin_c, tmax_c, photoperiod_h)
        vern = self.state.vernalization_units
        # WOFOST vegetative phase (emergence to anthesis): DTSUM = DTSMTB(T) x
        # VERNFAC, and VERN += VERNR until vernalized (PCSE
        # DVS_Phenology.calc_rates and Vernalisation @3b8dee7) (#576).
        if self.state.stage in _VERNALIZING_STAGES and not self._vernalized():
            gdd *= self._vernalization_factor()
            vern += vernalization_rate(
                tmin_c, tmax_c, self.params.vernalization_rate_table_c
            )
        self.state = PhenologyState(
            accumulated_gdd=self.state.accumulated_gdd + gdd,
            stage=self.state.stage,
            vernalization_units=vern,
        )
        if self.event_bus is not None:
            self.event_bus.emit(
                GddAccumulated(daily_gdd=gdd, total_gdd=self.state.accumulated_gdd)
            )

        next_stage = self._resolve_next_stage()
        if next_stage is not None:
            prev = self.state.stage
            self.state = PhenologyState(
                accumulated_gdd=self.state.accumulated_gdd,
                stage=next_stage,
                vernalization_units=self.state.vernalization_units,
            )
            if self.event_bus is not None:
                self.event_bus.emit(
                    StageChanged(
                        from_stage=prev,
                        to_stage=self.state.stage,
                        at_gdd=self.state.accumulated_gdd,
                    )
                )

        return self.state
