---
module: agrogame.weather
doc_type: module
references:
  - "FAO-56 (Allen et al. 1998) — reference ET drivers (tmin, tmax, rh, wind, rs)"
  - "Richardson 1981 — stochastic weather generation; Markov-chain rain occurrence"
  - "Richardson & Wright 1984 (USDA-ARS ARS-8) — WGEN gamma rain amounts"
  - "Geng, Penning de Vries & Supit 1986 — P(W|D) = 0.75 f"
  - "WMO 1991-2020 climate normals — Niamey Aero 61052 rain totals and wet days"
  - "WMO World Weather Information Service — DMN Niamey station normals, 1961-1990"
  - "NASA POWER Climatology API v2.10.1 — ALLSKY_SFC_SW_DWN, 2001-2020"
key_classes: [WeatherRecord, WeatherSeries, ClimatePreset, ClimateLibrary, SyntheticWeatherGenerator]
key_events: []
primary_tests:
  - tests/test_weather_generator.py
  - tests/test_weather_ingestion.py
  - tests/test_weather_interpolation.py
related_adrs: [ADR-002, ADR-006, ADR-019]
---

# Weather System

## Data Sources

### File Loading
Load historical weather from CSV or JSON via `load_weather(path)`. Required
columns: `date`, `tmin_c`, `tmax_c`. Optional: `rh_pct`, `wind_m_s`,
`rs_mj_m2`, `rn_mj_m2`, `albedo`, `precip_mm`. Results are cached for
repeated access.

### NASA POWER
`load_weather_auto(lat, lon, start, end)` fetches daily data from the
NASA POWER API (no API key required). Parameters: T2M_MAX, T2M_MIN,
RH2M, WS10M, ALLSKY_SFC_SW_DWN, PRECTOTCORR.

### Synthetic Generation
`SyntheticWeatherGenerator(preset, seed)` produces `WeatherSeries` from
a `ClimatePreset`. Scenarios: `normal`, `drought`, `wet`, `hot`, `cold`.

### OpenWeather (planned)
Integration with the OpenWeather API is planned for a follow-up PR.

## Climate Presets

YAML presets in `data/climate/presets.yaml` define regional baselines:

