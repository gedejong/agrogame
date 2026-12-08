"""Three-pool SOM decomposition module (RothC/Century-inspired).

Decomposes soil organic matter through labile, intermediate, and stable pools
with temperature- and moisture-dependent kinetics, humification transfers,
and coupled C-N cycling.

References:
    Coleman & Jenkinson (1996) — RothC-26.3 model description.
    Parton et al. (1987) — Century model.
    Linn & Doran (1984) — Aerobic/anaerobic moisture response.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import math
from typing import Any

from agrogame.params.memory import RuntimeMemory
from agrogame.params.ports import SoilProfileView


# ---------------------------------------------------------------------------
# Parameters
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SOMPoolParams:
    """Pool-specific decomposition parameters (RothC-inspired defaults)."""

    # Decomposition rates (1/day)
    k_labile: float = 0.05  # ~20 d turnover at 25 °C
    k_intermediate: float = 0.001  # ~3 yr turnover
    k_stable: float = 0.00005  # ~55 yr turnover

    # Humification fractions (decomposed C transferred to next pool)
    humification_labile_to_inter: float = 0.3
    humification_inter_to_stable: float = 0.1

    # Microbial growth efficiency per pool
    mge_labile: float = 0.40
    mge_intermediate: float = 0.20
    mge_stable: float = 0.15

    # Priming and N cycling
    priming_max: float = 1.5  # max priming multiplier
    cn_critical: float = 25.0  # C:N above which N immobilization occurs

    # Initial pool sizing: fresh-C input (root and litter) declines roughly
    # exponentially with depth (Jackson et al. 1996), so the labile and
    # intermediate shares of the kinetic steady state are attenuated by
    # exp(-depth below the topsoil mid-point / this length). <= 0 disables it.
    fresh_input_efolding_depth_cm: float = 30.0

    # New fields start after a reference bare-soil interval: 60 d at 17 C,
    # optimum moisture, no priming or fresh inputs. This conditions the fast
    # pool before the scored season; measured total C is preserved by scaling
    # the resulting shares. See ADR-015 for the explicit forcing assumption.
    initial_fallow_days: int = 60

    # Aggregate protection (AGRO-104)
    # Base protected fractions (at 40% clay — scaled linearly by clay_pct)
    protection_frac_labile: float = 0.10  # 10% of labile protected
    protection_frac_intermediate: float = 0.40  # 40% of intermediate
    protection_frac_stable: float = 0.60  # 60% of stable
    protection_reduction: float = 0.70  # protected C decomposes 70% slower
    clay_protection_scale: float = 40.0  # clay% at which protection is 100%
    wet_dry_disruption_days: int = 7  # days protection disabled after disruption
    wet_dry_dry_threshold: float = 0.3  # WFPS below = dry
    wet_dry_wet_threshold: float = 0.6  # WFPS above = wet (triggers after dry)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


@dataclass
class SOMLayerPool:
    """Per-pool C and N state for a single soil layer."""

    c_kg_ha: float = 0.0
    n_kg_ha: float = 0.0

    @property
    def cn_ratio(self) -> float:
        """Return C:N ratio, or 0.0 when N is non-positive."""
        if self.n_kg_ha <= 0.0:
            return 0.0
        return self.c_kg_ha / self.n_kg_ha


@dataclass
class SOMLayerState:
    """Aggregated SOM state for one soil layer (three pools)."""

    labile: SOMLayerPool = field(default_factory=SOMLayerPool)
    intermediate: SOMLayerPool = field(default_factory=SOMLayerPool)
    stable: SOMLayerPool = field(default_factory=SOMLayerPool)
    cumulative_co2_c_kg_ha: float = 0.0

    @property
    def total_c(self) -> float:
        return self.labile.c_kg_ha + self.intermediate.c_kg_ha + self.stable.c_kg_ha

    @property
    def total_n(self) -> float:
        return self.labile.n_kg_ha + self.intermediate.n_kg_ha + self.stable.n_kg_ha


@dataclass
class SOMState:
    """SOM state across all soil layers."""

    layers: list[SOMLayerState] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Fluxes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SOMDailyFluxes:
    """Daily C and N fluxes returned by :meth:`ThreePoolSOM.daily_step`."""

    decomposed_c_kg_ha: float  # total C decomposed across pools
    co2_c_kg_ha: float  # C lost as CO2 respiration
    mineralized_n_kg_ha: float  # net N released (negative = immobilization)
    immobilized_n_kg_ha: float  # N drawn from mineral pool
    humified_c_kg_ha: float  # C transferred between pools
    microbial_c_kg_ha: float  # C allocated to microbial growth (MGE)
    # Share of the layer's pool C that left the pools today, CO2 plus microbial
    # C, over the C after fresh inputs and before decomposition (#738). Organic
    # P and S are released by this share (ADR-025 clause 3).
    c_loss_fraction: float = 0.0


# ---------------------------------------------------------------------------
# Default C:N ratios for initialisation
# ---------------------------------------------------------------------------

_DEFAULT_CN_LABILE = 12.0
_DEFAULT_CN_INTERMEDIATE = 15.0
_DEFAULT_CN_STABLE = 20.0

# van Bemmelen factor: C = OM * 0.58
_VAN_BEMMELEN = 0.58

# Clay content assumed for a profile layer that carries none (the
# texture-derived default of ``agrogame.soil.models.SoilLayer``).
_DEFAULT_CLAY_PCT = 22.0


def steady_state_fractions(
    params: SOMPoolParams, clay_pct: float, mwd_mm: float = 0.0
) -> tuple[float, float, float]:
    """Shares of total organic C per pool at the kinetic steady state.

    Under a constant fresh-C input ``F`` into the labile pool each pool
    settles where its inflow balances its first-order decomposition::

        C_lab = F / k_lab_eff
        C_int = h_li * F / k_int_eff
        C_stb = h_li * h_is * F / k_stb_eff

    ``k_*_eff`` is a pool's rate constant times its aggregate-protection
    factor (the same factor ``daily_step`` applies) and ``h_*`` are the
    humification fractions that route decomposed C down the chain.
    Normalising removes ``F`` and the temperature/moisture modifier shared by
    all pools, so the shares depend only on the rate constants, the
    humification fractions and protection (clay, aggregate MWD). This is the
    equilibrium initialisation of RothC and Century (Coleman & Jenkinson 1996;
    Parton et al. 1987) applied to this module's own kinetics: pools start
    where a steady input would keep them, so no pool relaxes towards its
    equilibrium during the first season.

    Returns ``(labile, intermediate, stable)`` summing to 1.
    """
    from agrogame.soil.aggregation.dynamic_state import som_protection_factor

    def k_eff(k: float, base_frac: float) -> float:
        return k * som_protection_factor(
            base_frac,
            clay_pct,
            mwd_mm,
            clay_scale=params.clay_protection_scale,
            protection_reduction=params.protection_reduction,
        )

    h_li = params.humification_labile_to_inter
    h_is = params.humification_inter_to_stable
    w_lab = 1.0 / k_eff(params.k_labile, params.protection_frac_labile)
    w_int = h_li / k_eff(params.k_intermediate, params.protection_frac_intermediate)
    w_stb = h_li * h_is / k_eff(params.k_stable, params.protection_frac_stable)
    total = w_lab + w_int + w_stb
    return w_lab / total, w_int / total, w_stb / total


def _fresh_input_attenuation(
    depth_below_topsoil_cm: float, efolding_cm: float
) -> float:
    """Relative fresh-C input at depth (1 in the topsoil, e-folding below).

    Root and litter inputs decline roughly exponentially with depth
    (Jackson et al. 1996; Jobbagy & Jackson 2000) and subsoil carbon persists
    largely because that fresh supply is missing (Fontaine et al. 2007), so
    the pools that fresh input sustains shrink with depth while the stable
    pool takes the remainder.
    """
    if depth_below_topsoil_cm <= 0.0 or efolding_cm <= 0.0:
        return 1.0
    return math.exp(-depth_below_topsoil_cm / efolding_cm)


# ---------------------------------------------------------------------------
# Module
# ---------------------------------------------------------------------------


class ThreePoolSOM(RuntimeMemory):
    """Three-pool soil organic matter decomposition module.

    Inspired by RothC (Coleman & Jenkinson 1996) and Century (Parton 1987).
    Tracks labile, intermediate, and stable C/N pools per soil layer with
    temperature, moisture, and C:N quality modifiers.
    """

    # Saved with the patch (#577). The pools travel in the soil snapshot; the
    # disruption countdown and each layer's cumulative CO2 travel here. All of
    # it is soil-owned, so a crop change keeps it (#583).
    _MEMORY = ("_disruption_days",)

    def memory_to_dict(self, *, soil_only: bool = False) -> dict[str, Any]:
        """Return the disruption countdown and per-layer cumulative CO2."""
        data = super().memory_to_dict(soil_only=soil_only)
        data["cumulative_co2_c_kg_ha"] = [
            ly.cumulative_co2_c_kg_ha for ly in self.state.layers
        ]
        return data

    def restore_memory(self, data: Mapping[str, Any]) -> None:
        """Restore the countdown and, when saved, each layer's cumulative CO2."""
        super().restore_memory(data)
        co2 = data.get("cumulative_co2_c_kg_ha")
        if co2 is None:
            return
        if len(co2) != len(self.state.layers):
            raise ValueError(
                f"cumulative_co2_c_kg_ha has {len(co2)} layers, "
                f"expected {len(self.state.layers)}"
            )
        for layer, value in zip(self.state.layers, co2, strict=True):
            layer.cumulative_co2_c_kg_ha = float(value)

    def __init__(self, params: SOMPoolParams, n_layers: int) -> None:
        if n_layers < 1:
            raise ValueError(f"n_layers must be >= 1, got {n_layers}")
        if (
            not isinstance(params.initial_fallow_days, int)
            or params.initial_fallow_days < 0
        ):
            raise ValueError("initial_fallow_days must be a non-negative integer")
        self.params = params
        # Per-layer disruption countdown (days remaining with protection=0)
        self._disruption_days: list[int] = [0] * n_layers
        self.state = SOMState(
            layers=[
                SOMLayerState(
                    labile=SOMLayerPool(),
                    intermediate=SOMLayerPool(),
                    stable=SOMLayerPool(),
                )
                for _ in range(n_layers)
            ]
        )

    # ------------------------------------------------------------------
    # Initialisation from soil profile
    # ------------------------------------------------------------------

    def initialize_from_profile(self, profile: SoilProfileView) -> None:
        """Set initial pool sizes from soil organic matter percentage.

        Total organic C per layer follows from OM % (C = OM × 0.58, van
        Bemmelen) and is split between the pools at the kinetic steady state of
        this module's own rate constants (:func:`steady_state_fractions`,
        evaluated with the layer's clay content and no aggregation). Below the
        topsoil the labile and intermediate shares are attenuated with depth
        (``fresh_input_efolding_depth_cm``) because the fresh-C input that
        sustains them declines with depth; the stable pool takes the remainder.
        N follows from the pool C:N ratios (labile 12, intermediate 15,
        stable 20).

        The input-fed shares are then conditioned through the configured
        reference fallow and normalised to the measured layer SOC (ADR-015).

        The profile must have at least as many layers as ``self.state.layers``.
        """
        params = self.params
        z_top_cm = 0.0
        z_mid_topsoil_cm = profile.layers[0].depth_cm / 2.0 if profile.layers else 0.0
        for i, layer_state in enumerate(self.state.layers):
            if i >= len(profile.layers):
                break
            soil_layer = profile.layers[i]
            z_mid_cm = z_top_cm + soil_layer.depth_cm / 2.0
            z_top_cm += soil_layer.depth_cm

            # Total organic C in kg/ha (OM% → fraction, times depth and bulk density)
            # 1 ha = 10 000 m², depth in cm → m, density g/cm³ → kg/m³ (×1000)
            depth_m = soil_layer.depth_cm / 100.0
            bulk_kg_m3 = soil_layer.bulk_density_g_cm3 * 1000.0
            om_fraction = soil_layer.organic_matter_pct / 100.0
            total_om_kg_ha = om_fraction * bulk_kg_m3 * depth_m * 10_000.0
            total_c_kg_ha = total_om_kg_ha * _VAN_BEMMELEN

            clay_pct = getattr(soil_layer, "clay_pct", None)
            if clay_pct is None:
                clay_pct = _DEFAULT_CLAY_PCT
            frac_lab, frac_int, _ = steady_state_fractions(params, clay_pct)
            attenuation = _fresh_input_attenuation(
                z_mid_cm - z_mid_topsoil_cm, params.fresh_input_efolding_depth_cm
            )
            frac_lab *= attenuation
            frac_int *= attenuation

            c_lab = total_c_kg_ha * frac_lab
            c_int = total_c_kg_ha * frac_int
            c_stb = total_c_kg_ha - c_lab - c_int

            layer_state.labile.c_kg_ha = c_lab
            layer_state.labile.n_kg_ha = c_lab / _DEFAULT_CN_LABILE

            layer_state.intermediate.c_kg_ha = c_int
            layer_state.intermediate.n_kg_ha = c_int / _DEFAULT_CN_INTERMEDIATE

            layer_state.stable.c_kg_ha = c_stb
            layer_state.stable.n_kg_ha = c_stb / _DEFAULT_CN_STABLE

        self._condition_initial_shares(profile)

    def _condition_initial_shares(self, profile: SoilProfileView) -> None:
        """Condition pool shares under the no-input forcing used during play.

        A constant-input equilibrium is a prior for the shares, not a steady
        state after the input ceases. Apply a reference pre-sowing fallow to
        those shares, then normalize to measured SOC. This is initialization,
        not an in-game flux: it emits nothing and starts respiration at zero.
        RothC's initialization likewise matches measured SOC to a specified
        input history (Coleman & Jenkinson 1996; ADR-015).
        """
        stocks = [layer.total_c for layer in self.state.layers]
        for _ in range(self.params.initial_fallow_days):
            for i, soil_layer in enumerate(profile.layers[: len(stocks)]):
                clay = getattr(soil_layer, "clay_pct", None)
                self.daily_step(
                    i,
                    temp_c=17.0,
                    wfps=0.6,
                    clay_pct=_DEFAULT_CLAY_PCT if clay is None else clay,
                )
        for layer, stock in zip(self.state.layers, stocks, strict=False):
            scale = stock / layer.total_c if layer.total_c > 0.0 else 1.0
            for pool, cn in (
                (layer.labile, _DEFAULT_CN_LABILE),
                (layer.intermediate, _DEFAULT_CN_INTERMEDIATE),
                (layer.stable, _DEFAULT_CN_STABLE),
            ):
                pool.c_kg_ha *= scale
                pool.n_kg_ha = pool.c_kg_ha / cn
            layer.cumulative_co2_c_kg_ha = 0.0

    # ------------------------------------------------------------------
    # Wet-dry disruption (Birch effect, AGRO-104)
    # ------------------------------------------------------------------

    def apply_wet_dry_disruption(self, layer_idx: int) -> None:
        """Disable aggregate protection for a layer after a wet-dry cycle.

        Sets a countdown timer that keeps protection at zero for
        ``params.wet_dry_disruption_days``. During this window, all SOM
        in the layer decomposes at unprotected rates (Birch effect).
        No C is created or destroyed — only the rate multiplier changes.

        Ref: Birch (1958) — flush of decomposition after rewetting.
        """
        if 0 <= layer_idx < len(self._disruption_days):
            self._disruption_days[layer_idx] = self.params.wet_dry_disruption_days

    # ------------------------------------------------------------------
    # Environmental modifiers
    # ------------------------------------------------------------------

    @staticmethod
    def _temperature_factor(temp_c: float) -> float:
        """Q10 = 2 temperature response centred on 25 °C (RothC)."""
        return float(2.0 ** ((temp_c - 25.0) / 10.0))

    @staticmethod
    def _moisture_factor(wfps: float) -> float:
        """Optimum at 60 % WFPS (Linn & Doran 1984)."""
        if wfps <= 0.0:
            return 0.0
        if wfps <= 0.6:
            return min(1.0, wfps / 0.6)
        return max(0.0, 1.0 - (wfps - 0.6) / 0.4)

    # ------------------------------------------------------------------
    # Per-pool decomposition helper
    # ------------------------------------------------------------------

    def _decompose_pool(
        self,
        pool: SOMLayerPool,
        k: float,
        mge: float,
        hum_frac: float,
        receiver: SOMLayerPool | None,
        env_f: float,
    ) -> tuple[float, float, float, float, float]:
        """Decompose a single pool. Returns 5-tuple of C/N fluxes."""
        if pool.c_kg_ha <= 0.0:
            return 0.0, 0.0, 0.0, 0.0, 0.0

        cn = pool.cn_ratio
        cn_qf = min(1.0, self.params.cn_critical / cn) if cn > 0 else 1.0

        decomposed_c = min(pool.c_kg_ha, pool.c_kg_ha * k * env_f * cn_qf)
        decomposed_n = min(pool.n_kg_ha, decomposed_c / cn) if cn > 0 else 0.0

        humified_c = decomposed_c * hum_frac
        microbial_c = decomposed_c * mge
        co2_c = max(0.0, decomposed_c - humified_c - microbial_c)

        pool.c_kg_ha -= decomposed_c
        pool.n_kg_ha -= decomposed_n

        if receiver is not None and humified_c > 0.0:
            receiver.c_kg_ha += humified_c
            receiver.n_kg_ha += decomposed_n * hum_frac

        return decomposed_c, co2_c, humified_c, microbial_c, decomposed_n

    # ------------------------------------------------------------------
    # Daily step
    # ------------------------------------------------------------------

    def _protection_factor(
        self,
        base_frac: float,
        clay_pct: float,
        layer_idx: int,
        mwd_mm: float = 0.0,
    ) -> float:
        """Compute effective protection rate reduction for a pool.

        Returns a multiplier in [1 - protection_reduction, 1.0] where
        1.0 = no protection (sand/disrupted) and lower = more protection.

        Combines clay-based chemical protection with MWD-based physical
        protection from aggregation.

        Ref: Six et al. (2002) — aggregate stabilization and clay content;
             Tisdall & Oades 1982 — aggregate hierarchy.
        """
        # During disruption, protection is disabled (Birch effect)
        if self._disruption_days[layer_idx] > 0:
            return 1.0
        from agrogame.soil.aggregation.dynamic_state import som_protection_factor

        return som_protection_factor(
            base_frac,
            clay_pct,
            mwd_mm,
            clay_scale=self.params.clay_protection_scale,
            protection_reduction=self.params.protection_reduction,
        )

    def daily_step(
        self,
        layer_idx: int,
        temp_c: float,
        wfps: float,
        priming_multiplier: float = 1.0,
        fresh_c_input: float = 0.0,
        fresh_n_input: float = 0.0,
        clay_pct: float = 22.0,
        mwd_mm: float = 0.0,
    ) -> SOMDailyFluxes:
        """Process one layer for one day.

        Args:
            layer_idx: Index into ``self.state.layers``.
            temp_c: Soil temperature (°C).
            wfps: Water-filled pore space (0–1).
            priming_multiplier: Rhizosphere priming factor (≥ 1).
            fresh_c_input: Fresh organic C added to labile pool (kg C/ha).
            fresh_n_input: Fresh organic N added to labile pool (kg N/ha).
            clay_pct: Clay content (%) for aggregate protection scaling.
            mwd_mm: Mean weight diameter (mm) for physical SOM protection.

        Returns:
            :class:`SOMDailyFluxes` with decomposition, respiration, and N fluxes.
        """
        if layer_idx < 0 or layer_idx >= len(self.state.layers):
            raise IndexError(
                f"layer_idx {layer_idx} out of range [0, {len(self.state.layers)})"
            )

        params = self.params
        layer = self.state.layers[layer_idx]

        temp_f = self._temperature_factor(temp_c)
        moist_f = self._moisture_factor(wfps)
        env_f = temp_f * moist_f

        priming = min(max(priming_multiplier, 1.0), params.priming_max)

        # --- Add fresh inputs to labile pool ---
        layer.labile.c_kg_ha += fresh_c_input
        layer.labile.n_kg_ha += fresh_n_input

        # Snapshot total C before decomposition (for mass-balance check)
        total_c_before = layer.total_c

        # --- Aggregate protection rate multipliers (AGRO-104) ---
        pf_lab = self._protection_factor(
            params.protection_frac_labile, clay_pct, layer_idx, mwd_mm
        )
        pf_int = self._protection_factor(
            params.protection_frac_intermediate, clay_pct, layer_idx, mwd_mm
        )
        pf_stb = self._protection_factor(
            params.protection_frac_stable, clay_pct, layer_idx, mwd_mm
        )

        # Decrement disruption counter
        if self._disruption_days[layer_idx] > 0:
            self._disruption_days[layer_idx] -= 1

        # --- Decompose each pool via helper ---
        pool_specs = [
            (
                layer.labile,
                params.k_labile * priming * pf_lab,
                params.mge_labile,
                params.humification_labile_to_inter,
                layer.intermediate,
            ),
            (
                layer.intermediate,
                params.k_intermediate * pf_int,
                params.mge_intermediate,
                params.humification_inter_to_stable,
                layer.stable,
            ),
            (layer.stable, params.k_stable * pf_stb, params.mge_stable, 0.0, None),
        ]

        total_decomposed_c = 0.0
        total_co2_c = 0.0
        total_humified_c = 0.0
        total_microbial_c = 0.0
        total_decomposed_n = 0.0

        for pool, k, mge, hum_frac, receiver in pool_specs:
            dc, co2, hum, mic, dn = self._decompose_pool(
                pool, k, mge, hum_frac, receiver, env_f
            )
            total_decomposed_c += dc
            total_co2_c += co2
            total_humified_c += hum
            total_microbial_c += mic
            total_decomposed_n += dn

        # --- N mineralisation / immobilization ---
        # N released from decomposition minus N retained in humified transfers
        net_mineralized_n = total_decomposed_n * (
            1.0 - params.humification_labile_to_inter
        )
        immobilized_n = 0.0

        if total_decomposed_c > 0.0 and total_decomposed_n > 0.0:
            effective_cn = total_decomposed_c / total_decomposed_n
            if effective_cn > params.cn_critical:
                # N deficit — need immobilization from mineral pool
                n_demand = total_decomposed_c / params.cn_critical
                n_deficit = n_demand - total_decomposed_n
                immobilized_n = max(0.0, n_deficit)
                net_mineralized_n = -immobilized_n

        # Update cumulative CO2
        layer.cumulative_co2_c_kg_ha += total_co2_c

        # --- Mass-balance check ---
        # C in = total_c_before + fresh inputs (already added)
        # C out = remaining pools + co2 + microbial (exported)
        total_c_after = layer.total_c
        c_accounted = total_c_after + total_co2_c + total_microbial_c
        if total_c_before > 0.0:
            balance_error = abs(c_accounted - total_c_before) / total_c_before
            if balance_error >= 0.001:
                raise ValueError(
                    f"SOM C mass-balance error: {balance_error:.4%} "
                    f"(before={total_c_before:.4f}, "
                    f"accounted={c_accounted:.4f})"
                )

        return SOMDailyFluxes(
            decomposed_c_kg_ha=total_decomposed_c,
            co2_c_kg_ha=total_co2_c,
            mineralized_n_kg_ha=net_mineralized_n,
            immobilized_n_kg_ha=immobilized_n,
            humified_c_kg_ha=total_humified_c,
            microbial_c_kg_ha=total_microbial_c,
            # Microbial C counts as lost: it leaves for a pool that holds no P
            # or S (#614). Humified C stays in the layer's pools.
            c_loss_fraction=(
                (total_co2_c + total_microbial_c) / total_c_before
                if total_c_before > 0.0
                else 0.0
            ),
        )
