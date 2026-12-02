import csv
import subprocess
import sys
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

import pytest

from ad_aggregator import cli
from ad_aggregator.cli import EXIT_ERROR, EXIT_OK, main
from ad_aggregator.writer import CPA_FILENAME, CTR_FILENAME, OUTPUT_HEADER

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
GOLDEN_INPUT = FIXTURES / "golden_input.csv"


@pytest.fixture
def force_parallel(monkeypatch):
    monkeypatch.setattr(cli, "PARALLEL_MIN_BYTES", 0)


def run_main(input_path, output_dir, *extra):
    return main(["--input", str(input_path), "--output", str(output_dir), *extra])


# --- end-to-end ----------------------------------------------------------------


@pytest.mark.parametrize("workers", ["1", "4"])
def test_golden_files(tmp_path, workers, force_parallel):
    assert run_main(GOLDEN_INPUT, tmp_path, "--workers", workers) == EXIT_OK

    assert (tmp_path / CTR_FILENAME).read_bytes() == (FIXTURES / "golden_top10_ctr.csv").read_bytes()
    assert (tmp_path / CPA_FILENAME).read_bytes() == (FIXTURES / "golden_top10_cpa.csv").read_bytes()


def test_summary_reports_rows_skips_and_mode(tmp_path, capsys, force_parallel):
    run_main(GOLDEN_INPUT, tmp_path, "--workers", "2")

    err = capsys.readouterr().err
    assert "rows: 16 valid, 2 skipped" in err
    assert "skipped by reason: field_count=1, invalid_integer=1" in err
    assert "CMP099,2025-01-02,abc,1,1.00,1" in err
    assert "campaigns: 14" in err
    assert "mode: parallel (2 workers)" in err
    assert "peak RSS: main" in err
    assert "largest worker" in err


def test_small_file_uses_sequential_path(tmp_path, capsys):
    run_main(GOLDEN_INPUT, tmp_path, "--workers", "4")

    err = capsys.readouterr().err
    assert "mode: sequential" in err
    assert "largest worker" not in err


def test_top_option_limits_rows(tmp_path):
    run_main(GOLDEN_INPUT, tmp_path, "--top", "3")

    lines = (tmp_path / CTR_FILENAME).read_text().splitlines()
    assert [line.split(",")[0] for line in lines[1:]] == ["CMP004", "CMP014", "CMP010"]


@pytest.mark.parametrize("workers", ["1", "3"])
def test_sequential_and_parallel_outputs_identical(make_csv, tmp_path, workers, force_parallel):
    path = make_csv(n_rows=20_000, seed=7, malformed_rate=0.01, crlf=True)
    run_main(path, tmp_path / "out1", "--workers", "1")
    run_main(path, tmp_path / workers, "--workers", workers)

    for name in (CTR_FILENAME, CPA_FILENAME):
        assert (tmp_path / "out1" / name).read_bytes() == (tmp_path / workers / name).read_bytes()


def test_zero_valid_rows_writes_header_only(make_csv, tmp_path, capsys):
    path = make_csv(["CMP001,2025-01-01,abc,1,1.00,1"])

    assert run_main(path, tmp_path) == EXIT_OK

    header = ",".join(OUTPUT_HEADER) + "\n"
    assert (tmp_path / CTR_FILENAME).read_text() == header
    assert (tmp_path / CPA_FILENAME).read_text() == header
    assert "warning: no valid rows" in capsys.readouterr().err


def test_long_samples_are_truncated(make_csv, tmp_path, capsys):
    path = make_csv(["CMP001," + "x" * 1000])

    run_main(path, tmp_path)

    sample_lines = [line for line in capsys.readouterr().err.splitlines() if line.startswith("  CMP001")]
    assert len(sample_lines) == 1
    assert len(sample_lines[0]) == 2 + cli.MAX_SAMPLE_CHARS + 3


# --- reference cross-check -----------------------------------------------------


