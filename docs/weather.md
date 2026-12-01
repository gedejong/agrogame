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
| `netherlands_temperate` | 52°N, 5.5°E | 14°C | 2.3 mm/d | legacy sinusoid (moves in #587) |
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
- `netherlands_temperate` (#587): KNMI De Bilt daily TN, TX and Q, 1991-2020.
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
The extremes injector still runs on top of the normals and biases them warm
(#579); the fidelity test in `tests/test_weather_generator.py` disables it.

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
  temperature, radiation, scenario or extremes draws. Two things act on the
  chain's output afterwards: the scenario's `precip_mult` scales each amount
  (occurrence is unchanged), and the heatwave injector sets rain to zero on
  its days. The chain runs across month ends and New Year within one
  `generate()` call and starts each call from the stationary distribution;
  no chain state is saved.
- **Heavy rain.** The heavy-rain injector fired at a fixed daily rate in
  every month, including the Sahel dry season. Presets on rain normals set
  `heavy_rain_probability: 0.0`; the fitted gamma tail supplies heavy days
  near the observed rate.
- **Not conditioned, but coupled by the heatwave.** The chain is not
  conditioned on temperature or radiation; Richardson's wet/dry conditioning
  is a follow-up (F-b). The shipped series are still coupled, because a
  heatwave day is hot, bright and rain-free. On `sahel_arid` (seeds 42-46,
  3,653 days from 2024-01-01), rain days are 1.70 °C cooler in Tmax and
  0.86 MJ/m² darker than dry days in July, and 1.56 °C and 0.77 MJ/m² in
  August. With the heatwave off the gaps are +0.06/−0.08 °C and
  −0.07/−0.12 MJ/m². The coupling's size and sign come from the injector,
  not from station data (#579).

| preset | rain | source |
|---|---|---|
| `sahel_arid` | normals, r 0.02, k 0.72 | WMO 1991-2020 normals, Niamey Aero (61052); k fitted on GHCN-Daily NG000001052, 1961-1990; r near zero on the same record (see the preset comment) |
| `netherlands_temperate` | legacy exponential | moves with issue 587 (KNMI De Bilt) |
| `kenya_highlands` | legacy exponential | moves with issue 588 |
| `kenya_coast_lowland` | legacy exponential | moves with issue 707 |

The legacy presets still rain on most days of a wet month until their leg
lands. Dry spells: the Sahel generator gives 1.52 dry spells of ≥ 10 days per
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

The synthetic generator injects probabilistic extremes:
- **Heatwave**: 3-7 day burst, temperature + intensity, no rain
- **Frost**: 1-3 days, tmin set to frost intensity
- **Heavy rain**: single day, precipitation set to intensity, RH 95%

Probabilities and intensities are configured per climate preset. The heatwave
zeroes rain on its days, which removes about 10% of the Sahel's chain rain
(#579). The heavy-rain injector is off on presets with rain normals.

## Caching

- `load_weather`: `lru_cache(16)` on file path
- `load_climate_presets`: `lru_cache(4)` on file path
- `saturation_vapor_pressure_kpa`: `lru_cache(512)`
- `photoperiod_h`: `lru_cache(512)`
