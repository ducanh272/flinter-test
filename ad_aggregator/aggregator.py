"""Per-campaign aggregation: accumulating rows, the sequential file path, and merging results."""

from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ad_aggregator.errors import InputFileError, MalformedRowError
from ad_aggregator.reader import ColumnIndex, parse_row

MAX_SAMPLES = 5


@dataclass(slots=True)
class CampaignStats:
    impressions: int = 0
    clicks: int = 0
    spend_micros: int = 0
    conversions: int = 0


@dataclass
class AggregationResult:
    """Totals per campaign plus bookkeeping about skipped rows.

    Instances are combined with merge(); summation is associative, so the order
    in which partial results arrive does not matter.
    """

    stats: dict[str, CampaignStats] = field(default_factory=dict)
    skipped: Counter[str] = field(default_factory=Counter)
    samples: list[str] = field(default_factory=list)
    rows_read: int = 0

    def add(self, fields: list[str], idx: ColumnIndex) -> None:
        """Parse one row and add it to the totals, or record it as skipped."""
        try:
            campaign_id, impressions, clicks, spend_micros, conversions = parse_row(fields, idx)
        except MalformedRowError as exc:
            self.skip(exc.reason, ",".join(fields))
            return

        stats = self.stats.get(campaign_id)
        if stats is None:
            stats = self.stats[campaign_id] = CampaignStats()
        stats.impressions += impressions
        stats.clicks += clicks
        stats.spend_micros += spend_micros
        stats.conversions += conversions
        self.rows_read += 1

    def skip(self, reason: str, sample: str) -> None:
        """Count a skipped row, keeping it as a sample while fewer than MAX_SAMPLES are stored."""
        self.skipped[reason] += 1
        if len(self.samples) < MAX_SAMPLES:
            self.samples.append(sample)


def is_blank(fields: list[str]) -> bool:
    """True for an empty line, as produced by csv.reader ([]) or str.split ([""])."""
    return not fields or fields == [""]


def aggregate(rows: Iterable[list[str]], idx: ColumnIndex) -> AggregationResult:
    """Aggregate an iterable of field lists. Blank rows are ignored and not counted."""
    result = AggregationResult()
    for fields in rows:
        if not is_blank(fields):
            result.add(fields, idx)
    return result


def aggregate_file(path: str | Path, idx: ColumnIndex, data_start: int) -> AggregationResult:
    """Sequential path: parse the whole data section with csv.reader (full RFC 4180 quoting)."""
    try:
        with open(path, "rb") as raw:
            raw.seek(data_start)
            text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
            return aggregate(csv.reader(text), idx)
    except UnicodeDecodeError as exc:
        raise InputFileError(f"input file is not valid UTF-8: {path}") from exc
    except csv.Error as exc:
        raise InputFileError(f"cannot parse input file {path}: {exc}") from exc
    except OSError as exc:
        raise InputFileError(f"cannot read input file {path}: {exc.strerror or exc}") from exc


def merge(results: Iterable[AggregationResult]) -> AggregationResult:
    """Sum partial results into a new AggregationResult. The inputs are not modified."""
    merged = AggregationResult()
    for result in results:
        for campaign_id, stats in result.stats.items():
            total = merged.stats.get(campaign_id)
            if total is None:
                total = merged.stats[campaign_id] = CampaignStats()
            total.impressions += stats.impressions
            total.clicks += stats.clicks
            total.spend_micros += stats.spend_micros
            total.conversions += stats.conversions
        merged.skipped.update(result.skipped)
        merged.samples.extend(result.samples)
        merged.rows_read += result.rows_read
    del merged.samples[MAX_SAMPLES:]
    return merged
