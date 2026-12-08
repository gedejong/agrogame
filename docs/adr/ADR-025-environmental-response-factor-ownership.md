# ADR-025: Ownership of environmental response factors

## Status

Accepted (Edwin, 2026-12-06; issue 736). Edwin accepted the rule and ruled on
the clause 3 open point: option 1, organic P and S mineralisation move onto the
SOM decomposition flux by C:P and C:S now, in one issue. Both options and their
evidence stay below as the record of what was considered.

## Context

No ADR or convention says which module owns an environmental response factor.
Two bugs so far came from multiplying the microbial activity index
(temperature × moisture × pH × priming, `agrogame/soil/microbes/biomass.py:95-103`)
by process factors that model the same conditions: #558 (pH in nitrification)
and #730 (moisture and temperature in nitrification). The #733 audit
([comment](https://github.com/gedejong/agrogame/issues/733#issuecomment-7457843911))
listed the multiplicative factors of every rate in `agrogame/soil/` and
`agrogame/plant/` and flagged each condition counted twice.

Provenance, as in the audit: **(M)** measured by the audit on `origin/main` @
`0a959f5b`, seeds 42-51, median unless stated; **(Q)** quoted by the audit from
the issue or PR named; **(C)** read from code at `0a959f5b`, not run. Paths
without a prefix are under `agrogame/soil/`.

- **The index reaches three live rates** (C), and in each it repeats a
  condition the rate already models:
  - nitrification: temperature twice, dry-side water three times, pH three
    times, and priming, which has no cited counterpart for an autotroph;
  - P mineralisation: water twice. Its own Q10 runs at a fixed 18 °C
    (`phosphorus/runtime.py:55`), so temperature is live only through the index;
  - S mineralisation: temperature twice, water twice.

  All three read the previous day's index, because `MicrobesRuntime` subscribes
  after the N, P and S runtimes (`agrogame/sim/orchestrator.py:770-795`) (C).
- **N self-mineralisation** (`nitrogen/cycle.py:537-541`) also multiplies the
  index onto its own temperature and moisture, but the orchestrator builds the
  cycle with `enable_self_mineralization=False` (`agrogame/sim/orchestrator.py:569`), so
  it is off in play (C).
- **The 3-pool SOM already takes each factor once.** It is the live N
  mineralisation and CO2 source and the largest rate in play
  (`som/pools.py:427`, `:512-516`). It takes temperature × moisture × C:N ×
  protection × priming, each once, and reads neither the activity index nor pH
  (C).
- **The index is the main damping in the three rates.** Loam maize, NL weather,
  365 days, 0 N: the layer-0 seasonal mean is 0.453, with a temperature-triangle
  component of 0.363; the index is 0.273 in layer 2 (M). Its temperature and
  moisture shapes are uncited placeholders (#69). Its pH response (Rousk,
  Brookes & Bååth 2009) is cited for heterotrophic respiration and growth only
  (C).
- **No cited model the audit read multiplies a process rate by a
  microbial-activity or biomass term.** Each process carries its own factors:
  DSSAT-CSM `SOILNI` nitrification (a clamped product of T, WFPS, pH and lag
  factors), APSIM NG `CERESNitrificationModel` (a minimum of T, W and pH
  factors), DSSAT `DECRAT_C` / `SOMDEC_C` (one `DEFAC` shared by the C, N and P
  flows of each SOM pool), DSSAT `SoilOrg` (T × W × C:N on FOM, T × W × DMOD ×
  pH on humus), DSSAT `Denit_Ceres` (soluble C × NO3 × W × T) and RothC
  (a × b × c). In CENTURY (active SOM) and RothC (BIO), microbial biomass is a
  pool, not a multiplier.

## Decision

1. Every process rate takes its environmental response factors from its own
   cited model, each condition once.
2. The microbial activity index is state of the microbial-biomass module. It
   drives microbial growth and mortality and is shown to the player (#628). It
   multiplies no other process rate.
3. A process whose cited model derives it from another flux takes that flux and
   adds no environmental factor of its own. The case at hand is organic P and S
   released by SOM decomposition, the CENTURY / DSSAT-CSM form:
   - P: in DSSAT-CSM CENTURY, organic P is released with the C flow by C:P
     (`SOMDEC_C.for:240, :306, :353`); DSSAT CERES `SoilOrg.for:726` releases P
     with the humus and FOM decomposition fractions. The audit read both in
     source.
   - S: CENTURY carries S as a fourth element released with the C flow by C:S.
     The audit cites this from the CENTURY model description and did not read
     it in source. DSSAT-CSM has no S module.
4. A condition the cited model omits stays omitted until an issue cites it. The
   index never fills the gap.

### Ruling on clause 3: P and S move onto the SOM flux now

**Note, 2026-12-08 (issue 738).** The CENTURY S form is verified in source.
DayCent (`github.com/tarahudiburg/DayCent` @ `9e2b9bb2`) carries S as element
3 (`Source/const.inc:31,34`). Each SOM flow moves N, P and S together
(`somdec.f:294-295`, loop `iel = 1, nelem`). E leaves the source pool in
proportion to the C flow, `outofa = anps*(cflow/tca)` (`esched.f:54`), and E
respired with CO2 is mineralised at the source pool's E:C,
`mnrflo = co2los*estatv/tcstva` (`respir.f:86-87`). Issue 738 implements it
with one C:P and one C:S per layer; immobilisation (`esched.f:74`) is issue
749.

Edwin chose option 1 on 2026-12-06. Option 1 has no measurement and part of its
cited form is unverified (below). The issue that implements it must therefore:

- carry a before/after measurement criterion, because the audit did not
  measure option 1's effect;
- verify the CENTURY S form (S released with the C flow by C:S) in source
  before any code is written, because the audit cites it from the model
  description only.

**Option 1, the SOM flux now (chosen).** One issue moves organic P and S
mineralisation onto the SOM decomposition flux by C:P and C:S (the audit's
"2+3 alt." child), replacing the two issues of option 2.

- Not measured. The audit did not run it, so its effect on the P and S flux,
  on grain and on realism values is unknown.
- The P form is read in DSSAT source; the S form rests on the CENTURY
  description only (clause 3).

**Option 2, drop the index first (not chosen).** Two smaller issues: P and S mineralisation
drop the index and keep their own factors; clause 3 waits. Measured with the
index set to 1.0 in P and S mineralisation only, nothing else patched (M).
In the audit's words, these variants "measure the index's weight in those two
rates; they are not proposed fixes". For P in particular they are not the cost
of the P issue, which also has to change the fixed 18 °C (below).

- Season flux: ×1.6-3.3 on loam, ×3.3-6.6 on sand.
- Grain, N-replete autumn-sown winter wheat (NL, from 2023-10-15, 280 days,
  200 kg N/ha): loam 403.6 → 418.6 g/m² (+3.7 %, +0.1 % to +4.5 % per seed);
  sand 220.2 → 254.2 g/m² (+15.4 %, +7.6 % to +17.2 % per seed). April maize on
  sand: +2.7 %. P stress stayed at 1.0 in every run, so the grain change is S's.
- S against its #386 calibration: the realism test asserts 5-20 kg S/ha/yr on a
  standalone ~2,400 kg/ha pool, 0.21-0.83 %/yr. On NL loam (pool ~1,704 kg/ha)
  play mineralises 0.15 %/yr with the index and 0.37 %/yr without it (M). The
  comparison is approximate: the test's sinusoid has a 12 °C mean and NL is
  cooler, and the standalone cycle has no water state.
- P differs from S: dropping the index alone leaves P mineralisation with no
  temperature response, because its own Q10 runs at a fixed 18 °C (C). The P
  issue has to fix that as well.
- Both keep their own moisture factor `max(0.3, min(1, θ/FC))`. The audit marks
  P's as uncited; its S row names no source for it (C).

Not measured under either option: later seasons, where an available-P stock
about twice as large would matter (end-of-year available P, NL, 0 N:
25.9 → 45.8 kg/ha under option 2, M), and the realism suite.

## Consequences

- **Nitrification** drops the index and the fungal:bacterial weight (#730,
  with #558 for the pH factor). The audit has no measurement of that change.
  The nearest figure (Q) is #558's variant B on `477a578`: +12 % nitrification
  and +59 % NO3 leaching on sand at 200 N, and -2.9 % grain on sand at 0 N.
  That variant also swapped in the CERES/APSIM pH factor and kept the Q10 and
  (θ/FC)², and it predates #618 and the De Bilt weather. It is an order of
  magnitude, not the cost.
- **Nitrification's wet limb.** In play the aeration factor is always 1,
  because the anaerobic microsite fraction stayed 0.0 on every day of every
  audit run (M; #619). The index's WFPS triangle is nitrification's only
  wet-side decline today. The moisture function nitrification adopts must have
  a wet limb, as DSSAT's `WF2` and APSIM's `WF` do; otherwise nitrification
  runs at full rate on saturated soil until #619 lands.
- **PR #621.** Nitrification drops the index entirely, so `activity_index_excl_ph`
  and its runtime-memory list are no longer needed. PR #621 keeps the DSSAT
  `PHFACT`. It is reworked once, against this ADR.
- **P and S** mineralisation move onto the SOM decomposition flux by C:P and
  C:S in one issue (the ruling on clause 3), which replaces the audit's separate
  P and S children. Their own temperature and moisture factors and the index
  go. The size of the change is not known until that issue measures it.
- **The microbial module** keeps the index for growth, mortality and the #628
  readout. Its uncited shapes (#69) then reach only the microbial pool, which is
  uncoupled from soil N and C (#614). Root fraction entering microbial growth
  three times folds into #614.
- **SOM** already takes each factor once and does not read the index. Its Q10,
  labelled "RothC", is not RothC's temperature function; that citation fix is a
  separate follow-up (the audit's child 8).
- **Smaller flags under clause 1:** denitrification's clay multiplier
  duplicates the aeration the O2 model computes (latent while #619 stands; to
  become a criterion of #619); P availability responds to pH in fixation
  and again at uptake (S likewise below pH 5.5); drought senescence scales by
  rooting depth on top of a Ta/Tp that already integrates root-zone TAW (small).
  N self-mineralisation (off in play) drops the index too. Apart from the #619
  criterion, each is a follow-up issue.
- **Gaps.** SOM has no pH factor (DSSAT CERES has `PHMIN` on humus), grain fill
  has no temperature factor and the root front has no soil water or temperature
  factor. The index does not fill them; each needs its own issue.
- **Realism values move.** Re-anchoring each one is Edwin's decision under
  ADR-024. The autumn winter-wheat scenarios (2023-10-15 starts in
  `tests/integration/test_realism.py`) are the audit's candidates. The audit did
  not run the suite.

## Alternatives Considered

- **A. The index owns the biology response; process rates add only the factors
  their cited model has outside it.** Rejected. No cited model has such an
  index, so "outside it" is empty and every microbial rate becomes base ×
  index. Nitrification would take uncited heterotroph curves in place of the
  DSSAT or APSIM nitrifier functions, which reverses #558's reasoning (nitrifiers
  respond to pH differently: NH3, not NH4+, is the AMO substrate). SOM would
  have to move onto the index too, shifting the ADR-015 steady state and every
  SOM-anchored realism value (not measured), or the model keeps two heterotroph
  T/W responses side by side.
- **B. Status quo plus exclusion fields:** extend PR #621's
  `activity_index_excl_ph` to exclude temperature and water as well. Rejected.
  It ends with an index that carries only priming, multiplied onto
  nitrification, P and S, which no cited model does. It is the rule above plus
  an uncited multiplier and extra runtime memory (#585).
- **C. A shared heterotroph response for all heterotrophic rates (SOM, P, S),
  once #69 cites the index's shapes; autotrophic and anaerobic rates own
  theirs.** Scientifically defensible, but CENTURY and DSSAT give P and S no
  factors of their own (they follow the C flow), so the shared response is
  SOM's `DEFAC`. C reduces to the decision above with "SOM owns the heterotroph
  response", which is how clause 3 states it.

## References

- Epic #733 and its audit (comment 7457843911, on `0a959f5b`); issue 736.
- Issues 558, 730, 386, 614, 619, 628, 69; PR #621.
- ADR-015 (SOM steady state), ADR-024 (seed panel).
- DSSAT-CSM `develop`: `SOILNI.for`, `DECRAT_C.for`, `SOMDEC_C.for`,
  `SoilOrg.for`, `Denit_Ceres.for`, `SoilPi.for`.
- ApsimX `master`: `CERESNitrificationModel.cs`,
  `CERESNitrificationWaterFactor.cs`, `CERESMineralisationTemperatureFactor.cs`.
- Coleman & Jenkinson (1996). RothC-26.3; `Rothamsted-Models/RothC_Py`.
- Rousk, Brookes & Bååth (2009). *Appl. Environ. Microbiol.*
  75:1589-1596 (as cited in `agrogame/soil/microbes/responses.py:60`).
