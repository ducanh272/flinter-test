from collections import Counter

import pytest

from ad_aggregator import parallel
from ad_aggregator.aggregator import MAX_SAMPLES, AggregationResult, CampaignStats, aggregate_file
from ad_aggregator.errors import InputFileError
from ad_aggregator.parallel import aggregate_chunk, aggregate_parallel, chunk_boundaries
from ad_aggregator.reader import read_header
from tests.data_gen import HEADER, generate_lines


def assert_valid_chunks(path, data_start, chunks):
    """Ranges are non-empty, contiguous, cover [data_start, size) exactly, and start at line starts."""
    content = path.read_bytes()
    assert chunks, "expected at least one chunk"
    assert chunks[0][0] == data_start
    assert chunks[-1][1] == len(content)
    for (lo, hi), (next_lo, _) in zip(chunks, chunks[1:]):
        assert hi == next_lo
    for lo, hi in chunks:
        assert lo < hi
        assert content[lo - 1 : lo] == b"\n"
    assert b"".join(content[lo:hi] for lo, hi in chunks) == content[data_start:]


# --- chunk_boundaries ----------------------------------------------------------


@pytest.mark.parametrize("crlf", [False, True])
@pytest.mark.parametrize("trailing_newline", [True, False])
@pytest.mark.parametrize("n_chunks", [1, 2, 3, 7, 32])
def test_chunk_boundaries_cover_data_at_line_starts(make_csv, crlf, trailing_newline, n_chunks):
    path = make_csv(n_rows=200, crlf=crlf, trailing_newline=trailing_newline)
    _, data_start = read_header(path)

    chunks = chunk_boundaries(path, data_start, n_chunks)

    assert_valid_chunks(path, data_start, chunks)
    assert len(chunks) <= n_chunks


def test_chunk_boundaries_fewer_lines_than_chunks(make_csv):
    path = make_csv(n_rows=3)
    _, data_start = read_header(path)

    chunks = chunk_boundaries(path, data_start, 32)

    assert_valid_chunks(path, data_start, chunks)
    assert len(chunks) <= 3


def test_chunk_boundaries_very_long_line(make_csv):
    long_line = "CMP001,2025-01-01,1,0,1.00,0," + "x" * 10_000
    path = make_csv(["CMP001,2025-01-01,1,0,1.00,0", long_line, "CMP002,2025-01-01,1,0,1.00,0"])
    _, data_start = read_header(path)

    chunks = chunk_boundaries(path, data_start, 8)

    assert_valid_chunks(path, data_start, chunks)
    assert len(chunks) <= 3


def test_chunk_boundaries_header_only(make_csv):
    path = make_csv([])
    _, data_start = read_header(path)

    assert chunk_boundaries(path, data_start, 8) == []


def test_chunk_boundaries_missing_file(tmp_path):
    with pytest.raises(InputFileError):
        chunk_boundaries(tmp_path / "missing.csv", 0, 4)


# --- aggregate_chunk -----------------------------------------------------------


def test_aggregate_chunk_counts_quoted_field_and_invalid_encoding(tmp_path):
    path = tmp_path / "mixed.csv"
    path.write_bytes(
        b"campaign_id,date,impressions,clicks,spend,conversions\r\n"
        b"CMP001,2025-01-01,100,5,1.50,1\r\n"
        b'"CMP002",2025-01-01,100,5,1.50,1\r\n'
        b"CMP\xff,2025-01-01,100,5,1.50,1\r\n"
        b"\r\n"
        b"CMP001,2025-01-02,50,1,0.50,0\r\n"
    )
    idx, data_start = read_header(path)

    result = aggregate_chunk(path, data_start, path.stat().st_size, idx)

    assert result.stats == {"CMP001": CampaignStats(150, 6, 2_000_000, 1)}
    assert result.skipped == Counter(quoted_field=1, invalid_encoding=1)
    assert result.samples[0] == '"CMP002",2025-01-01,100,5,1.50,1'
    assert result.rows_read == 2


def test_aggregate_chunk_reads_only_its_range(make_csv):
    path = make_csv(["CMP001,2025-01-01,1,0,1.00,0", "CMP002,2025-01-01,2,0,2.00,0", "CMP003,2025-01-01,3,0,3.00,0"])
    idx, data_start = read_header(path)
    second_line_start = data_start + len("CMP001,2025-01-01,1,0,1.00,0\n")
    third_line_start = second_line_start + len("CMP002,2025-01-01,2,0,2.00,0\n")

    result = aggregate_chunk(path, second_line_start, third_line_start, idx)

    assert list(result.stats) == ["CMP002"]


def test_aggregate_chunk_missing_file(tmp_path, make_csv):
    idx, _ = read_header(make_csv([]))

    with pytest.raises(InputFileError):
        aggregate_chunk(tmp_path / "missing.csv", 0, 10, idx)


# --- aggregate_parallel --------------------------------------------------------


@pytest.fixture(scope="module")
def equivalence_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("equivalence") / "data.csv"
    lines = generate_lines(50_000, seed=42, malformed_rate=0.01)
    path.write_bytes(("\r\n".join([HEADER, *lines]) + "\r\n").encode())
    idx, data_start = read_header(path)
    return path, idx, data_start, aggregate_file(path, idx, data_start)


@pytest.mark.parametrize("workers", [1, 2, 3, 4, 8])
def test_aggregate_parallel_matches_sequential(equivalence_file, workers):
    path, idx, data_start, expected = equivalence_file

    result = aggregate_parallel(path, idx, data_start, workers)

    assert result.stats == expected.stats
    assert result.skipped == expected.skipped
    assert result.rows_read == expected.rows_read
    assert len(result.samples) == MAX_SAMPLES
    assert sum(expected.skipped.values()) > MAX_SAMPLES
    assert len(expected.stats) == 50


def test_aggregate_parallel_header_only(make_csv):
    path = make_csv([])
    idx, data_start = read_header(path)

    assert aggregate_parallel(path, idx, data_start, 4) == AggregationResult()


def test_aggregate_parallel_propagates_worker_failure(make_csv, tmp_path, monkeypatch):
    path = make_csv(n_rows=10)
    idx, data_start = read_header(path)
    missing = tmp_path / "missing.csv"
    # The parent sees valid chunks, but every worker fails to open the file.
    monkeypatch.setattr(parallel, "chunk_boundaries", lambda *_: [(0, 10), (10, 20)])

    with pytest.raises(InputFileError, match="missing.csv"):
        aggregate_parallel(missing, idx, data_start, 2)
