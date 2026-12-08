"""Shared components across the nutrient cycles (N, P, S, micronutrients).

Exposes :class:`EnvironmentalCache`, the per-layer environmental signal
cache (pH, root fractions) that the individual cycles compose instead of
hand-rolling identical handlers. ``som_release`` holds the organic P and S
release by the SOM C flux (#738).
"""

from __future__ import annotations

from .environment_cache import EnvironmentalCache

__all__ = ["EnvironmentalCache"]
