"""Immutable nitrogen process-rate parameters.

Base daily rate constants for the soil-nitrogen transformations, previously
inline magic scalars in :mod:`agrogame.soil.nitrogen.cycle`. Collecting them in
a frozen dataclass makes them calibratable and lets rates with strong soil
dependence be modulated by texture without editing the process code.

The nitrification parameters are DSSAT-CSM ``SOILNI`` constants (#730,
ADR-025); the other defaults reproduce the historical inline values.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NitrogenRateParams:
    """Base daily rate constants for nitrogen transformations.

    Mineralisation, denitrification and volatilisation base rates are per-day
    first-order fractions applied to the relevant pool, then modulated in code
    by their own temperature (Q10), moisture, aeration and pH factors.
    Nitrification has no base rate: its daily fraction is the DSSAT-CSM
    ``SOILNI`` product of a temperature, a water and a pH factor, clamped to
    [0, 1] (#730, ADR-025). No N rate reads the microbial activity index.

    Soil-texture dependence (AC3) is expressed for denitrification only, where
    the literature link to clay is strongest: finer-textured soils hold more
    water-filled pore space and anaerobic microsites, raising denitrification
    several-fold (Barton et al. 1999, Aust. J. Soil Res.; Groffman & Tiedje
    1989, SSSAJ). The clay response is reference-normalized so a soil at
    ``denit_clay_reference_pct`` clay is unchanged (multiplier 1.0); it is also
    neutral when a layer exposes no clay content.

    Attributes:
        mineralization_base_rate: Organic-N -> NH4+ first-order fraction per
            day (Stanford & Smith 1972, SSSAJ; typical ~0.5-1% of the active
            organic-N pool per day at 20 degC).
        nitrification_tfactor_e_over_r_k: Activation energy over the gas
            constant (K) of the nitrification temperature factor
            ``TFACTOR = exp(-6572 / (T + 273.0) + 21.4)``, the daily fraction
            of NH4+ nitrified at optimal water and pH (DSSAT-CSM ``develop``
            ``Soil/Inorganic_N/SOILNI.for:621-622``, "Nitrification based on
            Gilmour", no year given; Gilmour 1984, SSSAJ 48:1262-1266,
            doi:10.2136/sssaj1984.03615995004800060012x, reports an Arrhenius
            rate constant over 16-28 degC).
        nitrification_tfactor_ln_a: Natural log of the pre-exponential factor
            of the same Arrhenius line (``SOILNI.for:622``).
        nitrification_ph_slope: Slope (per pH unit) of the nitrifier pH factor
            ``PHFACT = max(0, min(1, slope * pH + intercept))``, DSSAT-CSM
            ``SOILNI.for:637`` ``PHFACT = AMIN1(1.0, 0.33*PH(L) - 1.36)``, its
            floor at 0 from ``NFAC = AMAX1(0.0, ...)`` (line 652). The factor
            is 0 at pH 4.12 and 1 from pH 7.15 (#558).
        nitrification_ph_intercept: Intercept of the same DSSAT-CSM line.
        denitrification_base_rate: NO3- loss first-order fraction per day
            under fully anaerobic conditions (WOFOST/APSIM order of
            magnitude; a few %/day).
        volatilization_base_rate: NH3 volatilization first-order fraction per
            day of the exposed surface-fertilizer NH4+ pool at the urea-band
            reference pH (~5%/day baseline; Sommer, Schjoerring & Denmead
            2004, Adv. Agron. 82). Native and incorporated NH4+ loses this
            rate scaled by the NH3 fraction at the bulk soil pH, about 1 %
            of the band value at pH 6.8.
        volatilization_max_rate: Upper cap on realized daily volatilization
            fraction after temperature scaling (~10%/day).
        fertilizer_incorporation_rate_per_day: Daily fraction of the exposed
            surface-fertilizer NH4+ pool that dissolution, rain and diffusion
            move into the soil matrix, where it volatilizes as native NH4+.
            With the 5%/day base rate the exposed pool decays at ~19%/day
            before nitrification and uptake. Since #730 nitrification drains
            the exposed NH4+ within one to two weeks, and cumulative urea loss
            on NL loam maize (200 kg N, split 40/30/30, seeds 42-51) is about
            8 % of the applied N, below the 10-30 % field range (Bouwman,
            Boumans & Batjes 2002, Global Biogeochem. Cycles 16: 1024); the
            calibration under competition is issue 743.
        denit_clay_reference_pct: Clay % at which the denitrification clay
            multiplier equals 1.0 (loam reference, matching TEXTURE_TO_CLAY).
        denit_clay_sensitivity: Slope of the linear clay response; the
            multiplier is ``1 + sensitivity * (clay_pct - reference) /
            reference``.
        denit_clay_min_mult: Lower clamp on the denitrification clay
            multiplier (coarse, well-aerated soils).
        denit_clay_max_mult: Upper clamp on the denitrification clay
            multiplier (heavy clay soils).
        enable_self_mineralization: When True (default), the cycle mineralises
            its own ``SoilNitrogenState.organic_n`` pool via
            ``mineralization_base_rate`` — the original AGRO-17 behaviour, kept
            so a standalone ``NitrogenCycle`` (and its unit tests) still
            produce mineral N without a SOM module. When False, the cycle does
            no self-mineralisation and treats the SOM module (3-pool RothC;
            Coleman & Jenkinson 1996) as the *single* authoritative
            N-mineralisation source, injected via ``SOMDecomposed`` events.
            The orchestrated full sim runs with this False (#351): previously
            both this pool *and* the SOM pool mineralised the same organic
            matter into NH4 every day, roughly 5× realistic net mineralisation
            (~1-3 kg N/ha/day; Stanford & Smith 1972, SSSAJ). That
            double-counting pinned root-zone mineral N implausibly high
            (~340-500 kg/ha), so uptake always met demand and neither N stress
            nor fertiliser carried consequence.
    """

    mineralization_base_rate: float = 0.001
    nitrification_tfactor_e_over_r_k: float = 6572.0
    nitrification_tfactor_ln_a: float = 21.4
    nitrification_ph_slope: float = 0.33
    nitrification_ph_intercept: float = -1.36
    denitrification_base_rate: float = 0.02
    volatilization_base_rate: float = 0.05
    volatilization_max_rate: float = 0.10
    fertilizer_incorporation_rate_per_day: float = 0.15

    # Denitrification texture dependence (AC3)
    denit_clay_reference_pct: float = 22.0
    denit_clay_sensitivity: float = 0.5
    denit_clay_min_mult: float = 0.5
    denit_clay_max_mult: float = 2.0

    # SOM-authoritative mineralisation (#351): see class docstring.
    enable_self_mineralization: bool = True
