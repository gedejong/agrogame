# ADR-003: Economic Model Scope

## Status: Accepted

Implemented on main by commit `faae6b43` (2026-03-28, economic ledger with
costs, revenue and settlement); `gedejong/agrogame` has no pull
request for it.

Amended by [ADR-018](ADR-018-continuous-simulation.md) (2026-11-18): there is
no season-end settlement or season reset, revenue arises only at Harvest, and
`GET /report` never settles.

## Context

The science engine simulates soil-plant-atmosphere processes with high fidelity (7 crops, 3 climates, 3-pool SOM, validated water/nitrogen/phosphorus cycles), but has no concept of money. Every management action -- irrigation, fertilization, planting, harvesting -- is free and unconstrained.

Without costs and revenue, players have no reason to optimize. Irrigation is always maximal. Fertilizer is always applied at agronomic maximum. Crop rotation has no economic tradeoff against monoculture. The simulation is scientifically interesting but not a game.

We need an economic model that makes player decisions meaningful without requiring a full market simulation. V1 should be simple enough to implement in one sprint, transparent enough for players to reason about, and extensible enough to add complexity later.

## Decision

**Static price tables with seasonal multipliers. Generic "credits" currency. No real-time market simulation.**

### Input costs (per application)

| Input | Unit | Base cost (credits) |
|-------|------|-------------------|
| Seed (per crop) | per ha | 200-600 (crop-dependent) |
| Urea (46-0-0) | per kg N | 1.2 |
| Ammonium nitrate (34-0-0) | per kg N | 1.5 |
| TSP (0-46-0) | per kg P | 2.0 |
| Irrigation | per mm per ha | 0.3 |
| Labor | per management action | 50 |
| Equipment rental | per mechanized action | 150 |

### Revenue

| Output | Unit | Base price (credits) |
|--------|------|---------------------|
| Grain yield | per kg per ha | Crop-dependent (see below) |
| Straw/residue | per kg per ha | 0.05 (optional harvest) |

Crop base prices (credits/kg): wheat 0.25, maize 0.22, rice 0.30, soybean 0.35, sorghum 0.20, grape 0.80. Future crops (potato, barley) will be priced when added to presets.

### Seasonal multipliers

Each crop has a `price_seasonality` curve defined as 4 quarterly multipliers (Q1-Q4). Selling immediately at harvest uses the harvest-quarter multiplier. Storage (future feature) allows selling in a later quarter at that quarter's multiplier, but incurs a storage cost.

Example for wheat: `[1.1, 0.9, 0.85, 1.15]` -- prices are higher in Q1 (pre-harvest scarcity) and Q4 (export demand), lower in Q2-Q3 (harvest glut).

### Settlement

Economy settles at the end of each season (not daily). When a field is harvested:

1. Revenue = yield_kg_per_ha x area_ha x base_price x seasonal_multiplier
2. Total costs = sum of all input costs incurred during the season for that field
3. Profit = revenue - total costs
4. Player credit balance updated

This aligns with ADR-004 (season-turn settlement) and keeps the economic loop simple: plant, manage, harvest, settle, repeat.

> **Amended by ADR-018 (decision 7):** there is no season end to settle at; revenue arises only at Harvest, and P&L is reported per calendar year and per harvest.

#### Per-patch revenue accrual (staggered harvests) — #371

