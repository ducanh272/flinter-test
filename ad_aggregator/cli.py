"""Command-line entry point: parse options, run the aggregation, rank, write, and report."""

from __future__ import annotations

import argparse
import os
import resource
import sys
import time
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from ad_aggregator.aggregator import AggregationResult, aggregate_file
from ad_aggregator.errors import AggregatorError
from ad_aggregator.parallel import aggregate_parallel
from ad_aggregator.ranking import top_by_cpa, top_by_ctr
from ad_aggregator.reader import read_header
from ad_aggregator.writer import write_results

# Below this size, process start-up costs more than parallelism saves.
PARALLEL_MIN_BYTES = 32 * 1024 * 1024

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130

MAX_SAMPLE_CHARS = 200


def positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value}")
    return value


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="aggregator.py",
        description="Aggregate ad performance data per campaign and write the top campaigns by CTR and CPA.",
    )
    parser.add_argument("--input", required=True, type=Path, help="input CSV file")
    parser.add_argument("--output", required=True, type=Path, help="directory for top10_ctr.csv and top10_cpa.csv")
    parser.add_argument("--top", type=positive_int, default=10, help="campaigns per list (default: 10)")
    parser.add_argument(
        "--workers",
        type=positive_int,
        default=os.cpu_count() or 1,
        help="worker processes (default: CPU count; 1 = sequential with full CSV quoting support)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    started = time.perf_counter()
    try:
        return run(args, started)
    except AggregatorError as exc:
        print(f"error: {exc}", file=sys.stderr)
    except BrokenProcessPool:
        print("error: a worker process terminated unexpectedly", file=sys.stderr)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
    return EXIT_ERROR


def run(args: argparse.Namespace, started: float) -> int:
    idx, data_start = read_header(args.input)

    parallel = args.workers > 1 and os.path.getsize(args.input) >= PARALLEL_MIN_BYTES
    if parallel:
        result = aggregate_parallel(args.input, idx, data_start, args.workers)
    else:
        result = aggregate_file(args.input, idx, data_start)

    ctr_path, cpa_path = write_results(
        args.output,
        top_by_ctr(result.stats, args.top),
        top_by_cpa(result.stats, args.top),
    )

    print_summary(result, args.workers if parallel else None, time.perf_counter() - started, (ctr_path, cpa_path))
    return EXIT_OK


def print_summary(
    result: AggregationResult, parallel: int | None, elapsed: float, outputs: tuple[Path, Path]
) -> None:
    """Report the run on stderr. `parallel` is the worker count, or None for the sequential path."""
    mode = f"parallel ({parallel} workers)" if parallel else "sequential"
    def log(line: str = "") -> None:
        print(line, file=sys.stderr)

    skipped_total = sum(result.skipped.values())
    log(f"rows: {result.rows_read} valid, {skipped_total} skipped")
    if skipped_total:
        log("skipped by reason: " + ", ".join(f"{reason}={count}" for reason, count in sorted(result.skipped.items())))
        log("sample skipped rows:")
        for sample in result.samples:
            log(f"  {_truncate(sample)}")
    if result.rows_read == 0:
        log("warning: no valid rows; output files contain only the header")
    log(f"campaigns: {len(result.stats)}")
    log(f"mode: {mode}")
    log(f"elapsed: {elapsed:.2f}s")
    rss = f"peak RSS: main {_peak_rss_mb(resource.RUSAGE_SELF):.1f}MB"
    if parallel:
        rss += f", largest worker {_peak_rss_mb(resource.RUSAGE_CHILDREN):.1f}MB"
    log(rss)
    log(f"outputs: {outputs[0]}, {outputs[1]}")


def _truncate(text: str) -> str:
    return text if len(text) <= MAX_SAMPLE_CHARS else text[:MAX_SAMPLE_CHARS] + "..."


def _peak_rss_mb(who: int) -> float:
    # ru_maxrss is in bytes on macOS and in kilobytes on Linux.
    max_rss = resource.getrusage(who).ru_maxrss
    bytes_used = max_rss if sys.platform == "darwin" else max_rss * 1024
    return bytes_used / (1024 * 1024)