| Preset | Location | Mean Tmax | Precip | Seasonal shape |
|--------|----------|-----------|--------|----------------|
| `netherlands_temperate` | 52°N, 5.5°E | 14.55°C | 2.34 mm/d (rain normals) | station monthly normals |
| `kenya_highlands` | 0.4°S, 36.9°E | 24°C | 3.5 mm/d | legacy sinusoid (moves in #588) |
| `sahel_arid` | 14°N, 2°E | 36.19°C | 1.52 mm/d (rain normals) | station monthly normals |
| `kenya_coast_lowland` | 3.2°S, 40.1°E | 29.6°C | 2.9 mm/d (legacy rain; issue 707) | station monthly normals |

Load with `load_climate_presets()`.

### Monthly normals (ADR-019)

A preset may carry 12-element arrays `monthly_mean_tmin_c`,
`monthly_mean_tmax_c` and `monthly_mean_shortwave_mj_m2` (Jan→Dec). The
generator then takes each day's base Tmin, Tmax and shortwave from its calendar
month's entry and adds the usual scenario offsets and daily noise. The lookup
keys on the month alone, so multi-year series have no seam at New Year or
29 February. Without the arrays the legacy formula applies: one sinusoid
`sin(2π/365·(doy − 80))`, peaking about 20 June for every preset, with
shortwave fixed at ±30%. That shape inverted the Kenya highland seasons and put
the Sahel's heat in its monsoon (#560).

Shipped presets move onto cited station normals, one per PR (ADR-019):

- `sahel_arid`: Tmin/Tmax from the Direction de la Météorologie Nationale du
  Niger via WMO WWIS, Niamey, 1961-1990; shortwave from NASA POWER v2.10.1
  (`ALLSKY_SFC_SW_DWN`, 2001-2020) at the station point.
- `netherlands_temperate` (#587): KNMI De Bilt (station 260) daily TN, TX
  and Q, 1991-2020 (`etmgeg_260`).
- `kenya_highlands` (#588): KMD via WMO WWIS, Nyeri, 1980-2018; NASA POWER
  shortwave.
- `kenya_coast_lowland` (#500), born on this path: Tmin, Tmax and rainfall
  from the Kenya Meteorological Department via WMO WWIS, Malindi; shortwave,
  RH and wind from NASA POWER v2.10.1 (2001-2025) at the station point. It is
  the catalog's rice site: FAO's Kenya crop calendar sows rice in AEZ L3 on
  1-30 April, so the engine's 1 April start falls inside a real window. The
  rice is rain-fed and aerobic; the engine has no paddy (ponding) model.

The loader checks that Tmin and Tmax arrays come together, that Tmin < Tmax in
every month, and that each array's mean equals its `annual_mean_*` field within
0.05. `annual_temp_amplitude_c` is informational once the arrays are present.
On `sahel_arid` and `netherlands_temperate` the heat and frost injectors are
retired (below). The injector biased the Sahel's monthly means by about
+1 °C (#579). The fidelity test in `tests/test_weather_generator.py` runs the
shipped presets over seeds 42-341: De Bilt's persistent anomalies need 300
seeds to bring the worst (year, month) error under 0.4 °C (0.26 °C; 0.53 °C
at 100 seeds; #587).

### Daily temperature anomalies (ADR-019 (g), #579)

Without anomaly statistics, daily Tmin and Tmax are the base plus iid noise of
SD 1.5 °C, so a hot spell can only come from the heatwave injector. A preset
on monthly normals may instead carry `monthly_sd_tmax_c`, `monthly_sd_tmin_c`,
`monthly_tmax_tmin_correlation` (12 values each) and
`tmax_lag1_autocorrelation`, `tmin_lag1_autocorrelation` (scalars), all five
together. The anomalies then follow a bivariate AR(1), the WGEN residual model
(Matalas 1967; Richardson 1981; DSSAT-CSM `Weather/WGEN.for`, `WGENGN`):

- x_t = ρ_x·x_{t−1} + √(1 − ρ_x²)·g_x and
  n_t = ρ_n·n_{t−1} + √(1 − ρ_n²)·e_n, in SD units;
  Tmax = Tmax_m + offset + σ_x,m·x_t, and likewise Tmin.
- The lag-1 matrix is diagonal; the same-day correlation r_m is set per month
  through the innovation e_n = c_m·g_x + √(1 − c_m²)·g_n, with
  c_m = r_m(1 − ρ_xρ_n)/√((1 − ρ_x²)(1 − ρ_n²)).
- g_x and g_n are the two main-stream draws the iid path already makes, in
  the same order, so no draw is added on either stream: rain, RH, wind and
  shortwave are unchanged draw for draw.
- The state lives for one `generate()` call, which starts from the stationary
  distribution. The API generates each weather series (200 days) with one
  call, so anomalies persist within a series and restart at the next; crop
  maturity does not end a series (ADR-018). No save field.
- The loader rejects a preset that carries the fields with a non-zero
  `heatwave_probability` or `frost_probability`: hot and cold spells now
  emerge from persistent anomalies, with no injection.

`sahel_arid` carries values from GHCN-Daily NG000001052 (Niamey Aero,
1961-1981, values with a blank quality flag): monthly SDs 1.6-3.0 °C, lag-1
0.62 (Tmax) and 0.52 (Tmin). Over seeds 42-141 the generator gives 117 days a
year above 38 °C and 60 above 40 °C (Niamey 112.7 and 58.7), 3.45 heat spells
a year (3.83), and an annual maximum of 45.9 °C on average (43.8). The
Gaussian tail still overshoots above 44 °C: 5.5 days a year against 0.7, with
a 100-seed maximum of 50.0 °C against the station's 46.0 °C.

`netherlands_temperate` carries values from the same KNMI De Bilt record as
its normals (`etmgeg_260`, 1991-2020; #587): monthly SDs 2.8-4.6 °C, lag-1
0.75 (Tmax) and 0.69 (Tmin), same-day correlations 0.39-0.87. Over seeds
42-141 (1,096 days from 2024-01-01) the generator gives 53.9 frost nights
(Tmin < 0 °C) and 27.8 days above 25 °C a year (De Bilt 53.1 and 27.8). The
Gaussian tails fall short at the far ends: 9.1 nights below −5 °C (9.9) and
3.0 days above 30 °C (4.8).

The other presets have no anomaly statistics yet and keep the iid noise (and,
on the legacy presets, the injectors).

### Rain normals (ADR-019 (f), #575)

Without rain normals the generator draws an exponential amount on every day
whose monthly mean exceeds 0.01 mm, so it rains on nearly every day of a wet
month (230 rain days a year in the Netherlands, against 132 at De Bilt). A
preset may instead carry `monthly_precip_mm` and `monthly_wet_days` (days
≥ 1 mm), 12 values each, plus a persistence r and a gamma shape k:

- **Occurrence.** A two-state first-order Markov chain (Richardson 1981).
  With π the month's wet-day fraction (`monthly_wet_days` / days in that
  month), P(W|D) = π(1 − r) and P(W|W) = π(1 − r) + r. Its stationary wet
  fraction is π, so the expected rain-day count is the station's. r defaults
  to 0.25, the relation of Geng, Penning de Vries & Supit (1986) that DSSAT's
  SIMMETEO uses.
- **Amount.** On a wet day, 1 mm + Gamma(k, (μ − 1)/k), with μ the station's
  mean wet-day depth, so the expected monthly total is the station's: the
  WGEN gamma (Richardson & Wright 1984) applied to the excess over the 1 mm
  WMO threshold. The 1 mm shift is this model's; DSSAT's WGEN draws an
  unshifted gamma. k defaults to 1, Richardson's exponential.
- **Streams and seams.** The chain draws from a dedicated random stream, so
  which days are wet, and their base amounts, do not depend on the
  temperature, radiation, scenario or extremes draws. The scenario's
  `precip_mult` scales each amount afterwards (occurrence is unchanged). The
  heatwave injector, which set rain to zero on its days and so removed about
  12% of the Sahel's chain rain, is retired on presets with temperature
  anomaly statistics (#579); `sahel_arid`'s rain is the chain's alone. The
  AR(1) temperature anomalies use only main-stream draws, so they leave the
  rain stream untouched. The chain runs across month ends and New Year within one
  `generate()` call and starts each call from the stationary distribution;
  no chain state is saved.
- **Heavy rain.** The heavy-rain injector fired at a fixed daily rate in
  every month, including the Sahel dry season. Presets on rain normals set
  `heavy_rain_probability: 0.0`; the fitted gamma tail supplies heavy days
  near the observed rate.
- **Not conditioned.** The chain is not conditioned on temperature or
  radiation, and since #579 the Sahel series are not coupled either. The
  retired heatwave coupled them by accident, because a heatwave day was hot,
  bright and rain-free: Sahel rain days ran 1.88 °C cooler in Tmax than dry
  days in July and 1.38 °C in August. With the anomalies the gaps are
  0.03 and −0.10 °C (seeds 42-46, 3,653 days from 2024-01-01). Niamey's own
  wet days (≥ 1 mm) run 1.15-1.55 °C cooler in June-September (GHCN-Daily,
  1961-1981), so the injector's coupling had roughly the observed size by
  accident. Restoring it on purpose is Richardson's wet/dry conditioning of
  the temperature means, follow-up F-b, which builds on the anomaly model.

| preset | rain | source |
|---|---|---|
| `sahel_arid` | normals, r 0.028, k 0.72 | WMO 1991-2020 normals, Niamey Aero (61052); k fitted on GHCN-Daily NG000001052, 1961-1990 (June-September), r on 1961-1981 (ADR-019 (f)) |
| `netherlands_temperate` | normals, r 0.31, k 0.88 | KNMI De Bilt (260) daily RH, 1991-2020: 854.7 mm, 131.97 days ≥ 1 mm; r and k fitted on the same record (ADR-019 (f)) |
| `kenya_highlands` | legacy exponential | moves with issue 588 |
| `kenya_coast_lowland` | legacy exponential | moves with issue 707 |

The legacy presets (`kenya_highlands`, and `kenya_coast_lowland`'s legacy rain)
still rain on most days of a wet month until their leg lands. On
`netherlands_temperate` the generator gives 858 mm and 132.7 rain days a year
(seeds 42-141; De Bilt 855 and 132.0) and 0.53 days a year ≥ 35 mm (0.67). Dry spells: the Sahel generator gives 1.58 dry spells of ≥ 10 days per
June-September season against 1.06 observed (Niamey 1961-1990, a wetter
period: 44 against 40 rain days a year), so moderate spells are, if anything,
slightly too frequent. That sits alongside a known limit of first-order
chains, which make the season's *longest* spell too short (Wilks & Wilby 1999;
NL 15.4 against 20.4 days): the two concern different parts of the
spell-length distribution.

## Derived Variables

### Photoperiod
Daylength from latitude and day-of-year (Spencer 1971):

$$\delta = 0.4093 \sin\!\left(\frac{2\pi}{365} \cdot \text{DOY} - 1.405\right)$$

$$\omega_s = \arccos\!\left(-\tan\phi \cdot \tan\delta\right)$$

$$N = \frac{24}{\pi} \omega_s$$

Clamped to [0, 24] h for polar regions. Used by `PhenologyRuntime` to
replace the previously hardcoded 12 h value.

### VPD
Vapor pressure deficit via Tetens/FAO-56 saturation curve.

### Net Radiation
Derived from shortwave when missing: $R_n = R_s (1 - \alpha)$.

## Interpolation

`interpolate_weather_series(series)` fills gaps:
- Continuous fields: linear interpolation between neighbors
- Precipitation: filled with 0.0
- Albedo: filled with 0.23 (FAO-56 default)

## Extreme Weather Events

On presets with temperature anomaly statistics (`sahel_arid`,
`netherlands_temperate`), temperature
extremes emerge from the persistent AR(1) anomalies: there is no heat or frost
injection, and the loader rejects a non-zero `heatwave_probability` or
`frost_probability` there (#579). Heavy rain on presets with rain normals
comes from the chain's fitted gamma tail (#575). The legacy presets keep the
probabilistic injectors:
- **Heatwave**: 3-7 day burst, temperature + intensity, RH −15%, shortwave
  +20%, no rain
- **Frost**: 1-3 days, tmin shifted by the frost intensity
- **Heavy rain**: single day, precipitation set to intensity, RH 95%

Probabilities and intensities are configured per climate preset. The
heavy-rain injector is off on presets with rain normals.

## Caching

- `load_weather`: `lru_cache(16)` on file path
- `load_climate_presets`: `lru_cache(4)` on file path
- `saturation_vapor_pressure_kpa`: `lru_cache(512)`
- `photoperiod_h`: `lru_cache(512)`
