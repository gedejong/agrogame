"""Test-local copies of the legacy climate presets (#500, #560, #587).

The three parameter sets in main 6e7919e's ``data/climate/presets.yaml``. Main
72582c6's ``netherlands_temperate`` is identical to its copy here. The shipped
presets move onto station normals one leg at a time (ADR-019), so these
literals keep the legacy sinusoid path guarded (the golden test in
``test_weather_generator.py``) and give the tests whose premise needs the
legacy weather a fixed climate to run on (T2 and D3 of #587).
"""

from __future__ import annotations

from agrogame.weather.presets import ClimatePreset

LEGACY_PRESETS: dict[str, ClimatePreset] = {
    "netherlands_temperate": ClimatePreset(
        name="Netherlands - Temperate Maritime",
        latitude_deg=52.0,
        longitude_deg=5.5,
        annual_mean_tmin_c=4.0,
        annual_mean_tmax_c=14.0,
        annual_temp_amplitude_c=10.0,
        annual_mean_precip_mm_day=2.3,
        annual_mean_rh_pct=82.0,
        annual_mean_wind_m_s=4.5,
        annual_mean_shortwave_mj_m2=14.0,
        rainfall_monthly_weights=[
            0.9,
            0.7,
            0.8,
            0.8,
            0.9,
            1.0,
            1.1,
            1.0,
            1.1,
            1.3,
            1.2,
            1.0,
        ],
        heatwave_probability=0.005,
        frost_probability=0.02,
        heavy_rain_probability=0.01,
        heatwave_intensity_c=8.0,
        frost_intensity_c=-5.0,
        heavy_rain_intensity_mm=35.0,
    ),
    "kenya_highlands": ClimatePreset(
        name="Kenya Highlands - Tropical Highland",
        latitude_deg=-0.4,
        longitude_deg=36.9,
        annual_mean_tmin_c=10.0,
        annual_mean_tmax_c=24.0,
        annual_temp_amplitude_c=2.0,
        annual_mean_precip_mm_day=3.5,
        annual_mean_rh_pct=65.0,
        annual_mean_wind_m_s=2.0,
        annual_mean_shortwave_mj_m2=18.0,
        rainfall_monthly_weights=[
            0.4,
            0.5,
            1.5,
            2.5,
            2.0,
            0.3,
            0.2,
            0.2,
            0.3,
            1.2,
            1.5,
            1.0,
        ],
        heatwave_probability=0.002,
        frost_probability=0.005,
        heavy_rain_probability=0.02,
        heatwave_intensity_c=6.0,
        frost_intensity_c=-2.0,
        heavy_rain_intensity_mm=50.0,
    ),
    "sahel_arid": ClimatePreset(
        name="Sahel - Semi-Arid",
        latitude_deg=14.0,
        longitude_deg=2.0,
        annual_mean_tmin_c=20.0,
        annual_mean_tmax_c=36.0,
        annual_temp_amplitude_c=6.0,
        annual_mean_precip_mm_day=1.2,
        annual_mean_rh_pct=30.0,
        annual_mean_wind_m_s=3.0,
        annual_mean_shortwave_mj_m2=24.0,
        rainfall_monthly_weights=[
            0.0,
            0.0,
            0.1,
            0.2,
            0.5,
            1.5,
            3.0,
            3.5,
            2.0,
            0.5,
            0.1,
            0.0,
        ],
        heatwave_probability=0.02,
        frost_probability=0.0,
        heavy_rain_probability=0.005,
        heatwave_intensity_c=10.0,
        frost_intensity_c=-3.0,
        heavy_rain_intensity_mm=40.0,
    ),
}

# The legacy NL preset on its own, for the tests that need the legacy weather.
LEGACY_NL: ClimatePreset = LEGACY_PRESETS["netherlands_temperate"]
