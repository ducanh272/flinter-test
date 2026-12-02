"""Formatting and atomic CSV output for the ranked campaign lists."""

from __future__ import annotations

import csv
import os
from collections.abc import Iterable
from fractions import Fraction
from pathlib import Path

from ad_aggregator.aggregator import CampaignStats
from ad_aggregator.errors import OutputError
from ad_aggregator.ranking import RankedCampaign, cpa, ctr
from ad_aggregator.reader import MICROS_PER_UNIT

OUTPUT_HEADER = [
    "campaign_id",
    "total_impressions",
    "total_clicks",
    "total_spend",
    "total_conversions",
    "CTR",
    "CPA",
]
CTR_FILENAME = "top10_ctr.csv"
CPA_FILENAME = "top10_cpa.csv"

MONEY_PLACES = 2
CTR_PLACES = 4


def format_fraction(value: Fraction | None, places: int) -> str:
    """Round a non-negative exact value half-up to `places` decimals; None becomes "".

    Rounding uses integer arithmetic on the exact fraction, so a value exactly
    halfway (e.g. 1.005) always rounds up, with no intermediate precision limit.
    """
    if value is None:
        return ""
    scale = 10**places
    # floor(value * scale + 1/2), computed on integers.
    scaled = (2 * value.numerator * scale + value.denominator) // (2 * value.denominator)
    whole, fraction = divmod(scaled, scale)
    if places == 0:
        return str(whole)
    return f"{whole}.{fraction:0{places}d}"


def format_row(campaign_id: str, stats: CampaignStats) -> list[str]:
    return [
        campaign_id,
        str(stats.impressions),
        str(stats.clicks),
        format_fraction(Fraction(stats.spend_micros, MICROS_PER_UNIT), MONEY_PLACES),
        str(stats.conversions),
        format_fraction(ctr(stats), CTR_PLACES),
        format_fraction(cpa(stats), MONEY_PLACES),
    ]


def write_csv(path: Path, rows: Iterable[list[str]]) -> None:
    """Write header plus rows to `<path>.tmp`, then atomically replace `path`.

    On any failure the temporary file is removed and `path` is left untouched.
    """
    tmp_path = path.with_name(path.name + ".tmp")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(OUTPUT_HEADER)
            writer.writerows(rows)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write_results(
    output_dir: str | Path,
    ctr_ranked: list[RankedCampaign],
    cpa_ranked: list[RankedCampaign],
) -> tuple[Path, Path]:
    """Create `output_dir` if needed and write both result files. Returns their paths."""
    output_dir = Path(output_dir)
    ctr_path = output_dir / CTR_FILENAME
    cpa_path = output_dir / CPA_FILENAME
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        write_csv(ctr_path, (format_row(cid, stats) for cid, stats in ctr_ranked))
        write_csv(cpa_path, (format_row(cid, stats) for cid, stats in cpa_ranked))
    except OSError as exc:
        raise OutputError(f"cannot write results to {output_dir}: {exc.strerror or exc}") from exc
    return ctr_path, cpa_path
