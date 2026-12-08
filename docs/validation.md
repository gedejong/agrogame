### Validation metrics and benchmarks

We validate simulations against benchmark scenarios using:

- R² (Pearson r²), RMSE, MAE, MBE
- NSE (Nash–Sutcliffe), Willmott d, coverage within tolerance
- Phenology timing error (days)
- Taylor diagram statistics: correlation, standard deviation ratio, centred RMSD

Targets (typical):
- Yield within 10% of benchmark
- Phenology within 5 days to flowering/maturity windows
- Biomass time-series quality: R² > 0.9, NSE > 0.8

How to run:
```bash
poetry run pytest -k benchmarks -q --no-cov
# Compare an observed and a simulated CSV series that share a key column
# (no script writes the simulated file; supply your own)
poetry run python scripts/compare_series.py --obs tests/data/observed_biomass.csv --sim path/to/simulated.csv --key date --obs-col biomass --sim-col biomass
# Run DSSAT/APSIM trajectory benchmark and GYGA yield comparison
poetry run python scripts/benchmark_trajectories.py --outdir out/benchmarks
```

---

## DSSAT/APSIM trajectory benchmark (#90)

!!! note "Results from before ADR-014"
    The tables in this section were produced in March 2026 (#90), before
    [ADR-014](adr/ADR-014-radiation-convention.md) (August 2026) changed the
    radiation convention and recalibrated the crops. They do not describe the
    current presets; the [realism matrix sweep](#realism-matrix-sweep) below
    grades the current ones.

We compare AgroGame daily trajectories against DSSAT CERES-Maize literature-derived
reference curves for maize across three climates. Reference trajectories use
logistic biomass accumulation and beta-function LAI curves calibrated to published
DSSAT/APSIM outputs (Jones et al. 2003; Keating et al. 2003).

### Taylor diagram results

Taylor diagrams (Taylor 2001) summarize correlation, standard deviation ratio, and
centred RMSD on a single polar plot. The reference point sits at (r=1.0, ratio=1.0).

| Scenario            | Variable              |     r | std ratio | CRMSD |
|---------------------|-----------------------|------:|----------:|------:|
| maize_netherlands   | lai                   | 0.730 |     0.870 | 0.698 |
| maize_netherlands   | biomass_g_m2          | 0.963 |     0.637 | 0.422 |
| maize_netherlands   | cumulative_et_mm      | 0.995 |     1.359 | 0.377 |
| maize_kenya         | lai                   | 0.874 |     1.102 | 0.537 |
| maize_kenya         | biomass_g_m2          | 0.984 |     1.044 | 0.188 |
| maize_kenya         | cumulative_et_mm      | 0.997 |     1.180 | 0.196 |
| maize_sahel         | lai                   | 0.405 |     0.807 | 0.999 |
| maize_sahel         | biomass_g_m2          | 0.974 |     1.157 | 0.290 |
| maize_sahel         | cumulative_et_mm      | 0.990 |     1.788 | 0.811 |

**Key findings:**

- **Biomass** trajectories correlate strongly with DSSAT references (r > 0.96) across
  all three climates, confirming the logistic accumulation pattern is well captured.
- **LAI** shows good correlation in Kenya (r = 0.87) and Netherlands (r = 0.73) but
  weaker in Sahel (r = 0.40), likely due to water-stress timing differences.
- **Cumulative ET** tracks well (r > 0.99) but our model slightly overestimates
  ET in arid conditions (std ratio 1.79 for Sahel). **Caveat:** both simulated
  and reference ET use LAI-based proxies (Beer-Lambert extinction), so high
  correlation reflects consistent methodology rather than independent validation.
  True ET validation requires eddy-covariance or lysimeter observations.
- **Soil moisture** correlation is low across all scenarios (r = 0.15-0.56) because
  our synthetic weather generator produces different rainfall timing than the
  deterministic reference curves. This is expected and not a model deficiency.

### Timing discrepancies

Peak timing comparison between DSSAT reference and AgroGame simulation:

| Scenario            | Variable     | Ref peak | Sim peak | Offset       |
|---------------------|--------------|----------|----------|--------------|
| maize_netherlands   | lai          | day 80   | day 68   | -12d (early) |
| maize_netherlands   | biomass_g_m2 | day 149  | day 149  | 0d (match)   |
| maize_kenya         | lai          | day 70   | day 89   | +19d (late)  |
| maize_kenya         | biomass_g_m2 | day 149  | day 149  | 0d (match)   |
| maize_sahel         | lai          | day 65   | day 27   | -38d (early) |
| maize_sahel         | biomass_g_m2 | day 147  | day 144  | -3d (match)  |

**Interpretation:**

- **Netherlands**: LAI peaks ~12 days early. Our canopy module reaches peak LAI
  before the reference, possibly due to faster initial leaf expansion under
  temperate conditions. Calibrate `sla_m2_per_g` or `leaf_fraction_vegetative`.
- **Kenya**: LAI peaks ~19 days late. The tropical highlands simulation delays
  canopy closure. Investigate `flowering_gdd` alignment with Kenya climate.
- **Sahel**: LAI peaks ~38 days early. This is the largest discrepancy. Water
  stress triggers early senescence in our model before the reference's peak.
  The `ritchie_coef` and `senescence_rate_per_day` parameters (identified as
  influential in the #89 sensitivity analysis) are calibration targets.
- **Biomass** peak timing matches well across all climates (0-3 days offset).

### GYGA yield comparison

Simulated grain yields (actual `grain_biomass_g_m2` from simulation, not
post-hoc `biomass * HI`) compared to Global Yield Gap Atlas water-limited
potentials (source: yieldgap.org):

| Scenario            | Crop  | Sim (t/ha) | GYGA (t/ha) | Ratio | Status       |
|---------------------|-------|------------|-------------|-------|--------------|
| maize_netherlands   | maize |       3.34 |        11.0 |  0.30 | within range |
| maize_kenya         | maize |       5.26 |         7.0 |  0.75 | within range |
| maize_sahel         | maize |       2.68 |         3.0 |  0.89 | within range |

**Interpretation:**

- **Netherlands**: Simulated yield (3.3 t/ha) is well below GYGA potential
  (11 t/ha). GYGA reports *potential* yield under optimal management, while
  our simulation uses default fertility. The ratio 0.30 indicates significant
  room for yield improvement through better N/P management.
- **Kenya**: 5.3 t/ha vs 7.0 t/ha GYGA potential (ratio 0.75). Reasonable
  for a rainfed simulation without optimised management. Within expected range.
- **Sahel**: 2.7 t/ha vs 3.0 t/ha GYGA rainfed potential (ratio 0.89).
  Close to GYGA water-limited yield, suggesting the water stress module
  is appropriately limiting production in arid conditions.

### Calibration priorities

The calibration priorities from the sensitivity analysis are in
[Sensitivity](sensitivity.md#calibration-priority). The timing offsets and the
arid-climate ET overestimate above were this benchmark's input to the
calibration that followed ([Calibration](calibration.md)).

### References

- Taylor, K.E. (2001) Summarizing multiple aspects of model performance in a
  single diagram. J. Geophys. Res., 106(D7):7183-7192.
- Jones, J.W. et al. (2003) The DSSAT Cropping System Model.
  European Journal of Agronomy, 18:235-265.
- Keating, B.A. et al. (2003) An overview of APSIM. European Journal of
  Agronomy, 18:267-288.
- Global Yield Gap Atlas, https://yieldgap.org.

---

## Realism matrix sweep

`scripts/validate_realism_matrix.py` runs the engine outside the game for
every crop × soil combination on three of the four climate presets
(7 crops × 9 soils × 3 climates = 189 normal-weather seasons) plus drought, wet and hot weather
scenarios on a stress subset (3 crops × 3 soils × 3 climates × 3 scenarios
= 81 seasons): 270 seasons in about half a minute. Each season is graded
against literature bands on its season scalars (biomass, grain, harvest
index, ET partitioning, nitrogen and sulfur ledgers, redox and micronutrient
stress days, water and mineral-N mass balances) and the whole set against
ordering and contrast expectations between soils and climates (sand drains
more than clay, the Sahel yields less than the Kenyan highlands, and so on).

```bash
poetry run python scripts/validate_realism_matrix.py --plots        # full sweep
poetry run python scripts/validate_realism_matrix.py --list         # print the run specs
poetry run python scripts/validate_realism_matrix.py --crops maize --soils loam_temperate --tag quick
```

Output goes to `out/validation/<tag>/`, with `out/validation/latest` pointing
at the newest sweep. `out/` is not tracked; the verdict of a sweep belongs in
the pull request it supports.

| File | Content |
|------|---------|
| `report.md` | grade counts, per-check FAIL/WARN tables, allowed-by-design table, growth-limitation table, group findings, notes |
| `runs.csv` | one row per season with every scalar |
| `findings.csv` | one row per out-of-band check |
| `daily/*.csv` | daily traces for FAIL and ERROR seasons (`--daily` writes them for every season) |
| `plots/*.png` | trajectory and diagnostic plots (`--plots`, needs matplotlib) |

Grades are `ERROR` (the season raised), `FAIL` and `WARN` (a scalar outside
its band), `PASS`, and `EXPECTED` for crop × climate pairs that are not
grown there, where poor growth is the right answer. A check with a `known`
label documents a model limitation that is understood and tracked; the
report lists those separately from new findings. An `info` check never
grades its run: it records a value the sweep wants to see without judging
it. When an informational check carries a source, the source says why an
out-of-band value is intended, and the report lists the affected runs under
"Allowed by design". Examples are Fe deficiency on the calcareous
`sandy_arid` preset (lime-induced chlorosis) and Zn deficiency on the two
low-SOM sands, where the DTPA-Zn range of Sahelian and arid sands sits below
the critical level.

Loam-temperate seasons also carry regression anchors: the value from the
last accepted sweep with a ±1 % band. They make unintended drift visible and
do not encode literature. After an intentional engine change, re-run the
sweep, confirm that the movement is the one the change predicts, and re-set
the anchors in the `_anchor(...)` table to the new values in the same pull
request.

### Accepted Sahel leaching tolerance (2026-09-13)

The project owner approved raising the normal-weather, mineral-soil Sahel
**MEDIUM drainage** nitrate-leaching failure ceiling from 60 to **65 kg N/ha**
after the merged nitrogen/sulfur/SOM corrections produced 62.3 kg N/ha in the
loam sweep. The warning ceiling stays at **15 kg N/ha**: this case is still
reported as WARN, not silently graded as normal. Values above 65 still fail;
LIGHT and HEAVY drainage classes and all other climates are unchanged.

This is an accepted model-validation tolerance, not a new empirical estimate
from Di & Cameron (2002). No simulation parameters or outputs changed.
