"""Immutable sulfur process-rate parameters.

Base rate constants for the (non-redox) soil-sulfur transformations,
collected in a frozen dataclass so they are calibratable and the adsorption
term can carry an explicit, literature-anchored soil dependence — mirroring
:class:`agrogame.soil.phosphorus.params.PhosphorusRateParams`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SulfurRateParams:
    """Base rate constants for sulfur transformations.

    Organic-S mineralisation has no rate here: organic S is released with the
    SOM decomposition flux by the layer's C:S (#738, ADR-025 clause 3).

    SO4 adsorption is reversible and rises with acidity and Fe/Al-oxide
    (clay) surface area, but is markedly weaker and more labile than phosphate
    fixation (Bolan et al. 1988, J. Soil Sci.; Curtin & Syers 1990, J. Soil
    Sci.; Marsh et al. 1987). The clay response is reference-normalized so a
    loam-textured layer is unchanged (multiplier 1.0).

    Attributes:
        adsorption_weekly_min: Weekly SO4-adsorption fraction of the available
            pool at/above neutral pH (equilibrium regime).
        adsorption_weekly_max: Weekly SO4-adsorption fraction under strongly
            acidic conditions, before texture modulation.
        desorption_weekly: Weekly fraction of the adsorbed pool released back
            to solution, giving the reversibility characteristic of sulfate
            (unlike near-irreversible P fixation).
        adsorption_clay_reference_pct: Clay % at which the adsorption clay
            multiplier equals 1.0 (loam reference, matching TEXTURE_TO_CLAY).
        adsorption_clay_sensitivity: Slope of the linear clay response.
        adsorption_clay_min_mult: Lower clamp on the clay multiplier.
        adsorption_clay_max_mult: Upper clamp on the clay multiplier.
    """

    # SO4 adsorption / desorption (weaker + reversible vs. P fixation)
    adsorption_weekly_min: float = 0.003
    adsorption_weekly_max: float = 0.015
    desorption_weekly: float = 0.01

    # Adsorption texture dependence
    adsorption_clay_reference_pct: float = 22.0
    adsorption_clay_sensitivity: float = 0.75
    adsorption_clay_min_mult: float = 0.3
    adsorption_clay_max_mult: float = 3.0
