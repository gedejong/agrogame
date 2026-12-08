"""Constants for phosphorus module calculations."""

from __future__ import annotations

# Soil geometry/conversion (shared with nitrogen for consistency)
SOIL_AREA_M2_PER_HA: float = 10000.0
BULK_DENSITY_G_CM3_TO_KG_M3: float = 1000.0

# Organic matter to phosphorus conversion (fraction of OM mass that is P).
# Organic C:P 100, DSSAT-CSM's initial C:P of its combined SOM2+3 P pool
# (``SOMFX048.SDA:144``, ``CES23(1,2) = 100.``). OM is 58 % C (van Bemmelen,
# as the SOM pools use), so the P fraction of OM is 0.58 / 100 = 0.0058. C:P
# 100 lies inside every CENTURY soil SOM range (DayCent ``fix.100``
# ``VARAT*``: SOM1 30-150, SOM2 100-400, SOM3 50-200). Organic P is released
# with the SOM C flux at this ratio (#738). Edwin's ruling D1, 2026-12-08;
# new games only, since a save restores its stored organic P.
ORGANIC_MATTER_P_FRACTION: float = 0.0058

# pH anchor points for availability (dimensionless multiplier)
PH_AVAILABILITY_ANCHORS: tuple[tuple[float, float], ...] = (
    (4.0, 0.0),
    (5.0, 0.5),
    (6.5, 1.0),
    (7.0, 1.0),
    (8.0, 0.7),
    (9.0, 0.0),
)

# Weekly fixation fraction bounds moved to ``PhosphorusRateParams`` (#320).

# Heavy drainage threshold for minimal P movement (mm/day)
HEAVY_DRAINAGE_MM: float = 50.0

# Fraction of available P that may move under heavy drainage (very small)
HEAVY_DRAINAGE_P_FRACTION: float = 0.001
