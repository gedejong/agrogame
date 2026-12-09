from __future__ import annotations

from pathlib import Path
import subprocess
import sys

# Repository root: `-m` puts the cwd first on sys.path, so the subprocess
# imports `scripts` and `agrogame` from this checkout (#713).
REPO_ROOT = Path(__file__).resolve().parents[1]


def test_compare_series_cli_smoke(tmp_path: Path) -> None:
    obs = tmp_path / "obs.csv"
    sim = tmp_path / "sim.csv"
    obs.write_text("date,val\n2024-06-01,0\n2024-06-02,1\n2024-06-03,2\n")
    sim.write_text("date,val\n2024-06-01,0\n2024-06-02,2\n2024-06-03,4\n")
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.compare_series",
            "--obs",
            str(obs),
            "--sim",
            str(sim),
            "--key",
            "date",
            "--obs-col",
            "val",
            "--sim-col",
            "val",
            "--tol",
            "1.0",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "N=3" in res.stdout
