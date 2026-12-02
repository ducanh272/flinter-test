"""Parallel aggregation over newline-aligned byte ranges of the input file.

Workers split lines with str.split(",") rather than csv.reader: byte-range
splitting cannot guarantee whole quoted records, so any line containing a
double quote is counted as malformed (reason "quoted_field") instead of being
mis-parsed. The sequential path (--workers 1) keeps full RFC 4180 parsing.
"""

from __future__ import annotations

import os
import signal
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from ad_aggregator.aggregator import AggregationResult, merge
from ad_aggregator.errors import InputFileError
from ad_aggregator.reader import ColumnIndex

# More chunks than workers balances load and keeps the slowest chunk short.
CHUNKS_PER_WORKER = 4

ByteRange = tuple[int, int]


def chunk_boundaries(path: str | Path, start: int, n_chunks: int) -> list[ByteRange]:
    """Split [start, file size) into up to n_chunks ranges, each starting at a line start.

    Every line belongs to exactly one range. Empty ranges are dropped, so a
    file with fewer lines than n_chunks yields fewer ranges.
    """
    try:
        size = os.path.getsize(path)
        if start >= size:
            return []
        span = size - start
        boundaries = [start]
        with open(path, "rb") as f:
            for i in range(1, n_chunks):
                split_point = start + span * i // n_chunks
                # Reading from one byte earlier makes a split point that is already
                # at a line start stay there instead of skipping a whole line.
                f.seek(split_point - 1)
                f.readline()
                boundaries.append(min(f.tell(), size))
    except OSError as exc:
        raise InputFileError(f"cannot read input file {path}: {exc.strerror or exc}") from exc
    boundaries.append(size)
    return [(lo, hi) for lo, hi in zip(boundaries, boundaries[1:]) if lo < hi]


def aggregate_chunk(path: str | Path, start: int, end: int, idx: ColumnIndex) -> AggregationResult:
    """Worker: aggregate the lines that start within [start, end). Must stay top-level to be picklable."""
    result = AggregationResult()
    add = result.add
    skip = result.skip
    position = start
    try:
        with open(path, "rb") as f:
            f.seek(start)
            for raw in f:
                if position >= end:
                    break
                position += len(raw)
                try:
                    line = raw.decode("utf-8").rstrip("\r\n")
                except UnicodeDecodeError:
                    skip("invalid_encoding", raw.decode("utf-8", errors="replace").rstrip("\r\n"))
                    continue
                if not line:
                    continue
                if '"' in line:
                    skip("quoted_field", line)
                    continue
                add(line.split(","), idx)
    except OSError as exc:
        raise InputFileError(f"cannot read input file {path}: {exc.strerror or exc}") from exc
    return result


def _ignore_sigint() -> None:
    # Ctrl-C reaches the whole process group; only the parent handles it, so
    # workers do not each print a KeyboardInterrupt traceback.
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def aggregate_parallel(path: str | Path, idx: ColumnIndex, start: int, workers: int) -> AggregationResult:
    """Aggregate the data section with a process pool and merge the per-chunk results.

    If a worker fails or the run is interrupted, pending chunks are cancelled
    and the exception propagates to the caller.
    """
    chunks = chunk_boundaries(path, start, workers * CHUNKS_PER_WORKER)
    if not chunks:
        return AggregationResult()

    executor = ProcessPoolExecutor(max_workers=min(workers, len(chunks)), initializer=_ignore_sigint)
    try:
        futures = [executor.submit(aggregate_chunk, path, lo, hi, idx) for lo, hi in chunks]
        results = [future.result() for future in as_completed(futures)]
    except BaseException:
        executor.shutdown(wait=False, cancel_futures=True)
        raise
    executor.shutdown(wait=True)
    return merge(results)