def reference_outputs(path, k=10):
    """Naive independent implementation: csv.DictReader, Decimal arithmetic, sorted()."""
    totals = defaultdict(lambda: [0, 0, Decimal(0), 0])
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            try:
                values = [int(row["impressions"]), int(row["clicks"]), Decimal(row["spend"]), int(row["conversions"])]
            except (TypeError, ValueError, ArithmeticError):
                continue
            if not row["campaign_id"] or values[0] < 0 or values[2] < 0:
                continue
            for i, value in enumerate(values):
                totals[row["campaign_id"]][i] += value

    def fmt(value, places):
        return "" if value is None else str(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))

    with localcontext() as ctx:
        ctx.prec = 60
        metrics = {
            cid: (
                Decimal(t[1]) / Decimal(t[0]) if t[0] else None,
                t[2] / Decimal(t[3]) if t[3] else None,
            )
            for cid, t in totals.items()
        }
        by_ctr = sorted((cid for cid in totals if metrics[cid][0] is not None), key=lambda c: (-metrics[c][0], c))
        by_cpa = sorted((cid for cid in totals if metrics[cid][1] is not None), key=lambda c: (metrics[c][1], c))

        def render(ids):
            lines = [",".join(OUTPUT_HEADER)]
            for cid in ids[:k]:
                imp, clicks, spend, conv = totals[cid]
                ctr, cpa = metrics[cid]
                lines.append(f"{cid},{imp},{clicks},{fmt(spend, 2)},{conv},{fmt(ctr, 4)},{fmt(cpa, 2)}")
            return "\n".join(lines) + "\n"

        return render(by_ctr), render(by_cpa)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_matches_reference_implementation(make_csv, tmp_path, seed, force_parallel):
    path = make_csv(n_rows=5_000, seed=seed, malformed_rate=0.02)
    expected_ctr, expected_cpa = reference_outputs(path)

    assert run_main(path, tmp_path, "--workers", "4") == EXIT_OK

    assert (tmp_path / CTR_FILENAME).read_text() == expected_ctr
    assert (tmp_path / CPA_FILENAME).read_text() == expected_cpa


def test_reference_agrees_with_golden_files():
    expected_ctr, expected_cpa = reference_outputs(GOLDEN_INPUT)

    assert expected_ctr == (FIXTURES / "golden_top10_ctr.csv").read_text()
    assert expected_cpa == (FIXTURES / "golden_top10_cpa.csv").read_text()


# --- errors and exit codes -----------------------------------------------------


def test_missing_input_file(tmp_path, capsys):
    assert run_main(tmp_path / "missing.csv", tmp_path / "out") == EXIT_ERROR

    err = capsys.readouterr().err
    assert err.startswith("error: input file not found")
    assert "Traceback" not in err
    assert not (tmp_path / "out").exists()


def test_input_is_directory(tmp_path, capsys):
    assert run_main(tmp_path, tmp_path / "out") == EXIT_ERROR
    assert "not a file" in capsys.readouterr().err


def test_bad_header(make_csv, tmp_path, capsys):
    path = tmp_path / "bad.csv"
    path.write_text("campaign_id,date,impressions\nCMP001,2025-01-01,1\n")

    assert run_main(path, tmp_path / "out") == EXIT_ERROR
    assert "missing required columns: clicks, spend, conversions" in capsys.readouterr().err


def test_empty_input(tmp_path, capsys):
    path = tmp_path / "empty.csv"
    path.write_text("")

    assert run_main(path, tmp_path / "out") == EXIT_ERROR
    assert "empty" in capsys.readouterr().err


def test_unwritable_output(tmp_path, capsys):
    not_a_dir = tmp_path / "file"
    not_a_dir.write_text("")

    assert run_main(GOLDEN_INPUT, not_a_dir) == EXIT_ERROR
    assert "cannot write results" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["--workers", "0"],
        ["--workers", "abc"],
        ["--top", "0"],
        ["--top", "-1"],
        [],
    ],
)
def test_bad_arguments_exit_2(tmp_path, args, capsys):
    argv = ["--input", str(GOLDEN_INPUT), "--output", str(tmp_path), *args]
    if not args:
        argv = ["--input", str(GOLDEN_INPUT)]  # missing --output

    with pytest.raises(SystemExit) as excinfo:
        main(argv)

    assert excinfo.value.code == 2
    assert "usage:" in capsys.readouterr().err


def test_keyboard_interrupt_exits_130(monkeypatch, tmp_path, capsys):
    def interrupt(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "aggregate_file", interrupt)

    assert run_main(GOLDEN_INPUT, tmp_path) == cli.EXIT_INTERRUPTED
    assert capsys.readouterr().err == "interrupted\n"


# --- entry point ---------------------------------------------------------------


def test_entry_point_script(tmp_path):
    completed = subprocess.run(
        [sys.executable, "aggregator.py", "--input", str(GOLDEN_INPUT), "--output", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == EXIT_OK, completed.stderr
    assert (tmp_path / CTR_FILENAME).read_bytes() == (FIXTURES / "golden_top10_ctr.csv").read_bytes()


def test_entry_point_missing_file_exit_code(tmp_path):
    completed = subprocess.run(
        [sys.executable, "aggregator.py", "--input", "missing.csv", "--output", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == EXIT_ERROR
    assert completed.stderr == "error: input file not found: missing.csv\n"
