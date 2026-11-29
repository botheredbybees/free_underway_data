"""The fake-ship walk-through in examples/fake_ship works: the real fetchers run over recorded real answers.

The config file is the one a reader copies. Only three things change: the output, state and cache folders (a temporary
folder, so a test never touches a real home directory), the fixed position (the one the answers were recorded at) and the
network (recorded answers instead of the internet). The fetchers, the runner, the writer and the NetCDF builder are the real ones.
sea_ice is left out because it needs a Bremen file (tests/test_bremen.py covers it)."""
import json
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))      # golden/ is a plain directory of helpers

from free_underway_data import cli
from free_underway_data.errors import ProductError
from free_underway_data.sources import argo

from golden import fixtures as fx

ROOT = Path(__file__).resolve().parent.parent
META = json.loads((fx.RESPONSES / "meta.json").read_text())
PRODUCTS = "sst_mur,chlorophyll_noaa20,argo,argo_bgc,drifters"
FOLDER = "satellite_and_argo_data"


def test_the_fake_ship_runs_and_builds_netcdf(tmp_path, monkeypatch, capsys):
    shutil.copy(ROOT / "examples/fake_ship/config.yaml", tmp_path / "config.yaml")
    cfg = yaml.safe_load((tmp_path / "config.yaml").read_text())
    out = tmp_path / "out"
    cfg["output"]["root"] = str(out)
    cfg["state_file"], cfg["cache_dir"] = str(tmp_path / "state.json"), str(tmp_path / "cache")
    lat, lon = META["positions"][0]
    cfg["position"]["latitude"], cfg["position"]["longitude"] = lat, lon
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg))
    (out / "FAKE01").mkdir(parents=True)
    monkeypatch.setattr(cli, "Net", lambda: fx.RecordedNet(ProductError))
    # the recording holds the levels of only the first few profiles (the golden test does the same)
    monkeypatch.setattr(argo, "ARGO_MAX_NEW_PER_RUN", fx.MAX_NEW_ARGO)
    monkeypatch.setattr(argo, "ARGO_BGC_MAX_NEW_PER_RUN", fx.MAX_NEW_ARGO_BGC)

    assert cli.main(["run", "--config", str(cfg_path), "--now", META["now"], "--products", PRODUCTS]) == 0
    text = capsys.readouterr().out
    assert "FAKE01" in text
    for name in PRODUCTS.split(","):
        assert f"{name} ok" in text, text
    folder = out / "FAKE01" / FOLDER
    expected = ["noaa_coastwatch/sst_mur/sst_mur_2026-11-29.csv",
                "noaa_coastwatch/chlorophyll_noaa20/chlorophyll_noaa20_2026-11-29.csv",
                "argo/argo_profiles_nearby_2026-11-29.csv", "argo/argo_profile_levels_nearby_2026-11-29.csv",
                "argo/argo_bgc_profiles_nearby_2026-11-29.csv", "argo/argo_bgc_profile_levels_nearby_2026-11-29.csv",
                "noaa_osmc/drifters/drifters_nearby_2026-11-29.csv", "README.txt"]
    for rel in expected:
        path = folder / rel
        assert path.exists(), rel
        if rel.endswith(".csv"):
            assert len(path.read_text().splitlines()) >= 2, f"{rel} has no data row"
    # `output.netcdf: true` built the files after the run; the netcdf command rebuilds them
    assert "netcdf ok: 5 file(s)" in text
    for f in (folder / "netcdf").glob("*.nc"):
        f.unlink()
    assert cli.main(["netcdf", "--config", str(cfg_path), "--products", PRODUCTS]) == 0
    names = sorted(p.name for p in (folder / "netcdf").glob("*.nc"))
    assert names == ["argo_FAKE01.nc", "argo_bgc_FAKE01.nc", "chlorophyll_noaa20_FAKE01.nc", "drifters_FAKE01.nc", "sst_mur_FAKE01.nc"]
