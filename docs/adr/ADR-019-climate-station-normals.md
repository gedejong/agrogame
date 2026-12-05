# ADR-019: Shipped climate presets carry cited station monthly normals

## Status

<!-- One of: Proposed | Accepted | Deprecated | Superseded by ADR-YYY -->
Accepted, 2026-12-01 (Edwin). Edwin ruled D1-D5 on #560 (2026-11-18) and
accepted this record on 2026-12-01, before the first leg (#586, Sahel) merges.

Amendment (f) Precipitation: Accepted, 2026-12-02 (Edwin), with Niamey
r = 0.028 (#575). Edwin ruled its D1-D4 on 2026-11-18.

Amendment (g) Daily temperature anomalies: Accepted, 2026-12-04 (Edwin)
(#579). Edwin ruled its D1 (b), D2 and D3 on 2026-11-18.

## Context

`SyntheticWeatherGenerator._generate_base` drove temperature and shortwave for
every preset from one sinusoid, `sin(2π/365·(doy − 80))`, peaking about 20 June,
with shortwave fixed at ±30%. The schema requires `annual_temp_amplitude_c ≥ 0`,
so a preset could not even invert the phase. The annual levels were uncited.

The #560 audit compared generator monthly means (seeds 42-46, 2024, extremes on)
with cited station normals. Every shipped preset fails the threshold
(|ΔTav| > 1.5 °C or |ΔSW| > 15% in a crop-season month):

| preset (normals) | worst crop-season errors | annual-level errors |
|---|---|---|
| `netherlands_temperate` (KNMI De Bilt 1991-2020) | May +4.5 °C; Sep −4.9 °C, +37% SW; Oct −6.1 °C, +105% SW | Tmin −2.3 °C; SW +41% (14.0 vs 9.96) |
| `kenya_highlands` (KMD Nyeri, WWIS) | Jun-Aug Tav +1.7 to +2.5 °C, Tmax +4.4 to +5.3 °C, SW +29%; Oct −2.9 °C, −26% SW | Tmin −2.4 °C; SW −12% |
| `sahel_arid` (DMN Niamey, WWIS) | Jun-Aug Tav +3.4 to +4.5 °C, Tmax up to +7.5 °C, SW +39 to +44%; Oct −4.6 °C | Tmin −2.4 °C; SW +10% |

The full month-by-month table is in the #560 refinement, section 2.

## Decision

**(a) Shipped presets carry cited station monthly normals** for Tmin, Tmax and
shortwave, as the optional 12-element arrays `monthly_mean_tmin_c`,
`monthly_mean_tmax_c` and `monthly_mean_shortwave_mj_m2` (#500 AC1). Both the
levels and the seasonal shape come from the station. The generator takes the
day's base value from the entry for its calendar month; scenario modifiers,
daily noise, RH, wind, rain and the extremes injector are unchanged (daily
temperature noise and the heat and frost injectors: see (g)). Each value
is cited in the YAML with source, period and access date; `annual_mean_*` must
equal the array means within 0.05 (loader check).

| preset | temperature | shortwave | leg |
|---|---|---|---|
| `sahel_arid` | DMN via WMO WWIS, Niamey (cityId 327), 1961-1990 | NASA POWER v2.10.1 `ALLSKY_SFC_SW_DWN`, 2001-2020, (13.48, 2.17) | #586 |
| `netherlands_temperate` | KNMI De Bilt (260) daily TN/TX, 1991-2020 | same file, Q | #587, shipped |
| `kenya_highlands` | KMD via WMO WWIS, Nyeri (cityId 2949), 1980-2018 (D2) | NASA POWER, (−0.437, 36.958) | #588 |

**(b) The sinusoid stays only for presets without arrays.** Once all three legs
land, no shipped preset uses it. It is kept, and guarded by a golden test pinned
to **test-local** copies of the three legacy parameter sets
(`tests/test_weather_generator.py`, tolerance 1e-12), so it cannot drift.

**(c) The maize posteriors are not refit here.** AGRO-92/102 (`flowering_gdd`
759/777, `maturity_gdd` 1830/1801, `temp_opt_c` 26.4/24.2) were fitted on the
legacy weather. They stay, guarded by the realism suite; #580 refits them.

**(d) Rulings** (Edwin, 2026-11-18). No crop parameter changes.

| # | test | old | new | leg |
|---|---|---|---|---|
| R1 | `test_winter_wheat_netherlands_spring_start` | `3.0 < lai < 8.5` on final LAI | same bound on peak LAI over the run | NL |
| R2 | `test_maize_kenya_grain_yield` | `400 < grain`, `0.30 < hi` | unchanged; the Kenya leg waits for #432 | Kenya |
| R3 | `test_rice_kenya_best` | `650 < biomass < 1100` | replaced by #495's cold-sterility assertion | Kenya |
| R4 | `test_irrigated_beats_rainfed_in_arid_sahel` | both arms sown 2024-06-01, > 1.3× | both arms sown 2024-11-01 (dry season), > 1.3× unchanged | Sahel |
| T1 | `test_step_response_includes_plant_n_nni` | `nni <= 12.0` | **declined**: stays 12.0; #578 lands before the NL leg | NL |
| T2 | `test_forecast_vs_engine.py` (3 tests) | shipped NL weather | test-local legacy NL preset; assertions unchanged | NL |
| T3 | `test_save_continuation.py` | `rel=0.02`; grain-fill milestone at day 100 | `rel=0.02` unchanged, NL leg held on #577; milestone moves to the first save day with grain fill. **Update 2026-11-18:** #577 closed by #585, so continuation is now exact (`==`) and already runs a De Bilt-normals variant. Only the milestone fixture remains for the NL leg | NL |

**NL leg rulings** (#587; Edwin, 2026-12-05, on the composed state: normals,
rain and anomalies together, seeds 42-51 per ADR-024). (f)'s N1-N4 previews
move no bound:
- **N1** holds at 1000: the April-sown winter wheat AGB median is 1342
  (seeds 42-91: 1373). The uncited 900 is withdrawn.
- **N2** holds at 1.5: max/min 1.498 (seeds 42-91: 1.472). #463 remains the
  real fix.
- **N3** holds at 350: NL maize seasonal ET median 355.3 (seeds 42-91: 361.1).
- **N4** holds: `test_pause_dynamics.py` passes unchanged.

Four assertions fail on De Bilt weather; none moves a bound:
- **D1** `test_grape_netherlands_low`: the NL grape AGB median is 71.6 against
  the cited floor of 100 (Williams 1996). The floor stays; the assertion is a
  strict xfail under ADR-024 point 5, owned by issue 728.
- **D2** `test_combined_stress_grain_loss_compounds_across_channels`: combined
  and window-only stress give the same grain at seed 44. The two window-only
  Tier-1 assertions are a strict xfail in their own test, owned by issue 729
  (heat during grain fill should lower final kernel weight); the fill-only
  assertions stay.
- **D3** three engine tests whose premise needs the legacy climate (biopore
  coupling's drainage premise, the Quick Status gauges on managed NL crops,
  save continuation's `legacy` variant) run on the test-local legacy NL
  preset, as T2 does. Save continuation also runs the shipped preset, with
  T3's grain-fill milestone at d=130 (grain fill starts on day 118).
- **D4** `test_ph_proton_budget.py::test_n_ordering`: the 0 > 100 kg N step
  fails at seeds 42, 46 and 47, because nitrification counts moisture and
  temperature twice and leaves 8-12.5 kg NH4-N unnitrified in layer 0. That
  step is a strict xfail owned by issue 730; 100 > 200 > 250 stays strict.

R4's rationale: on station normals a June sowing grows through the monsoon,
where a fertilised crop is nutrient- rather than water-limited above about
300 mm of rain (Breman & de Wit 1983, *Science* 221:1341-1347). The lift was
0.96-1.10× in June and is 10.5-23.5× in the dry season (seeds 42-46).

**Interaction with #535** (root-water uptake, approved). It moves water stress
on the same presets, Sahel and Kenya most. Whichever of #535 and a #560 leg
lands second re-measures the affected catalog and realism tables (seeds 42-46).
Realism rulings are confirmed once, after both have landed, not re-anchored
twice.

**(e) Staging.** Three PRs, Sahel → NL → Kenya (D5). The first carries the
monthly path, this ADR, the fidelity test and the docs. Gates as of
2026-11-18:
- the NL leg (#587) waits for #578 and this leg;
- the Kenya leg (#588) waits for #432 and #495.

**(f) Precipitation** (amendment, accepted 2026-12-02; #575). Rain gets the same
treatment as temperature: cited station normals, per preset, per leg.

*Problem.* The legacy generator draws an exponential amount on every day whose
monthly mean exceeds 0.01 mm. On #586's head (seeds 42-46, 1,096 days,
extremes on) that gave 230 rain days a year in the Netherlands against 132 at
De Bilt, 228 in Kenya against 93 at Nairobi, and 92 in the Sahel against 40.1
at Niamey. The heavy-rain injector added 35-50 mm storms at a fixed daily
rate whatever the month: 5× the observed rate in NL and Kenya, and storms in
the Sahel dry season.

*Model.*
- Optional `monthly_precip_mm` and `monthly_wet_days` (days ≥ 1 mm, the WMO
  threshold), 12 values each and given as a pair, plus
  `precip_occurrence_persistence` (r) and `precip_amount_gamma_shape` (k).
  Without them the generator is bit-identical to the legacy path.
- Occurrence: two-state first-order Markov chain (Richardson 1981, *Water
  Resour. Res.* 17:182-190). With π_m = wet days / days in the month,
  P(W|D) = π_m(1 − r) and P(W|W) = π_m(1 − r) + r; the stationary wet
  fraction is π_m. Default r = 0.25 reproduces Geng, Penning de Vries & Supit
  (1986, *Agric. For. Meteorol.* 36:363-376), P(W|D) = 0.75 f, as in DSSAT
  SIMMETEO (`Weather/WGEN.for`, SIMMIN).
- Amount: 1 mm + Gamma(k, (μ_m − 1)/k), with μ_m the mean wet-day depth, so
  the expected monthly total is the station total: the WGEN gamma
  (Richardson & Wright 1984, USDA-ARS ARS-8) applied to the excess over the
  1 mm WMO threshold. The shift is this model's; DSSAT's WGEN draws an
  unshifted gamma. Default k = 1 is Richardson's exponential.
- A dedicated rain stream (`random.Random(f"precip:{seed}")`); the chain runs
  continuously within one `generate()` call and starts from the stationary
  distribution. No save field: the chain state never outlives a call.
- `precip_mult` scales amounts only. Rain is not conditioned on temperature or
  radiation (Richardson's wet/dry conditioning is follow-up F-b).

*D3, gamma amounts with a fitted shape per preset.* The exponential matches the
90th-95th percentiles but under-produces heavy days. Rate per year, observed /
k = 1 / fitted k, as measured in the #575 refinement: De Bilt ≥ 35 mm
0.67 / 0.35 / 0.51 (k 0.88); Niamey ≥ 40 mm 3.3 / 2.0 / 2.65 (k 0.72); Nairobi
JKIA ≥ 50 mm 1.37 / 0.86 / 1.62 (k 0.68). On the shipped Sahel preset (seeds
42-46 × 3,653 days from 2024-01-01, r = 0.028) the fitted rate is 2.84 per
year with extremes off and was 2.62 with the heatwave's rain-zeroing; (g)
retires the zeroing, so 2.84 is the shipped rate. k is the MLE gamma
shape of (amount − 1 mm + 0.05 mm) on the daily records.

*D4, heavy-rain injector off* (`heavy_rain_probability: 0.0`) on presets with
rain normals: the fitted tail supplies heavy days near the observed rate, and
the injector would add about 100 mm (NL) and 300 mm (Kenya) to totals that
already match the station.

*Data.* Access date 2026-11-18. Rejected: NASA POWER `PRECTOTCORR` (drizzle
bias: 98 rain days a year at Niamey against 40) and GSOD Nyeri (double-counted
synoptic sums).

| preset | `monthly_precip_mm`, `monthly_wet_days` | r | k | r, k from | leg |
|---|---|---|---|---|---|
| `sahel_arid` | WMO 1991-2020 normals, Niamey Aero 61052 (NCEI accession 0253808): 554.2 mm, 40.1 days | 0.028 | 0.72 | GHCN-Daily NG000001052: k 1961-1990 June-September; r 1961-1981 May-September (below) | #575 |
| `netherlands_temperate` | KNMI De Bilt `etmgeg_260` RH, 1991-2020: 854.7 mm, 131.97 days | 0.31 | 0.88 | same record, all months | #587, shipped |
| `kenya_highlands` | totals KMD Nyeri via WWIS (2949), counts Nairobi WWIS (251) (#560 D5 a): 964 mm, 93 days | 0.30 | 0.68 | GHCN-Daily KE000063740 (JKIA), 1961-1990 | issue 588 |
| `kenya_coast_lowland` | not yet fitted (legacy rain) | — | — | — | issue 707 |

*Sahel r* (Edwin, 2026-12-02). Niamey has almost no day-to-day rain
persistence. r = 0.028 is the transition-weighted mean of the monthly
P(W|W) − P(W|D) (wet ≥ 1.0 mm), over months with ≥ 30 transitions out of a
wet day and counting only transitions between consecutive recorded days, on
GHCN-Daily NG000001052 for **1961-1981** (May-September qualify), the
near-complete part of the record. The same method over 1961-1990 gives
−0.007 (May-October; 1982-1990 is 25-60% missing), which r ≥ 0 cannot carry,
and GSOD 1991-2020 gives −0.05. The refinement's earlier 0.02 reproduced only
with missing days counted as dry. The fitting script is posted on PR #708.
Moving r from 0.02 to 0.028 leaves the Sahel rice median on seeds 42-51 at
238 g/m² and every Sahel invariant holding at every seed.

*Per-leg rulings, preview.* Rain alone moves no realism bound for the Sahel
(`test_realism.py` 57/57 on #575). Each other leg rules once on its own
re-measurement; the values below were measured on the #575 refinement
(seed 42, composed with the leg's temperatures, without → with rain) before
#535 (compensatory uptake, ADR-023) merged, so each leg re-measures them. They
are recommendations, not rulings:

| # | test | old bound | measured without → with rain | recommended |
|---|---|---|---|---|
| N1 | `test_winter_wheat_netherlands_spring_start` | `1000 < AGB` | 1279 → 987 | 900, an uncited regression guard stated as such |
| N2 | `test_net_mineralisation_settles_after_the_first_season` | `max/min < 1.5` | 1.37 → 1.70 | 1.75 as a judgement bound, citing #463 |
| N3 | `test_seasonal_actual_crop_et_within_fao56_etc` (NL) | `350 < ET` | 390 → 336 | [300, 650] from FAO-56 Kc × De Bilt Makkink EV24 |
| N4 | `test_pause_dynamics.py::test_a` | ≤ 4 interrupts | 1-2 → 3-5 | re-measure after #535 (merged); ADR-017 question if still over |
| K1 | `test_seasonal_no3_leaching_contrast_and_band` | `120 < leach < 300`, gap > 50 | 156 → 63, gap 135 → 55 | keep the sign contrasts; re-anchor the band as a guard at issue 588 |
| K2 | `test_grape_fruit_fraction_in_published_band` (Kenya) | `0.45 ≤ fruit/AGB ≤ 0.60` | 0.49 → 0.41 | run to maturity, keep the cited band |

*#575's own test changes.* Two #660 Sahel premises written on legacy drizzle
are re-premised, not loosened: the potential-canopy reset is checked by
equality with a fresh run (a ratio after a July sowing follows the season's
rain), and the Quick Status drought case sows on 1 November, when the Niamey
normals have no wet days.

**(g) Daily temperature anomalies** (amendment, accepted 2026-12-04; #579). Temperature
extremes get the same treatment: cited station statistics, per preset.

*Problem.* Daily Tmin and Tmax were the monthly normal plus iid noise of SD
1.5 °C (uncited), so spells could not emerge and the heatwave injector stood
in for them. On the shipped Sahel (seeds 42-46, 3 years) the injector added
+1.00 °C a year to Tmin, Tmax and Tav (+0.75 to +1.48 °C by month), so the
#560 AC4 fidelity check failed 36/36 (year, month) cells at 100 seeds. Its
spells averaged +9.1 °C against Niamey's +4.0 °C; it gave 25.4 days a year
above 44 °C against 0.7, and annual maxima of 51.9 °C on average (55.2 °C at
most) against the station's 43.8 °C (46.0 °C). It also zeroed rain on its
days, removing 12% of the Sahel's chain rain (531 → 468 mm/yr).

*Model* (D1 (b), Edwin 2026-11-18). Optional `monthly_sd_tmax_c`,
`monthly_sd_tmin_c`, `monthly_tmax_tmin_correlation` (12 values each) and
`tmax_lag1_autocorrelation`, `tmin_lag1_autocorrelation`, all five together
and only on monthly normals. The anomalies follow a bivariate AR(1), the WGEN
residual model (Matalas 1967, *Water Resour. Res.* 3:937-945; Richardson
1981; DSSAT-CSM `Weather/WGEN.for`, `WGENGN`), in SD units:
- x_t = ρ_x·x_{t−1} + √(1 − ρ_x²)·g_x; n_t = ρ_n·n_{t−1} + √(1 − ρ_n²)·e_n,
  with e_n = c_m·g_x + √(1 − c_m²)·g_n and
  c_m = r_m(1 − ρ_xρ_n)/√((1 − ρ_x²)(1 − ρ_n²)), clipped to ±0.99.
- Tmax = Tmax_m + offset + σ_x,m·x_t, and likewise Tmin.
- The lag-1 matrix is diagonal. WGEN's A and B are fixed 3×3 matrices over
  Tmax, Tmin and radiation; here ρ is fitted to the station, the same-day
  correlation is set per month, and radiation keeps its iid noise.
- The first day of a `generate()` call is stationary: x₀ = g_x,
  n₀ = r_m·g_x + √(1 − r_m²)·g_n.

*Streams.* g_n and g_x are the two main-stream draws the iid path already
makes (tmin's, then tmax's, divided by 1.5), so the model adds no draw on
either stream. Rain stays on its own stream (f), and precipitation, RH, wind
and shortwave are `==` to the iid path's, record for record (seeds 40-49).
The state lives for one call. The API generates each weather series
(`season_days`, 200 days) with one call (`_generated_weather`), so anomalies
persist within a series and restart, stationary, at the next; a crop
reaching maturity does not end the series (ADR-018). No save field: the
series is saved, not the state.

*Injector retirement.* The loader rejects a preset with the anomaly fields
and a non-zero `heatwave_probability` or `frost_probability`. Extremes emerge
from persistent anomalies, and the heatwave's rain-zeroing no longer runs on
those presets: Sahel rain is the chain's, and (f)'s heavy-day figure is
2.84 a year. Legacy presets keep the injectors and stay bit-identical, as
does `kenya_coast_lowland` (normals, no anomaly statistics yet).

*Data.* `sahel_arid`: GHCN-Daily NG000001052 (Niamey Aero; Menne et al.
2012, *J. Atmos. Oceanic Technol.* 29:897-910), TMAX and TMIN 1961-1981, the
years with complete Tmax and Tmin, values with a blank QFLAG only (8 Tmax
and 1 Tmin excluded), accessed 2026-12-04. SD: population SD of daily values
about the calendar-month mean (Tmax 1.79-2.98 °C, Tmin 1.61-2.86 °C);
lag-1: correlation of month-standardised anomalies on consecutive valid
days, months pooled (0.62 and 0.52); correlation: per-month Pearson of
same-day Tmax and Tmin (0.17-0.74). DSSAT SIMMETEO's
max(5.8 − 0.09·Tmax, 0.5) (`SIMMIN`, `TXDSD`) falls within 0.61 °C of the
Tmax SDs.

`netherlands_temperate` (#587): KNMI De Bilt (station 260) daily TN and TX
(`etmgeg_260`), 1991-2020, no missing values, accessed 2026-11-18 and
2026-12-04; the same record as its normals and rain, with the same method.
SD Tmax 3.27-4.61 °C, Tmin 2.78-4.54 °C; lag-1 0.75 and 0.69 (n = 10,957
pairs); same-day correlation 0.39-0.87. SIMMETEO's regression falls within
1.25 °C of the Tmax SDs (largest gap January). Over seeds 42-141 (1,096
days) the generator gives 53.9 frost nights and 27.8 days above 25 °C a year
(De Bilt 53.1 and 27.8), 9.1 nights below −5 °C (9.9) and 3.0 days above
30 °C (4.8). The fidelity test needs seeds 42-341 on this preset: worst
(year, month) error 0.53 °C at 100 seeds, 0.26 °C at 300.

*Result* (shipped Sahel, seeds 42-141, 1,096 days). Monthly means: worst
(year, month) error 0.24 °C, 0/36 cells beyond 0.4 °C (D3: the fidelity test
runs 100 seeds, tolerances unchanged). Anomaly SDs within −1.3% to +2.5% of
the arrays, lag-1 0.622 and 0.522, correlations within 0.023. Days a year
above 38 and 40 °C: 117.3 and 60.3 (Niamey 112.7 and 58.7); heat spells
(≥ 3 days above the month's 90th-percentile anomaly; Barbier et al. 2018,
*J. Climate* 31:61-80) 3.45 a year (3.83).

*Realism.* Policy (d) (ADR-024, #615) judges the Sahel cases on the 42-51
panel median; no bound moves. Sahel winter wheat reads 272.7 g/m² at seed
42 against `< 250`, but its median is 203 and it stays VEGETATIVE with zero
grain at every seed (E1). The Sahel rice floor stays at 200 g/m², labelled
an uncited regression guard; its median is 246 on seeds 42-91 (E2, Edwin).
Most of the Sahel yield lift comes from retiring the injector's warm bias,
not from the anomaly model.

*Limits, recorded.*
- The Gaussian hot tail overshoots: 5.5 days a year above 44 °C against 0.7,
  annual maxima of 45.9 °C on average and 50.0 °C at most (Niamey 43.8 and
  46.0 °C). Skewness is out of scope.
- No wet/dry conditioning. The injector coupled temperature and rain by
  accident (Sahel wet days 1.88 °C cooler in July); (g) makes them
  independent (0.03 °C), while Niamey's June-September wet days run
  1.15-1.55 °C cooler. Richardson's conditioning of the means on wet/dry
  state builds on this model and stays follow-up F-b.
- `sahel_arid` and `netherlands_temperate` (#587) carry values. Kenya
  highlands takes its with its leg (#588); `kenya_coast_lowland` has no daily
  statistics yet.

## Consequences

- Weather now has a citable meaning per preset. A fidelity test holds every
  (year, month) mean to ±0.4 °C and ±max(3%, 0.3 MJ/m²) over three years
  crossing two year seams and 29 Feb, on the shipped presets over seeds
  42-341 (g; 42-141 until #587).
- The extremes injector was biased: it added heat on top of normals that
  already contain real heatwaves (about +0.75 to +1.48 °C on Sahel monthly
  Tav). (g) retires it on presets with anomaly statistics (#579); legacy
  presets keep it until their legs land. Rain occurrence was unrealistic
  too; (f) fixes it per leg (#575).
- The corrected weather exposes latent model defects: vernalization rate
  (#576), cool-highland grain fill (#432) and pre-emergence N banking (#578).
  #578 gates the NL leg, and #432 and #495 gate the Kenya leg. A fourth,
  save/load divergence (#577), was fixed by #585 on 2026-11-18 and no longer
  gates anything.
- Catalog and realism outputs move on each leg. Each leg re-measures them for
  seeds 42-46 against the refinement; > 5% (maturity ±2 d) goes back to the
  refiner. Regression-matrix anchors move and are re-captured per leg.
- **Known matrix finding, accepted under D1.** `validate_realism_matrix.py
  --no-stress-matrix --climates sahel_arid`, seed 42, sown 2024-06-01:
  - On `sandy_subsaharan`, Sahel sorghum AGB falls from 215 to **177.5 g/m²**,
    below the matrix's diagnostic fail floor of 200. Grain goes from 97 to
    77 g/m².
  - FAIL runs go from 13 to 14.
  - The #560 refinement predicted this: the catalog sorghum on that soil falls
    from 43-110 to 23-60 g/m².
  - No realism test covers it.
  - It is re-checked after #535 (uptake) and #575 (rain occurrence) land.
- New presets (e.g. #449 Iowa) are born on this path.

## Alternatives Considered

- **Shape only** (keep preset annual means, add station anomalies). Rejected:
  the levels stay uncited, and it fails a different set of realism tests (Kenya
  winter wheat vernalizes; Sahel winter wheat exceeds 250 g/m²).
- **Nairobi for Kenya.** Rejected (D2): same realism failures as Nyeri, but 22
  rather than 5 extra matrix FAILs and 12-25 rice frost days.
- **Re-tune the sinusoid** (phase and amplitude per preset). Rejected: one
  harmonic cannot fit a bimodal highland or a monsoon climate.

## References

- Issues: #560 (refinement and rulings), #500 (monthly path), #586/#587/#588
  (legs), #575 (rain, amendment (f)), issue 707 (coast rain leg), #575-#580 (follow-ups), #531 (ADR-018, year seam), #432, #495,
  #535 (uptake), #585 (exact save continuation, closes #577).
- Allen et al. 1998 (FAO-56); Breman & de Wit 1983; Matalas 1967;
  Menne et al. 2012; Barbier et al. 2018; Richardson 1981;
  Richardson & Wright 1984; Geng, Penning de Vries & Supit 1986; Wilks &
  Wilby 1999, *Prog. Phys. Geogr.* 23:329-357 (first-order chain limits); Samejima et al. 2020,
  *Plant Prod. Sci.* 23:297-305 (central-Kenya cool season May-September).
