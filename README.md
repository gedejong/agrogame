# AgroGame

[![Python CI](https://github.com/gedejong/agrogame/actions/workflows/python.yml/badge.svg)](https://github.com/gedejong/agrogame/actions/workflows/python.yml)
[![Godot CI](https://github.com/gedejong/agrogame/actions/workflows/godot.yml/badge.svg)](https://github.com/gedejong/agrogame/actions/workflows/godot.yml)

Soil-plant-atmosphere farming simulation game. Monorepo with Python
simulation backend and Godot 4 game client.

Issues and pull requests: [GitHub](https://github.com/gedejong/agrogame/issues).

## Monorepo Structure

```
agrogame/          Python simulation engine
game/              Godot 4 game client (GDScript)
data/              Crop/climate/soil/economy presets
docs/              MkDocs documentation + ADRs
tests/             Python tests
scripts/           Analysis and utility scripts
```

## Quick start

Prerequisites: Python 3.10 or later, Poetry 2.1 or later, Godot 4.6 or later.

```bash
poetry install --with dev -E api
make serve-api            # FastAPI at localhost:8000
godot --path game         # the client; start the API first
```

[Getting started](docs/getting-started.md) has the full steps (first Godot
import, dashboard, docs). Test, lint and CI commands are in
[Quality bar](docs/quality-bar.md).
