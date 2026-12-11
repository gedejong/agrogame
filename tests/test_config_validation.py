from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from agrogame.config.compose import deep_merge_dicts, load_and_compose
from agrogame.config.validation import get_schema_path, validate_data
from agrogame.config.wizard import build_crop_document

CROP_PRESET_FILES = sorted(Path("data/crops").glob("*.yaml"))


def test_validate_crop_sample() -> None:
    data = yaml.safe_load(Path("data/crops/presets.yaml").read_text())
    validate_data(data, "crop")


def test_crop_schema_is_an_alias_of_crop_preset() -> None:
    """#378: `crop.json` holds no shape of its own; it refers to `crop_preset.json`."""
    schema = json.loads(get_schema_path("crop").read_text())
    assert schema["$ref"] == "crop_preset.json"
    assert set(schema) == {"$schema", "$id", "title", "$ref"}


def test_crop_preset_files_found() -> None:
    assert CROP_PRESET_FILES, "no crop preset files under data/crops"


@pytest.mark.parametrize("path", CROP_PRESET_FILES, ids=lambda p: p.name)
def test_every_shipped_crop_file_validates_as_crop(path: Path) -> None:
    """#378: every shipped crop preset file passes `agrogame validate crop`."""
    validate_data(yaml.safe_load(path.read_text()), "crop")


def test_wizard_crop_document_validates_as_crop() -> None:
    """#378: the wizard's runtime crop document passes the `crop` schema."""
    validate_data(build_crop_document("maize", "Maize", {}), "crop")


def test_validate_soils_sample() -> None:
    data = yaml.safe_load(Path("data/soils/presets.yaml").read_text())
    validate_data(data, "soil")


def test_deep_merge_simple() -> None:
    a = {"a": 1, "b": {"x": 1, "y": 2}, "c": [1, 2]}
    b = {"b": {"y": 3, "z": 4}, "c": [3], "d": 5}
    m = deep_merge_dicts(a, b)
    assert m["a"] == 1
    assert m["b"] == {"x": 1, "y": 3, "z": 4}
    assert m["c"] == [3]
    assert m["d"] == 5


def test_load_and_compose(tmp_path: Path) -> None:
    p1 = tmp_path / "a.yaml"
    p2 = tmp_path / "b.yaml"
    p1.write_text("a: 1\nb:\n  x: 1\n  y: 2\n")
    p2.write_text("b:\n  y: 3\n  z: 4\n")
    data = load_and_compose([p1, p2])
    assert data == {"a": 1, "b": {"x": 1, "y": 3, "z": 4}}
