import os
from fractions import Fraction

import pytest

from ad_aggregator.aggregator import CampaignStats
from ad_aggregator.errors import OutputError
from ad_aggregator.writer import (
    CPA_FILENAME,
    CTR_FILENAME,
    OUTPUT_HEADER,
    format_fraction,
    format_row,
    write_csv,
    write_results,
)

HEADER_LINE = "campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA\n"


# --- format_fraction -----------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "places", "expected"),
    [
        (Fraction(5, 100_000), 4, "0.0001"),  # exactly half: rounds up
        (Fraction(4999, 100_000_000), 4, "0.0000"),  # just below half
        (Fraction(15, 100_000), 4, "0.0002"),  # half-up, not banker's rounding
        (Fraction(1, 40), 4, "0.0250"),  # trailing zeros kept
        (Fraction(1, 3), 4, "0.3333"),
        (Fraction(2, 3), 4, "0.6667"),
        (Fraction(0), 4, "0.0000"),
        (Fraction(2), 4, "2.0000"),
        (Fraction(1005, 1000), 2, "1.01"),  # 1.005 rounds up (float would give 1.00)
        (Fraction(1004999, 1_000_000), 2, "1.00"),
        (Fraction(25, 10), 2, "2.50"),
        (Fraction(125, 1000), 2, "0.13"),
        (Fraction(10, 3), 2, "3.33"),
        (Fraction(99999, 10000), 2, "10.00"),  # carry into the integer part
        (Fraction(12_500_500_000, 1_000_000), 2, "12500.50"),
        (Fraction(7, 2), 0, "4"),
    ],
)
def test_format_fraction_half_up(value, places, expected):
    assert format_fraction(value, places) == expected


def test_format_fraction_none_is_empty():
    assert format_fraction(None, 2) == ""


# --- format_row ----------------------------------------------------------------


def test_format_row_matches_spec_example():
    stats = CampaignStats(impressions=125000, clicks=6250, spend_micros=12_500_500_000, conversions=625)

    assert format_row("CMP042", stats) == [
        "CMP042",
        "125000",
        "6250",
        "12500.50",
        "625",
        "0.0500",
        "20.00",
    ]


def test_format_row_zero_conversions_has_empty_cpa():
    stats = CampaignStats(impressions=1000, clicks=10, spend_micros=5_000_000, conversions=0)

    assert format_row("CMP001", stats)[-2:] == ["0.0100", ""]


def test_format_row_zero_impressions_has_empty_ctr():
    stats = CampaignStats(impressions=0, clicks=0, spend_micros=5_000_000, conversions=1)

    assert format_row("CMP001", stats)[-2:] == ["", "5.00"]


# --- write_csv / write_results -------------------------------------------------


def test_output_header_order():
    assert ",".join(OUTPUT_HEADER) + "\n" == HEADER_LINE


def test_write_results_creates_directory_and_files(tmp_path):
    output_dir = tmp_path / "nested" / "results"
    a = CampaignStats(impressions=1000, clicks=50, spend_micros=10_500_000, conversions=5)
    b = CampaignStats(impressions=2000, clicks=40, spend_micros=20_000_000, conversions=0)

    ctr_path, cpa_path = write_results(output_dir, [("CMP001", a), ("CMP002", b)], [("CMP001", a)])

    assert ctr_path == output_dir / CTR_FILENAME
    assert cpa_path == output_dir / CPA_FILENAME
    assert ctr_path.read_text() == (
        HEADER_LINE
        + "CMP001,1000,50,10.50,5,0.0500,2.10\n"
        + "CMP002,2000,40,20.00,0,0.0200,\n"
    )
    assert cpa_path.read_text() == HEADER_LINE + "CMP001,1000,50,10.50,5,0.0500,2.10\n"
    assert sorted(p.name for p in output_dir.iterdir()) == [CPA_FILENAME, CTR_FILENAME]


def test_write_results_empty_lists_write_header_only(tmp_path):
    ctr_path, cpa_path = write_results(tmp_path, [], [])

    assert ctr_path.read_text() == HEADER_LINE
    assert cpa_path.read_text() == HEADER_LINE


def test_write_results_overwrites_existing_files(tmp_path):
    (tmp_path / CTR_FILENAME).write_text("old\n")

    write_results(tmp_path, [], [])

    assert (tmp_path / CTR_FILENAME).read_text() == HEADER_LINE


def failing_rows():
    yield ["CMP001", "1", "1", "1.00", "1", "1.0000", "1.00"]
    raise RuntimeError("disk full")


def test_write_csv_failure_leaves_no_partial_file(tmp_path):
    path = tmp_path / CTR_FILENAME

    with pytest.raises(RuntimeError):
        write_csv(path, failing_rows())

    assert list(tmp_path.iterdir()) == []


def test_write_csv_failure_keeps_previous_file(tmp_path):
    path = tmp_path / CTR_FILENAME
    path.write_text("previous\n")

    with pytest.raises(RuntimeError):
        write_csv(path, failing_rows())

    assert path.read_text() == "previous\n"
    assert [p.name for p in tmp_path.iterdir()] == [CTR_FILENAME]


def test_write_results_output_path_is_a_file(tmp_path):
    not_a_dir = tmp_path / "results"
    not_a_dir.write_text("")

    with pytest.raises(OutputError, match="cannot write results"):
        write_results(not_a_dir, [], [])


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores permissions")
def test_write_results_unwritable_directory(tmp_path):
    output_dir = tmp_path / "locked"
    output_dir.mkdir()
    output_dir.chmod(0o500)
    try:
        with pytest.raises(OutputError):
            write_results(output_dir, [], [])
    finally:
        output_dir.chmod(0o700)
