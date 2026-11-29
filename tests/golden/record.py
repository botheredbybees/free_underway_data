"""Record real server responses once, for the golden test (needs the internet).

    LEGACY_SIDECAR_DIR=<directory holding satellite_and_argo_sidecars.py> .venv/bin/python tests/golden/record.py

It runs the LEGACY script's own `run` for the five products that fetch over the network (sst_mur, chlorophyll_noaa20, argo,
argo_bgc, drifters) with a Net whose `get` stores each URL's answer text in responses/<sha1 of the url>.txt, and writes
responses/index.json (url -> file, or url -> the error text for an HTTP 400/404) and responses/meta.json (the fixed `now`, the
position(s) used, what was tried). Sea ice (a synthetic grid) and the Copernicus products (faked) are not recorded.

The position is chosen by trying candidates until core Argo, Argo BGC and drifters each have at least one new row. If no single
position has all three, two positions are recorded and the test runs both in sequence into the same tree and state."""
import datetime as dt
import itertools
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from golden import fixtures as fx  # noqa: E402

CANDIDATES = [(-45.0, 150.0), (-50.0, 145.0), (-42.0, 148.0), (-55.0, 150.0), (-35.0, 160.0),
              (-60.0, 140.0), (-40.0, 140.0), (-45.0, 170.0), (-50.0, 120.0), (-55.0, 80.0), (-35.0, 110.0), (-48.0, 60.0),
              (-40.0, 20.0), (-30.0, 150.0), (-45.0, 100.0)]
NET_PRODUCTS = ["sst_mur", "chlorophyll_noaa20", "argo", "argo_bgc", "drifters"]
COUNTED = {"argo": "argo/argo_profiles_nearby_", "argo_bgc": "argo/argo_bgc_profiles_nearby_",
           "drifters": "noaa_osmc/drifters/drifters_nearby_"}


def make_recorder(legacy, store, gaps):
    class Recorder(legacy.Net):
        def get(self, url):
            try:
                r = super().get(url)
            except legacy.ProductError as e:
                text = str(e)
                if text.startswith(("HTTP 404", "HTTP 400")):
                    store[url] = {"error": text}
                else:
                    gaps.append(f"{url[:100]}: {text}")
                raise
            store[url] = {"text": r.text}
            return r
    return Recorder()


def count_rows(folder):
    counts = {}
    for key, prefix in COUNTED.items():
        d = Path(folder) / Path(prefix).parent
        n = 0
        if d.is_dir():
            for p in d.glob(Path(prefix).name + "*.csv"):
                n += max(len(p.read_text().splitlines()) - 1, 0)
        counts[key] = n
    return counts


def run_positions(legacy, now, positions, store, gaps):
    """The legacy `run` for each position in turn, one tree and one state. Returns (row counts, results per position)."""
    tmp = Path(tempfile.mkdtemp(prefix="golden_rec_"))
    try:
        state, results = {}, []
        for lat, lon in positions:
            fx.write_position_csv(tmp / fx.VOYAGE, now, lat, lon)
            results.append(legacy.run(now, fx.VOYAGE, str(tmp), NET_PRODUCTS, state, cache_dir=str(tmp / "cache"),
                                      net=make_recorder(legacy, store, gaps)))
        return count_rows(tmp / fx.VOYAGE / legacy.OUT_DIRNAME), results
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    legacy_dir = os.environ.get("LEGACY_SIDECAR_DIR")
    if not legacy_dir:
        sys.exit("set LEGACY_SIDECAR_DIR to the directory holding satellite_and_argo_sidecars.py")
    legacy = fx.load_legacy(legacy_dir)
    legacy.ARGO_MAX_NEW_PER_RUN, legacy.ARGO_BGC_MAX_NEW_PER_RUN = fx.MAX_NEW_ARGO, fx.MAX_NEW_ARGO_BGC
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    tried = {}
    for pos in CANDIDATES:
        counts, results = run_positions(legacy, now, [pos], {}, [])
        tried[f"{pos[0]},{pos[1]}"] = {"rows": counts, "results": results[0]}
        print(pos, counts, flush=True)
    complete = [p for p in CANDIDATES if all(tried[f"{p[0]},{p[1]}"]["rows"][k] for k in COUNTED)]
    chosen = None
    if complete:
        chosen = [complete[0]]
    else:
        # two positions covering all three, in candidate order; their rows are added by running them in sequence below
        for a, b in itertools.combinations(CANDIDATES, 2):
            if all(tried[f"{a[0]},{a[1]}"]["rows"][k] or tried[f"{b[0]},{b[1]}"]["rows"][k] for k in COUNTED):
                chosen = [a, b]
                break
    if chosen is None:
        sys.exit("no single position or pair of candidates has core Argo, BGC and drifters all with rows: see the counts above")
    store, gaps = {}, []
    counts, results = run_positions(legacy, now, chosen, store, gaps)
    print("chosen", chosen, counts)
    if not all(counts[k] for k in COUNTED):
        sys.exit(f"the final run in sequence lost a product: {counts} (the servers' data changed between runs?)")
    if fx.RESPONSES.exists():
        shutil.rmtree(fx.RESPONSES)
    fx.RESPONSES.mkdir(parents=True)
    index = {}
    for url, entry in sorted(store.items()):
        if "error" in entry:
            index[url] = entry
            continue
        name = fx.url_file(url)
        with open(fx.RESPONSES / name, "w", newline="", encoding="utf-8") as f:
            f.write(entry["text"])
        index[url] = {"file": name}
    (fx.RESPONSES / "index.json").write_text(json.dumps(index, indent=1, sort_keys=True) + "\n")
    meta = {"now": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "positions": [list(p) for p in chosen], "voyage": fx.VOYAGE,
            "max_new_argo": fx.MAX_NEW_ARGO, "max_new_argo_bgc": fx.MAX_NEW_ARGO_BGC, "products_recorded": NET_PRODUCTS,
            "rows_in_the_recorded_run": counts, "results": results, "candidates_tried": tried, "gaps": gaps}
    (fx.RESPONSES / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    size = sum(p.stat().st_size for p in fx.RESPONSES.iterdir())
    print(f"recorded {len(index)} urls, {size / 1024:.0f} KB in {fx.RESPONSES}; gaps: {gaps or 'none'}")


if __name__ == "__main__":
    main()
