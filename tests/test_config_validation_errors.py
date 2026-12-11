from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from jsonschema.exceptions import ValidationError

from agrogame.config.validation import validate_data


def test_validate_crop_error_reports_path() -> None:
    """An out-of-range runtime-shape field is reported with its document path."""
    bad = yaml.safe_load(Path("data/crops/presets.yaml").read_text())
    # crop_preset.json bounds the extinction coefficient to [0, 1].
    bad["crops"]["maize"]["canopy"]["extinction_coefficient_k"] = 1.5
    with pytest.raises(ValidationError) as e:
        validate_data(bad, "crop")
    expected = "crop validation failed at crops/maize/canopy/extinction_coefficient_k"
    assert expected in str(e.value)
