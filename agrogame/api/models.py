"""Pydantic request/response models for the game API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PatchConfigRequest(BaseModel):
    soil_profile_key: str = "loam_temperate"
    crop_key: str = "maize"
    climate_key: str = "netherlands_temperate"
    area_fraction: float = 1.0


class FieldConfigRequest(BaseModel):
    field_id: str
    patches: list[PatchConfigRequest]


class CreateGameRequest(BaseModel):
    fields: list[FieldConfigRequest]
    starting_credits: int = 10000


class ManagementEventRequest(BaseModel):
    day: int
    action: str
    params: dict = Field(default_factory=dict)


class PlanRequest(BaseModel):
    field_id: str
    events: list[ManagementEventRequest]


class ReviseRequest(BaseModel):
    field_id: str
    from_day: int
    events: list[ManagementEventRequest]


class SoilStateResponse(BaseModel):
    """Per-patch soil state snapshot after season execution."""

    # Per-layer arrays (one value per soil layer, typically 5 layers)
    # Nutrient pools are the engine's kg/ha, served unconverted (#693).
    water_theta: list[float] = Field(description="Volumetric water content per layer")
    n_no3: list[float] = Field(description="Nitrate-N per layer (kg N/ha)")
    n_nh4: list[float] = Field(description="Ammonium-N per layer (kg N/ha)")
    n_organic: list[float] = Field(description="Organic N per layer (kg N/ha)")
    p_available: list[float] = Field(description="Available P per layer (kg P/ha)")
    s_available: list[float] = Field(
        description="Dissolved sulfate S per layer (kg S/ha); adsorbed S excluded"
    )
    ph: list[float] = Field(description="Soil pH per layer")

    # SOM pool arrays pass through the model's kg C/ha stocks without conversion.
    som_labile_c: list[float] = Field(
        description="Labile SOM carbon per layer (kg C/ha)"
    )
    som_intermediate_c: list[float] = Field(
        description="Intermediate SOM carbon per layer (kg C/ha)"
    )
    som_stable_c: list[float] = Field(
        description="Stable SOM carbon per layer (kg C/ha)"
    )

    # Microbial state
    microbe_c: list[float] = Field(
        description="Microbial biomass C per layer (kg C/ha)"
    )

    # Redox state
    redox_eh: list[float] = Field(
        default_factory=list, description="Redox potential per layer (mV)"
    )
    dominant_acceptor: list[str] = Field(
        default_factory=list,
        description="Dominant electron acceptor per layer (O2, NO3, Fe3+, CH4)",
    )

    # Micronutrients (#214)
    fe_available: list[float] = Field(
        default_factory=list, description="Plant-available Fe per layer (ppm)"
    )
    zn_available: list[float] = Field(
        default_factory=list, description="Plant-available Zn per layer (ppm)"
    )
    mn_available: list[float] = Field(
        default_factory=list, description="Plant-available Mn per layer (ppm)"
    )

    # Aggregation (#248)
    agg_macro: list[float] = Field(
        default_factory=list, description="Macroaggregate fraction per layer"
    )
    agg_meso: list[float] = Field(
        default_factory=list, description="Mesoaggregate fraction per layer"
    )
    agg_micro: list[float] = Field(
        default_factory=list, description="Microaggregate fraction per layer"
    )
    agg_mwd: list[float] = Field(
        default_factory=list, description="Mean weight diameter per layer (mm)"
    )

    # Microbial N + fungal fraction (#317)
    microbe_n: list[float] = Field(
        default_factory=list, description="Microbial biomass N per layer (kg/ha)"
    )
    fungal_fraction: list[float] = Field(
        default_factory=list,
        description="Fungal fraction of microbial biomass per layer (0..1)",
    )

    # Pore-network state (#274) — per-layer volume fractions summing to porosity
    pore_macro_frac: list[float] = Field(
        default_factory=list,
        description=(
            "Macropore fraction per layer (>50 µm). Reported structure: the only "
            "simulated reader of the partition is the water balance's "
            "effective-porosity cap, which biopore donation into this pool raises "
            "(θ shift ≤ 7.9e-4 m³/m³ at 500 /m², only when a layer saturates; "
            "ADR-010)."
        ),
    )
    pore_meso_frac: list[float] = Field(
        default_factory=list, description="Mesopore fraction per layer (10–50 µm)"
    )
    pore_micro_frac: list[float] = Field(
        default_factory=list, description="Micropore fraction per layer (0.2–10 µm)"
    )
    pore_crypto_frac: list[float] = Field(
        default_factory=list, description="Cryptopore fraction per layer (<0.2 µm)"
    )
    pore_connectivity: list[float] = Field(
        default_factory=list,
        description=(
            "Pore-network connectivity index per layer (0..1): macropore volume "
            "over total porosity. Higher = better-connected pore space. This is a "
            "connectivity measure, not tortuosity (which is >=1 and inversely related)."
            " Reported structure that no simulated flux reads (ADR-016)."
        ),
    )

    # Dynamic soil properties from aggregation (#253)
    ksat_mm_day: list[float] = Field(
        default_factory=list,
        description=(
            "Structural Ksat index per layer (mm/day): preset matric Ksat × an "
            "aggregation factor of 0.5–2.5. The water balance never uses this "
            "mm/day value; it applies only min(1, factor) to the daily drainage "
            "of water above field capacity. Neither the pore network nor "
            "biopores enter it (#524)."
        ),
    )
    porosity: list[float] = Field(
        default_factory=list,
        description=(
            "Dynamic effective (drainable) porosity per layer (0..1, clamped "
            "~0.30–0.60). This is total porosity minus the tightly bound "
            "cryptopore (<0.2 µm) residual water, i.e. macro + meso + micro "
            "(≈ θ_sat − θ_r), and is therefore ~10% below total porosity/"
            "saturation — it is NOT θ_sat. Computed from the detailed "
            "PoreNetworkState (total_porosity − crypto) when available, "
            "falling back to the scalar aggregation estimate otherwise."
        ),
    )

    # Plant biomass surfaced alongside soil for the 3D/biology view (#317)
    root_biomass_g_m2: float = Field(
        default=0.0, description="Total root biomass (g/m²)"
    )
    root_layer_fractions: list[float] = Field(
        default_factory=list,
        description="Root biomass fraction per soil layer (sums to ~1 when rooted)",
    )
    stem_biomass_g_m2: float = Field(
        default=0.0, description="Canopy stem biomass (g/m²)"
    )

    # Plant N nutrition surfaced alongside soil for the nutrient view (#367)
    plant_n_nni: float = Field(
        default=1.0,
        description=(
            "Whole-shoot N nutrition index (actual/critical N). 1.0 = at "
            "critical N (sufficiency); <1 = deficient; may exceed 1 under "
            "luxury uptake. Defaults to 1.0 pre-emergence / after reset_crop."
        ),
    )
    plant_n_stock_kg_ha: float = Field(
        default=0.0,
        description=(
            "Accumulated whole-shoot N stock (kg/ha). Defaults to 0.0 "
            "pre-emergence / after reset_crop."
        ),
    )

    # Profile layout for the diorama slab's cut faces (#646, ADR-022), top-down
    # and each the length of water_theta.
    layer_thickness_cm: list[float] = Field(
        default_factory=list, description="Layer thickness per layer (cm)"
    )
    field_capacity: list[float] = Field(
        default_factory=list, description="Field capacity per layer (m³/m³)"
    )
    wilting_point: list[float] = Field(
        default_factory=list, description="Wilting point per layer (m³/m³)"
    )
    texture: list[str] = Field(
        default_factory=list, description="Texture class per layer (SoilTexture)"
    )
    soc_pct: list[float] = Field(
        default_factory=list,
        description=(
            "Soil organic carbon per layer (% by mass): 100 × (labile + "
            "intermediate + stable kg C/ha) / (bulk density g/cm³ × thickness "
            "cm × 1e5), the inverse of SOMPools.initialize_from_profile."
        ),
    )

    # Aggregates
    som_total_c_g_m2: float = Field(
        description="Total SOM carbon, all layers (g C/m²; the kg C/ha pools ÷10)"
    )
    theta_surface: float = Field(description="Top-layer water content (theta[0])")


class PatchResultResponse(BaseModel):
    patch_idx: int
    crop_key: str
    grain_g_m2: float
    grain_kg_ha: float
    soil_state: SoilStateResponse | None = Field(
        default=None, description="Post-season soil state snapshot"
    )


class SeasonStartedResponse(BaseModel):
    """Season set up by ``/start-season``; no days have been stepped (#487).

    Days are driven through ``/step``. End-of-season results come from the
    ``/step`` response (``season_complete``), ``GET /status`` and ``/report``.
    """

    season_number: int = Field(description="1-based number of the season set up")
    start_date: str = Field(description="First day of the season (ISO format)")
    season_days: int = Field(description="Days of weather generated for the season")
    day_number: int = Field(description="Days stepped so far (always 0 here)")


class SeasonResultResponse(BaseModel):
    total_days: int
    start_date: str = Field(description="Simulation start date (ISO format)")
    end_date: str = Field(description="Simulation end date (ISO format)")
    season_number: int = Field(description="1-based season counter")
    pause_count: int = Field(
        description="Interrupting pauses this season (frost notices excluded)"
    )
    field_results: dict[str, list[PatchResultResponse]]


class PauseEventResponse(BaseModel):
    """An in-season alert raised by ``/step`` (#470, ADR-017)."""

    day: int = Field(description="1-based day number of the step that raised it")
    reason: str = Field(
        description="drought, nutrient_deficiency, frost_warning or harvest_ready"
    )
    message: str
    field_id: str = Field(default="", description="Field the alert applies to")
    interrupt: bool = Field(
        default=True,
        description="True if the alert stops fast-forward (stop_on_pause); "
        "False for a notice that is only recorded",
    )
    patch_indices: list[int] = Field(
        default_factory=list,
        description="Patches of the field the alert applies to (harvest_ready: "
        "the newly mature patches); empty for field-level alerts (#590)",
    )


# ---------------------------------------------------------------------------
# Day-by-day game loop (#125)
# ---------------------------------------------------------------------------


class DayWeatherResponse(BaseModel):
    date: str = Field(description="ISO date")
    tmin_c: float = Field(description="Minimum temperature (°C)")
    tmax_c: float = Field(description="Maximum temperature (°C)")
    rain_mm: float = Field(description="Precipitation (mm)")


class PatchDayResponse(BaseModel):
    patch_idx: int
    crop_key: str
    crop_stage: str = Field(
        description='Phenology stage name; "" for a bare patch (#538)'
    )
    dev_stage: float = Field(
        default=0.0,
        description="Continuous development stage (WOFOST DVS):"
        " 0 sowing, 1 anthesis, 2 physiological maturity",
    )
    grain_g_m2: float
    root_depth_cm: float = Field(
        description="Current root penetration depth (cm), capped at the crop's"
        " maximum rooting depth and at the soil profile's total depth"
    )
    lai: float = Field(description="Leaf area index (m²/m²)")
    soil_theta_surface: float = Field(description="Top-layer volumetric water content")
    som_total_c_g_m2: float = Field(
        description="Total SOM carbon, all layers (g C/m²; the kg C/ha pools ÷10)"
    )
    water_stress: float = Field(
        description="Growth water factor, not Ks: the running mean of daily"
        " Ta/Tp over stress_memory_days times the VPD RUE factor (0=severe,"
        " 1=none). Today's Ks is WaterStressComputed.stress in events."
    )
    growth_vs_potential: float | None = Field(
        default=None,
        description="Shoot biomass so far over the potential-production shadow"
        " canopy's (water and nutrients unlimited; van Ittersum & Rabbinge 1997),"
        " 0..1, 3 dp. None on a fallow patch or while potential biomass is 0",
    )
    root_zone_water_fraction: float = Field(
        default=0.0,
        description="Plant-available water over TAW in the root zone (FAO-56"
        " Eq. 82), root depth floored at the top layer's thickness; uncapped"
        " (above 1 when wetter than field capacity), 0.0 when TAW is 0, 3 dp",
    )
    depletion_fraction_p: float | None = Field(
        default=None,
        description="The crop's FAO-56 Table 22 depletion fraction p (RAW ="
        " p x TAW); None on a fallow patch. The engine's root-zone Ks reads"
        " the same p, adjusted for ETc (FAO-56 Eq. 84; #535)",
    )
    soil_state: SoilStateResponse | None = Field(
        default=None, description="Full per-layer soil state for 3D view"
    )
    events: list[dict] = Field(
        default_factory=list,
        description="Simulation events emitted during this day step"
        " (see docs/api-events.md for schema)",
    )


class PatchLayoutResponse(PatchDayResponse):
    """One patch's current configuration and state (#516, #688, #701).

    A superset of a ``/step`` patch, built by the same code, so a client can
    lay out the field and draw the loaded day as it draws a step (#701).
    ``events`` are the last stepped day's; empty before the first step and
    after ``/load``, which does not save the event recorder.
    """

    soil_profile_key: str
    soil_name: str = Field(
        description="The soil preset's display name, e.g. 'Loam - Temperate' (#629)"
    )
    crop_key: str = Field(description="Current crop; empty after a per-patch harvest")
    climate_key: str
    area_fraction: float
    soil_state: SoilStateResponse = Field(
        description="The patch's current soil state, as in a /step patch (#688)"
    )


class GameStatusResponse(BaseModel):
    game_id: str
    phase: str
    current_day: int = Field(description="Days stepped this season (#701)")
    date: str = Field(description="Session date (ISO), as /step reports it (#701)")
    weather: DayWeatherResponse | None = Field(
        default=None,
        description="The last stepped day's weather, as /step reports it; None"
        " before the first step of a season (#701)",
    )
    balance_credits: int
    pause_events: list[PauseEventResponse] = Field(default_factory=list)
    season_result: SeasonResultResponse | None = None
    fields: dict[str, list[PatchLayoutResponse]] = Field(
        default_factory=dict,
        description="Each field's patches in patch order, with current config (#516)",
    )
    forecast: list[ForecastDayResponse] = Field(
        default_factory=list,
        description="The first field's outlook, as /forecast sends it; [] once"
        " the season's series is exhausted (#714)",
    )
    action_costs: dict[str, ActionPreviewResponse] = Field(
        default_factory=dict,
        description="The action bar's /action/preview replies on the first field,"
        " keyed irrigate, fertilize, tillage, lime (#717)",
    )


class GameCreatedResponse(BaseModel):
    game_id: str
    phase: str
    balance_credits: int
    field_count: int


class DailySnapshot(BaseModel):
    """Lightweight per-day per-patch snapshot for sparkline history."""

    day_number: int
    date: str
    field_id: str
    patch_idx: int
    crop_stage: str = ""
    dev_stage: float = 0.0
    root_depth_cm: float = Field(
        default=0.0,
        description="Root penetration depth (cm), as PatchDayResponse.root_depth_cm",
    )
    lai: float = 0.0
    grain_g_m2: float = 0.0
    water_stress: float = 1.0
    soil_theta_surface: float = 0.0
    root_zone_water_fraction: float = Field(
        default=0.0,
        description="That day's PatchDayResponse.root_zone_water_fraction (#669)",
    )
    n_available_total: float = Field(
        default=0.0,
        description="Whole-profile NO₃ + NH₄, kg N/ha, 1 dp (#693)",
    )
    plant_n_nni: float = 1.0
    plant_n_stock_kg_ha: float = 0.0
    redox_eh_surface: float = 400.0
    fe_available_surface: float = 10.0
    zn_available_surface: float = 1.2
    mn_available_surface: float = 18.0
    agg_mwd_surface: float = 0.55
    pore_macro_frac_surface: float = 0.0
    ksat_surface: float = Field(
        default=0.0,
        description=(
            "Top-layer structural Ksat index (mm/day): preset matric Ksat × an "
            "aggregation factor of 0.5–2.5. The water balance never uses this "
            "value; it applies only min(1, factor) to the daily drainage of water "
            "above field capacity. Neither the pore network nor biopores enter it "
            "(#524)."
        ),
    )
    rain_mm: float = 0.0
    events: list[dict] = Field(
        default_factory=list,
        description="Simulation events emitted during this day",
    )


class DayResultResponse(BaseModel):
    day_number: int
    date: str = Field(description="Current date (ISO format)")
    weather: DayWeatherResponse
    patches: dict[str, list[PatchDayResponse]]
    season_complete: bool = Field(
        default=False, description="True when crop mature or max days"
    )
    balance_credits: int
    daily_snapshots: list[DailySnapshot] = Field(
        default_factory=list,
        description="Per-day snapshots for all stepped days" " (populated when days>1)",
    )
    pause_events: list[PauseEventResponse] = Field(
        default_factory=list,
        description="Alerts raised on the days stepped by this call (#470)",
    )
    days_stepped: int = Field(default=0, description="Days stepped by this call")
    days_remaining: int = Field(
        default=0,
        description="Days of this request left unstepped because stop_on_pause "
        "stopped on an interrupting pause (0 otherwise)",
    )
    stopped_on_pause: bool = Field(
        default=False,
        description="True when stop_on_pause ended this call early",
    )


class ActionRequest(BaseModel):
    field_id: str = "field_1"
    action: str = Field(description="irrigate, fertilize, plant, harvest, tillage")
    params: dict = Field(default_factory=dict)


class HarvestSettlement(BaseModel):
    """One crop group settled by a harvest: the receipt line (#631, ADR-003)."""

    crop_key: str
    product: str = Field(description="Sold product, e.g. 'grain' or 'fruit'")
    patch_indices: list[int]
    area_ha: float = Field(description="Harvested area, ha")
    dry_kg_ha: float = Field(description="Harvested dry mass, kg/ha")
    dry_matter_fraction: float = Field(description="Dry mass / fresh mass, 0-1")
    sold_kg_ha: float = Field(description="Sold (fresh) mass, kg/ha")
    sold_kg: float = Field(description="Sold (fresh) mass over the area, kg")
    quarter: int = Field(description="Calendar quarter of the sale, 1-4")
    base_credits_per_kg: float
    seasonal_multiplier: float
    price_credits_per_kg: float = Field(description="base x multiplier, cr/kg")
    revenue_credits: int = Field(description="Ledger revenue delta, credits")


class ActionResponse(BaseModel):
    status: str
    action: str
    cost_credits: int
    balance_credits: int
    day_number: int
    date: str = Field(default="", description="Session date after the action, ISO")
    settlements: list[HarvestSettlement] = Field(
        default_factory=list,
        description="Harvest only: one entry per crop group settled (#631)",
    )
    # Harvest-only settlement fields (0 for non-harvest actions).
    # grain_g_m2 is the harvested-organ dry mass: grain for cereals, fruit for
    # grape (#448).
    grain_g_m2: float = 0.0
    revenue_credits: int = 0
    profit_credits: int = 0
    harvest_product: str = Field(
        default="", description="Sold product, e.g. 'grain' or 'fruit' (#448)"
    )
    sold_kg_ha: float = Field(
        default=0.0,
        description="Sold (fresh) mass, kg/ha: dry kg/ha / dry-matter fraction",
    )


class ActionPreviewResponse(BaseModel):
    """Cost preview for an action, computed from the same source as /action.

    Lets the frontend show the credit cost before execution and block
    unaffordable actions, staying in sync with the backend cost (#318).
    """

    action: str
    cost_credits: int = Field(description="Estimated cost (credits)")
    balance_credits: int = Field(description="Current ledger balance (credits)")
    affordable: bool = Field(description="True when balance covers the cost")


class ForecastDayResponse(BaseModel):
    date: str
    tmin_c: float
    tmax_c: float
    rain_mm: float
    # Projected soil/crop decision-support trajectory (#318). Defaults keep
    # older clients that only read weather fields backward-compatible.
    water_stress: float = Field(
        default=1.0,
        description="Projected Ta/Tp of the day, transpiration over its"
        " potential (1.0 = none, 0.0 = severe)",
    )
    mineral_n_kg_ha: float = Field(
        default=0.0,
        description="Projected root-zone mineral N (NO3 + NH4), kg/ha, from"
        " the anchor day's engine fluxes",
    )


class ForecastResponse(BaseModel):
    current_day: int
    forecast: list[ForecastDayResponse]


# ---------------------------------------------------------------------------
# Harvest report (#116)
# ---------------------------------------------------------------------------


class PatchYieldReport(BaseModel):
    patch_idx: int
    crop_key: str
    soil_profile: str
    grain_t_ha: float = Field(description="Grain yield (t/ha)")
    gyga_potential_t_ha: float = Field(
        description="GYGA water-limited potential (t/ha)"
    )
    yield_ratio: float = Field(description="Simulated / GYGA potential (0-1)")
    grade: str = Field(description="Letter grade A-F based on yield ratio")
    som_total_c_g_m2: float = Field(
        description="Total SOM carbon, all layers (g C/m²; the kg C/ha pools ÷10)"
    )
    theta_surface: float
    harvest_product: str = Field(
        default="grain", description="Sold product, e.g. 'grain' or 'fruit' (#448)"
    )
    sold_kg_ha: float = Field(
        default=0.0,
        description="Sold (fresh) mass, kg/ha: dry kg/ha / dry-matter fraction",
    )


class CostBreakdown(BaseModel):
    category: str
    description: str
    amount_credits: int


class HarvestReportResponse(BaseModel):
    season_number: int
    start_date: str
    end_date: str
    total_days: int
    patches: dict[str, list[PatchYieldReport]]
    revenue_credits: int
    costs: list[CostBreakdown]
    total_cost_credits: int
    profit_credits: int
    balance_before: int
    balance_after: int
    balance_delta: int
