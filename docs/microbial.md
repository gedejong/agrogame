### Microbial biomass and enzyme activity

This module simulates microbial biomass dynamics with environmental controls and enzyme production, and exposes depth-resolved diagnostics for visualization.

- Events: `MicrobialGrowthOccurred`, `MicrobialMortalityOccurred`, `EnzymeProduced`, `EnzymeGroupTotalsComputed`, `MicrobialActivityComputed`, `MicrobialFBUpdated`, `SubstrateReleased`, `RhizospherePrimingOccurred`.
- Core: `MicrobialBiomassModule` integrates temperature, WFPS, and pH response modifiers via `EnvironmentalResponses` and computes growth/turnover per soil layer each day.
- Kinetics: Monod substrate limitation is applied to growth, with an enzyme production cost fraction. A rhizosphere priming multiplier scales activity transiently.
- Coupling: no nutrient cycle reads `MicrobialActivityComputed` or `MicrobialFBUpdated` (ADR-025 clause 2). Nitrification takes DSSAT-CSM `SOILNI`'s own factors (#730); organic P and S are released with the SOM decomposition flux (#738). The index drives microbial growth and mortality and the dashboard's activity chart; a player readout is planned in issue 628. `AggregationRuntime` reads the fungal share.
- Orchestration: `MicrobesRuntime` runs on the `nutrients` phase of the daily calendar and aggregates enzyme totals by group.

#### Visualizations

The dashboard has charts for microbial biomass, enzyme group costs and average activity. The plot suite writes seven images to `--out-dir`, and `plot_full_integration.py` one more to `--out`:

```bash
poetry run python scripts/plot_microbes_suite.py --profile loam_temperate --days 120 --out-dir out
poetry run python scripts/plot_full_integration.py --profile loam_temperate --days 120 --out out/full_integration.png
```

The suite's images:

- `microbes_timeseries.png`: total microbial C and N over time
- `microbes_depth.png`: enzyme production cost summed per layer over the run, as a step profile by layer
- `microbes_split.png`: two panels, total microbial C and total microbial N per day (no fungal:bacterial split)
- `microbes_enzyme_depth.png`: enzyme production costs by depth
- `microbes_activity_depth.png`: activity index by depth
- `microbes_diagnostics.png`: a pie chart of the last day's microbial C, microbial N and enzyme cost
- `microbes_activity_surface.png`: the activity index summed over layers, per day; the suite passes it no `--days`, so it always runs 120 days

`--skip-depth` writes only the timeseries.

#### Interpretation

