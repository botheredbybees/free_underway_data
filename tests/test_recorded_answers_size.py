"""tests/golden/responses holds recorded public server answers, replayed by the golden tests only. They must not grow unnoticed."""
import pathlib

RESPONSES = pathlib.Path(__file__).resolve().parent / "golden" / "responses"
MAX_RECORDED_BYTES = 300_000          # tests/golden/README.txt states the same figure; the files held about 250,000 when it was set


def test_the_recorded_answers_stay_small():
    total = sum(p.stat().st_size for p in RESPONSES.rglob("*") if p.is_file())
    assert total <= MAX_RECORDED_BYTES, (
        f"tests/golden/responses holds {total} bytes, more than the {MAX_RECORDED_BYTES} that tests/golden/README.txt states. "
        "The recorded public answers are for the tests only: record fewer, or raise the limit here and in the README on purpose.")


def test_the_golden_readme_states_the_same_limit():
    text = (RESPONSES.parent / "README.txt").read_text()
    assert f"{MAX_RECORDED_BYTES:,}" in text, "update the size limit in tests/golden/README.txt"
