from collections import Counter
from pathlib import Path

import pytest

from ad_aggregator.aggregator import (
    MAX_SAMPLES,
    AggregationResult,
    CampaignStats,
    aggregate,
    aggregate_file,
    merge,
)
from ad_aggregator.errors import InputFileError
from ad_aggregator.reader import ColumnIndex, read_header

FIXTURES = Path(__file__).parent / "fixtures"
SMALL_CSV = FIXTURES / "small.csv"

INDEX = ColumnIndex(campaign_id=0, impressions=2, clicks=3, spend=4, conversions=5, field_count=6)

SMALL_EXPECTED_STATS = {
    "CMP001": CampaignStats(impressions=4500, clicks=150, spend_micros=45_500_000, conversions=17),
    "CMP002": CampaignStats(impressions=3000, clicks=50, spend_micros=29_990_000, conversions=0),
    "CMP003": CampaignStats(impressions=0, clicks=0, spend_micros=5_000_000, conversions=1),
}
SMALL_EXPECTED_SKIPPED = Counter(
    invalid_integer=1, field_count=1, empty_campaign_id=1, invalid_spend=1
)


def row(campaign_id, impressions, clicks, spend, conversions, date="2025-01-01"):
    return [campaign_id, date, str(impressions), str(clicks), spend, str(conversions)]


def bad_row(n):
    return [f"BAD{n}", "2025-01-01", "x", "1", "1.00", "1"]


# --- aggregate -----------------------------------------------------------------


def test_aggregate_sums_per_campaign_including_duplicate_dates():
    rows = [
        row("CMP001", 100, 5, "1.50", 1),
        row("CMP002", 200, 10, "2.00", 0),
        row("CMP001", 300, 15, "3.25", 2),
        row("CMP001", 50, 1, "0.25", 0),
    ]

    result = aggregate(rows, INDEX)

    assert result.stats == {
        "CMP001": CampaignStats(450, 21, 5_000_000, 3),
        "CMP002": CampaignStats(200, 10, 2_000_000, 0),
    }
    assert result.rows_read == 4
    assert result.skipped == Counter()
    assert result.samples == []


def test_aggregate_spend_accumulates_exactly():
    rows = [row("CMP001", 1, 0, "0.10", 0)] * 1000

    result = aggregate(rows, INDEX)

    assert result.stats["CMP001"].spend_micros == 100_000_000


def test_aggregate_counts_skips_by_reason_and_caps_samples():
    rows = [bad_row(n) for n in range(6)] + [["CMP001", "2025-01-01"]] + [row("CMP001", 10, 1, "1.00", 1)]

    result = aggregate(rows, INDEX)

    assert result.skipped == Counter(invalid_integer=6, field_count=1)
    assert sum(result.skipped.values()) == 7
    assert result.samples == [",".join(bad_row(n)) for n in range(MAX_SAMPLES)]
    assert result.rows_read == 1


def test_aggregate_ignores_blank_rows():
    rows = [[], [""], row("CMP001", 10, 1, "1.00", 1), []]

    result = aggregate(rows, INDEX)

    assert result.rows_read == 1
    assert result.skipped == Counter()


def test_aggregate_empty_input():
    result = aggregate([], INDEX)

    assert result == AggregationResult()


# --- aggregate_file ------------------------------------------------------------


def test_aggregate_file_small_fixture():
    idx, data_start = read_header(SMALL_CSV)

    result = aggregate_file(SMALL_CSV, idx, data_start)

    assert result.stats == SMALL_EXPECTED_STATS
    assert result.skipped == SMALL_EXPECTED_SKIPPED
    assert result.rows_read == 6
    assert len(result.samples) == 4


def test_aggregate_file_with_crlf_line_endings(tmp_path):
    crlf_path = tmp_path / "small_crlf.csv"
    crlf_path.write_bytes(SMALL_CSV.read_bytes().replace(b"\n", b"\r\n"))
    idx, data_start = read_header(crlf_path)

    result = aggregate_file(crlf_path, idx, data_start)

    assert result.stats == SMALL_EXPECTED_STATS
    assert result.skipped == SMALL_EXPECTED_SKIPPED


def test_aggregate_file_parses_quoted_fields(tmp_path):
    path = tmp_path / "quoted.csv"
    path.write_text(
        'campaign_id,date,impressions,clicks,spend,conversions\n"CMP001","2025-01-01","100","5","1.50","1"\n'
    )
    idx, data_start = read_header(path)

    result = aggregate_file(path, idx, data_start)

    assert result.stats == {"CMP001": CampaignStats(100, 5, 1_500_000, 1)}


def test_aggregate_file_header_only(tmp_path):
    path = tmp_path / "header_only.csv"
    path.write_text("campaign_id,date,impressions,clicks,spend,conversions\n")
    idx, data_start = read_header(path)

    assert aggregate_file(path, idx, data_start) == AggregationResult()


def test_aggregate_file_invalid_utf8_in_data(tmp_path):
    path = tmp_path / "bad_encoding.csv"
    path.write_bytes(b"campaign_id,date,impressions,clicks,spend,conversions\nCMP\xff,2025-01-01,1,1,1.00,1\n")
    idx, data_start = read_header(path)

    with pytest.raises(InputFileError, match="UTF-8"):
        aggregate_file(path, idx, data_start)


# --- merge ---------------------------------------------------------------------


def test_merge_empty():
    assert merge([]) == AggregationResult()


def test_merge_single_result_is_copied_not_shared():
    original = aggregate([row("CMP001", 10, 1, "1.00", 1)], INDEX)

    merged = merge([original])
    merged.stats["CMP001"].impressions += 1

    assert merged.rows_read == 1
    assert original.stats["CMP001"].impressions == 10


def test_merge_any_split_and_order_equals_whole():
    rows = [
        row("CMP001", 100, 5, "1.50", 1),
        bad_row(1),
        row("CMP002", 200, 10, "2.00", 0),
        row("CMP001", 300, 15, "3.25", 2),
        bad_row(2),
        row("CMP003", 0, 0, "0.99", 4),
        row("CMP002", 50, 1, "0.25", 0),
    ]
    whole = aggregate(rows, INDEX)
    parts = [aggregate(rows[:2], INDEX), aggregate(rows[2:5], INDEX), aggregate(rows[5:], INDEX)]

    for ordering in (parts, parts[::-1]):
        merged = merge(ordering)
        assert merged.stats == whole.stats
        assert merged.skipped == whole.skipped
        assert merged.rows_read == whole.rows_read
        assert sorted(merged.samples) == sorted(whole.samples)


def test_merge_caps_samples():
    parts = [aggregate([bad_row(n) for n in range(4)], INDEX) for _ in range(3)]

    merged = merge(parts)

    assert len(merged.samples) == MAX_SAMPLES
    assert merged.skipped == Counter(invalid_integer=12)