- Activity rises with favorable temperature, intermediate WFPS, and near-neutral pH; depth gradients arise from water and chemistry profiles.
- pH response (#553): 1.0 at pH ≥ 6.8, linear to 2/3 at pH 4.5, linear to 0 at pH 4.0, 0 below. Across the Rothamsted Hoosfield gradient (pH 8.3 to 4.0) basal respiration fell by only about one third down to pH 4.5, and every microbial variable was inhibited below 4.5 (Rousk, Brookes & Bååth 2009, *Appl. Environ. Microbiol.* 75:1589-1596, doi:10.1128/aem.02775-08). The plateau above 6.8 and the zero at 4.0 are modelling choices.
- Higher substrate availability and quality (via `SubstrateReleased`) increases growth through Monod response; enzyme costs reduce net growth.
- Rhizosphere priming pulses (`RhizospherePrimingOccurred`) transiently amplify activity and growth near active root layers.

### SOM coupling

The microbial module receives substrate from the three-pool SOM decomposition
module via `SubstrateReleased` events. The SOM module decomposes labile,
intermediate, and stable organic C pools and emits the microbial growth
efficiency (MGE) fraction as available substrate.

The N cycle subscribes to `SOMDecomposed` events to inject SOM-driven N
mineralization directly into the NH4 pool:

1. SOM pools decompose → emit `SubstrateReleased` (C) + `SOMDecomposed` (N)
2. Microbial module consumes substrate → Monod growth → emit `MicrobialActivityComputed`
3. N cycle consumes `SOMDecomposed` → adds mineralized N to NH4; the P and
   S cycles release organic P and S by its `c_loss_fraction` (#738)

**SOM-authoritative in the full sim (#351).** The full
`FullSimulationOrchestrator` builds the nitrogen cycle with
`NitrogenRateParams.enable_self_mineralization = False`, so the 3-pool RothC
SOM module (Coleman & Jenkinson 1996) is the *single* authoritative
mineralization source and its N flux enters via `SOMDecomposed` (step 3). The
cycle's own `organic_n` pool is held inert for mass balance. Running both
paths at once double-counted the same physical soil organic N and roughly
quintupled net mineralization (~14 vs ~1–3 kg N/ha/day; Stanford & Smith 1972).

In **standalone mode** (`enable_self_mineralization = True`, the default, used
by unit tests and a cycle built without the SOM module) the cycle mineralises
its own `organic_n` at `mineralization_base_rate` times its temperature and
moisture factors. It reads no microbial activity index (ADR-025 clause 2).

See also: [events](events.md), [nitrogen](nitrogen.md), and [water](water.md).


### Initial pool sizing

`ThreePoolSOM.initialize_from_profile` derives each layer's total organic C
from the profile (OM % x bulk density x depth x 0.58) and splits it between
the pools at the **kinetic steady state of the module's own rate constants**
(`steady_state_fractions`). Under a constant fresh-C input *F* the pools
settle at

    C_lab = F / k_lab_eff
    C_int = h_li * F / k_int_eff
    C_stb = h_li * h_is * F / k_stb_eff

where `k_*_eff` are the protection-adjusted rate constants for the layer's
clay content and `h_*` the humification fractions, so the shares depend on
neither *F* nor the environmental factor. On a 22 % clay loam that is about
2 % labile, 32 % intermediate and 66 % stable; clays hold less labile C
because protection slows the intermediate and stable pools most. This is the
equilibrium initialisation RothC and Century use (Coleman & Jenkinson 1996;
Parton et al. 1987).

Fresh-C input declines roughly exponentially with depth (Jackson et al. 1996;
Jobbagy & Jackson 2000), so the labile and intermediate shares of deeper
layers are scaled by `exp(-(z_mid - z_mid_topsoil) /
fresh_input_efolding_depth_cm)` (default 30 cm) and the stable pool takes
the remainder. Pool N follows the fixed C:N ratios 12 / 15 / 20.

The input-fed equilibrium is only a prior: without continuing fresh inputs,
its fast pool still produces a first-season flush. New fields therefore
condition the shares through a reference 60-day bare-soil interval at 17 °C
and 60 % WFPS, with no fresh inputs or priming. The resulting C shares are
normalised to the measured total SOC and assigned the pool C:N ratios.
This is an explicit initial-state assumption, not a simulated C input or a
claim about a field's actual history. Set `initial_fallow_days=0` to retain
the input-fed prior. Decomposition rates are unchanged. The pool
object is a preserved state container: a crop reset hands it to the rebuilt
runtime, so seasons carry their decomposed pools forward. See
[ADR-015](adr/ADR-015-som-steady-state-initialisation.md).

## Calibration notes

Temperature and moisture (as WFPS) are bounded triangular modifiers: temperature rises from 0 at 0 °C to 1 at 30 °C and falls to 0 at 45 °C; WFPS rises to 1 at 0.6 and falls to 0 at saturation. Both shapes are placeholders until issue 69. The pH modifier is the plateau and Rousk ramp under Interpretation. Unit tests verify bounds, optima, and monotonic segments.

References
- Davidson, E. A., Janssens, I. A. (2006). Temperature sensitivity of soil carbon decomposition and feedbacks to climate change.
- Allison, S. D., Vitousek, P. M. (2005). Responses of soil microorganisms to moisture and temperature.
- Sinsabaugh, R. L. (2010). Phenol oxidase, peroxidase and organic matter dynamics of soil.