The V1 ledger settled **once per season**: `EconomicLedger.settle_season()` overwrote `season_revenue`/`season_profit`, and a single `season_settled` boolean in the API layer gated the settlement. That was adequate while a field was harvested atomically, but patch-targeted harvest (#359) lets a player harvest patch 0 on one day and patches 1-2 later. Under single-shot settlement the first harvest settled and flipped the boolean, so every later patch settled 0 — harvested grain that was silently unpaid.

**Decision: settlement accrues per harvest event.** `settle_season()` is now **additive** — each call adds that harvest's revenue to the running `season_revenue` and recomputes `season_profit = season_revenue - season_costs`. Staggered per-patch harvests therefore accumulate to the same total as a single full-field harvest of the same grain.

- **"Settle exactly once per patch" is enforced by state, not a flag.** After a patch is harvested its `crop_key` is cleared to `""`, and `_field_has_standing_crop` rejects re-harvesting a bare patch (#341/#359). The `season_settled` boolean no longer gates settlement; it is retained only as an informational/persisted marker.
- **End-of-season settlement covers only standing grain.** The `GET /report` path settles the patches that still carry a crop (area-weighted), then zeroes their grain so a repeated report is idempotent. Patches already settled by a per-patch harvest are skipped — no double counting.

    > **Superseded by ADR-018 (decision 7):** `GET /report` never settles; standing grain is sold only by Harvest.

- **Full-field settlement is area-weighted.** A harvest settles the area-weighted mean grain, `grain = Σ(grainᵢ · area_fractionᵢ) / Σ area_fractionᵢ`, scaled by the harvested area `Σ area_fractionᵢ`. Consequently a full-field harvest (`patch_idx = -1`) credits **exactly** the sum of the per-patch harvests for **any** area distribution, not only equal-area patches (the earlier simple-mean full-field settlement matched sum-of-patches only when all patches shared an equal area). Equality holds to within integer-credit rounding across the separate per-patch settlements.
- **Save/load + reset.** Accrued `season_revenue`/`season_profit`/`season_costs` round-trip through `EconomicLedger.to_dict`/`from_dict`, so a mid-stagger save preserves the running total and harvesting the remaining patches after reload continues to accrue. A harvested patch (`crop_key = ""`) is now reconstructed crop-free (`crop=None`) on load rather than raising a missing-preset lookup. `reset_season()` clears the accrual at the season boundary.

    > **Amended by ADR-018 (decision 7):** there is no season reset, so no boundary clears the accrual.

#### Revenue per kg of sold product — #448

Settlement is priced per kg of **sold product**, not per kg of harvested dry mass. The simulation's harvested-organ pool (`grain_biomass_g_m2`) is dry matter. A crop preset may declare `harvest_product: {name, dry_matter_fraction}`, and settlement pays `int(dry_g_m2 × 10 / dry_matter_fraction × area_ha × price)`. Grain crops omit the block and default to `grain` at fraction 1.0, i.e. per kg dry grain exactly as before; the arithmetic is unchanged because `x / 1.0 == x`. Grape sells `fruit` at a cited fraction of 0.2528 (García de Cortázar-Atauri et al. 2009, Eq. 3 at 24 °Brix), so its fresh-fruit price (0.80 cr/kg) applies to fresh mass. One settlement path serves both; there is no parallel fruit mechanism. Harvest responses add `harvest_product` and `sold_kg_ha` alongside the unchanged `grain_g_m2`, which for grape carries the fruit dry mass.

### Currency

Generic "credits" with no real-world currency mapping. Avoids localization issues, exchange rate complexity, and the implication that the game models real commodity markets. Credits are integers (no fractional credits) to avoid floating-point display issues.

### Carbon credits (optional, V2)

Fields with positive soil organic carbon change over a season can claim carbon credits: 1 credit per tonne CO2-equivalent sequestered. This incentivizes cover crops, reduced tillage, and organic amendments. Deferred to V2 because it requires validated SOC change tracking, which depends on the 3-pool SOM model being well-calibrated.

### Implementation

A new `agrogame.economy` module with:

```python
@dataclass
class PriceTable:
    seed_costs: dict[str, float]        # crop_name -> credits/ha
    fertilizer_costs: dict[str, float]  # product_name -> credits/kg_nutrient
    irrigation_cost_per_mm_ha: float
    labor_cost_per_action: float
    equipment_cost_per_action: float
    crop_prices: dict[str, float]       # crop_name -> credits/kg
    seasonality: dict[str, list[float]] # crop_name -> [Q1, Q2, Q3, Q4]

@dataclass
class SeasonLedger:
    field_id: str
    season: int
    costs: list[CostEntry]
    revenue: float | None  # None until harvest
    profit: float | None

class EconomyManager:
    def record_cost(self, field_id: str, cost: CostEntry) -> None: ...
    def settle_harvest(self, field_id: str, yield_kg_ha: float, area_ha: float, quarter: int) -> float: ...
    def get_balance(self) -> int: ...
```

> **Amended by ADR-018 (decision 7):** there is no per-season ledger; ledger entries are dated, and P&L is reported per calendar year and per harvest (C7, #593).

Cost recording hooks into existing management events via `EventBus`. When `IrrigationAppliedEvent` fires, `EconomyManager` records the cost. No changes to the science modules.

## Consequences

**Positive:**
- Players immediately face tradeoffs: "Is 20 mm extra irrigation worth 6 credits/ha when my wheat is already at 80% of potential yield?"
- Static prices are trivial to implement, balance-test, and explain to players. No hidden complexity.
- Cost recording via EventBus means zero coupling between economy and science modules. The economy module is a pure listener.
- Seasonal multipliers add just enough market flavor to reward timing decisions without requiring a market simulator.
- Integer credits avoid floating-point display weirdness (e.g., "You earned 1234.0000001 credits").

**Negative:**
- Static prices remove the "market risk" dimension of real farming. Players can calculate exact expected revenue before planting. This is a deliberate simplification for V1.
- Price tables need manual balancing. If wheat is too profitable relative to soybean, everyone grows wheat. Requires playtesting and iteration.
- No inflation, no interest rates, no loans. The economy is a simple ledger, not a financial simulation. Players who want depth may find it shallow.

## Alternatives Considered

**Dynamic market with supply/demand.** Prices adjust based on player production volume (single-player) or aggregate production (multiplayer). Adds realism but requires market equilibrium modeling, is hard to balance, and makes revenue unpredictable in ways that frustrate rather than challenge. Rejected for V1. Reconsidered for V2 multiplayer.

**Real-world currency (USD/EUR).** Anchors prices to reality but requires constant rebalancing as commodity markets move, introduces localization issues, and implies the game is an accurate economic simulator (it isn't). Rejected permanently.

**Daily settlement.** Costs and revenue calculated every day. Adds granularity but most farming economics are seasonal -- you don't sell grain daily. Overcomplicates the ledger and UI. Rejected.

**No economy (keep it a pure simulation).** Players already have the science engine for that. A game needs objectives, constraints, and consequences. Without money, there's no reason to choose soybean over wheat, or 60 mm irrigation over 100 mm. Rejected -- this ADR exists precisely because we need an economy to make the game a game.

**Stochastic price shocks.** Random events (drought elsewhere, export ban, pest outbreak) shift prices by +/- 20%. Adds excitement but makes the game feel unfair if a price crash wipes out a good season. Better suited as an optional "hard mode" difficulty setting in V2. Rejected for V1.
