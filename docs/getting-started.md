# Getting Started

Prerequisites: Python 3.10 or later, Poetry 2.1 or later, Godot 4.6 or later.

## Install

```bash
poetry install --with dev -E api          # add -E dashboard for the Streamlit dashboard
```

The `api` extra installs FastAPI and uvicorn, which `make serve-api` needs.

## Run the game

```bash
make serve-api                            # FastAPI at http://localhost:8000
godot --path game --headless --import     # once, in a fresh checkout
godot --path game                         # the client
```

Start the API before the client; the client talks to
`http://localhost:8000/api/v1`.

## Dashboard and docs

```bash
poetry run dashboard                      # needs -E dashboard
poetry run mkdocs build --strict          # build these docs into site/
```

The [Dashboard](dashboard.md) page describes what the dashboard shows.

Test, lint and CI commands, and the coverage gate, are in
[Quality bar](quality-bar.md).

## Soil presets

Presets for common soil textures and regional variants are provided in `data/soils/presets.yaml`.

- Load and validate:
```bash
poetry run python -c "from agrogame.soil.loader import load_soil_presets; import pathlib; print(load_soil_presets(pathlib.Path('data/soils/presets.yaml')).model_dump_json()[:120] + '...')"
poetry run python scripts/validate_soils.py
```

These ranges are heuristic. For scientific calibration, compare against ISRIC SoilGrids for your region.

## Water model abstraction

The soil water balance uses a small interface to keep models swappable. Start with the default cascading bucket model.
See [Water Model Abstraction](architecture/water_model_abstraction.md) for details.
