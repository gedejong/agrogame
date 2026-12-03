# ADR-024: Realism assertions are judged on a fixed seed panel

## Status

Accepted on merge of the #615 PR. Edwin chose policy (d) on 2026-11-18 and
ruled D1 (two strict xfails for issue 576) and D2 (the panel runs as a second
step of the required `test` job) on 2026-12-03.

## Context

`tests/integration/test_realism.py` ran every weather-driven scenario on one
synthetic weather year, seed 42, and most of its bounds were re-derived at that
seed. One stochastic year is one draw from the climate, not the climate:

- On `477a578` only 2 of seeds 42-61 passed the whole module; over seeds
  42-141, 22 assertion sites failed somewhere. Seed 42 was not an outlier on
  any of them; the suite was green at 42 because its bounds had been fitted
  there.
- "Every seed passes" degrades as seeds are added (8 failing sites at 5 seeds,
  10 at 10, 15 at 20, 22 at 100): a per-seed band has to cover the tails, so it
  loses regression power with every seed.
- On `948173a` (the 2026-12-03 re-refinement, 139 weather-driven sites in 44
  tests) only the two winter-wheat phenology assertions owned by issue 576
  fail when invariants are held at every seed of 42-51 and magnitudes on the
  median of that panel.

Crop-model ensembles are judged on their median rather than on any one member
(Asseng et al. 2013, *Nature Climate Change* 3:827-832); a panel of weather
years plays the same role for one model.

## Decision

1. **Panel.** Every weather-driven realism test runs at the seeds of
   `DEFAULT_REALISM_PANEL = 42..51`. `AGROGAME_REALISM_PANEL` overrides it for
   local investigation (`42,44` or an inclusive `42-91`); CI never sets it.
   Every helper takes `seed` as a keyword-only argument without a default.
2. **Two tiers.** Every assertion declares one:
   - **Tier 1, invariants** (`_each_seed`): physical or structural claims no
     weather year may break: no negative pools, mass balance, a stage
     reached, reset behaviour, sign of a management or stress response.
     They hold at every panel seed.
   - **Tier 2, magnitudes** (`_median_in`): literature bands on biomass,
     grain, HI, fluxes and ratios, plus comparisons that rest on a
     climatological premise (irrigated > rainfed in the Sahel, sorghum >
     maize). They are judged on `statistics.median` of the per-seed value
     against the unchanged bound and operators.
3. **Median rule.** A band `lo < x < hi` becomes `lo < median(x) < hi`. Two
   runs compared as `a > k·b` become `median(a / b) > k` (k = 1 for a bare
   comparison), with a zero denominator contributing `inf` (or 0) rather
   than raising; `a - b > c` becomes `median(a - b) > c`; `|a - b| < k·b`
   becomes `median(|a - b| / b) < k`.
4. **Messages.** A Tier-1 failure names every failing seed with its value and
   lists every seed; a Tier-2 failure prints the median, the bound and every
   seed's value.
5. **Assertions owned by another issue.** An assertion that fails this policy
   on `main` and is owned by an open issue is isolated in its own test and
   marked `xfail(condition=REALISM_PANEL == DEFAULT_REALISM_PANEL,
   strict=True, raises=AssertionError)` with a reason that links the issue
   and lists the failing seeds. Strictness forces the owning PR to remove
   the marker. There is no skip, no widened bound and no Tier-2 demotion.
   At acceptance there are exactly two, both issue 576's.
6. **Run once.** Identical helper calls are simulated once per process
   (`_run_once`, keyed by the helper and its bound arguments); helpers
   return immutable values.
7. **CI.** The `test` job's coverage step skips the module
   (`--ignore=tests/integration/test_realism.py`); a following step in the
   same required job runs it with `-n 4 --no-cov` and without `--maxfail`.

## Consequences

- Calibration rulings and re-anchoring are argued on panel medians and
  per-seed tables, not on seed 42. A comment that states a current figure
  carries the panel median with its commit.
- Changing the panel (its seeds or its size) is an amendment to this ADR.
- Every new realism assertion declares its tier.
- A deterministic panel keeps CI reproducible, but 42-51 is a favourable
  Sahel draw. On `948173a` four Tier-2 bounds pass on 42-51 while sitting
  on or past the 50-seed median: Sahel rice AGB > 200, Sahel maize
  viability > 600 and the maize max/min < 2.0 band (owner: issue 579), and
  Kenya highland rice AGB < 1100 (no literature anchor yet). Sahel maize HI
  > 0.20 is a fifth, milder case. A change to Sahel weather or crops can
  tip them; read such a failure as a median on the line, not a regression.
- The module costs about ten times its single-seed CPU (67 helper calls per
  seed, 50 of them distinct). Under `-n 4` it takes under a minute locally. Local
  `make test` and the manual coverage hook still run it serially with
  coverage, a few minutes longer than before.
- A regression confined to one weather year no longer fails a Tier-2
  assertion; it must move the median. Tier 1 keeps every-seed strictness
  where a single counter-example is a defect.

## Alternatives Considered

- **(a) Keep seed 42.** Green by construction; it tests one draw and hides
  22 sites that fail elsewhere.
- **(b) Every seed passes every bound.** Requires widening bands to cover the
  tails, which weakens them with each added seed.
- **(c) Per-seed xfail lists for issue 576.** Stricter, but the seed lists
  churn whenever NL or Kenya weather moves.
- **A separate `realism-panel` CI job.** Faster wall-clock, but it would not
  gate merges until added to the `sanity-required-checks` ruleset.

## References

- Issue 615 and its refinements (2026-11-18, 2026-12-03); issue 576
  (vernalisation); issue 579 (Sahel calibration).
- Asseng, S. et al. (2013). Uncertainty in simulating wheat yields under
  climate change. *Nature Climate Change* 3:827-832.
