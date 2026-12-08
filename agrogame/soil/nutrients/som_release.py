"""Organic P and S released with the C that leaves SOM (#738, ADR-025 clause 3).

The CENTURY / DSSAT-CSM form: a SOM pool's P and S move with its C flow, and
the share respired is mineralised at the pool's C:E ratio.

- S: DayCent (Colorado State University; ``github.com/tarahudiburg/DayCent``
  @ ``9e2b9bb2``) carries S as element 3 (``Source/const.inc:31,34``). Each
  SOM flow moves N, P and S together (``somdec.f:294-295``, loop
  ``iel = 1, nelem``). E leaves the source pool in proportion to the C flow,
  ``outofa = anps*(cflow/tca)`` (``esched.f:54``). E respired with CO2 is
  mineralised at the source pool's E:C, ``mnrflo = co2los*estatv/tcstva``
  (``respir.f:86-87``). Model: Parton, Stewart & Cole 1988, Biogeochemistry
  5:109-131, doi:10.1007/BF02180320.
- P: DSSAT-CSM ``SOMDEC_C.for`` (develop @ ``25c93b9a``) computes one
  ``TCFLOW = SOMxC*DEFAC*...`` per pool (``:240, :306, :353``), and P follows
  each C flow through ``EFLOW_C`` (``:281-293``, ``:389-400``).

Simplification: one C:P and one C:S per layer, shared by AgroGame's three SOM
pools. With equal ratios, ``esched`` moves the humified flow's E into the
receiving pool at that pool's own ratio, so nothing is mineralised or
immobilised there; the net release is E x (C leaving the pools) / (C in the
pools). The C leaving is CO2 plus microbial C, because microbial C goes to a
pool that holds no P or S (#614). Not ported: per-pool variable C:E
(``bgdrat.f``, ``VARAT*``), immobilisation (``esched.f:74``; issue 749),
``candec`` E-limitation of decomposition, organic E leaching
(``somdec.f:259-274``) and surface pools.
"""

from __future__ import annotations


def som_release_kg_ha(organic_kg_ha: float, c_loss_fraction: float) -> float:
    """Organic E released when ``c_loss_fraction`` of the layer's SOM C leaves.

    Args:
        organic_kg_ha: The layer's organic P or S before the release (kg/ha).
        c_loss_fraction: ``SOMDecomposed.c_loss_fraction``, clamped to [0, 1].

    Returns:
        The E moved from the organic to the mineral pool (kg/ha), never
        negative and never more than ``organic_kg_ha``.
    """
    if organic_kg_ha <= 0.0:
        return 0.0
    return organic_kg_ha * max(0.0, min(1.0, c_loss_fraction))
