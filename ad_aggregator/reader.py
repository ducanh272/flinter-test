"""Header validation and row parsing shared by the sequential and parallel paths."""

from __future__ import annotations

import math
from pathlib import Path
from typing import NamedTuple

from ad_aggregator.errors import InputFileError, InvalidHeaderError, MalformedRowError

REQUIRED_COLUMNS = ("campaign_id", "impressions", "clicks", "spend", "conversions")

MICROS_PER_UNIT = 1_000_000


class ColumnIndex(NamedTuple):
    """Positions of the required columns in a row, plus the expected field count."""

    campaign_id: int
    impressions: int
    clicks: int
    spend: int
    conversions: int
    field_count: int


ParsedRow = tuple[str, int, int, int, int]


def read_header(path: str | Path) -> tuple[ColumnIndex, int]:
    """Validate the header and return the column index and the byte offset where data starts.

    Columns are matched by name, so reordered and extra columns are accepted.
    The file is read in binary so the offset is an exact byte position,
    including any UTF-8 BOM and the header's line ending.
    """
    path = Path(path)
    if not path.exists():
        raise InputFileError(f"input file not found: {path}")
    if not path.is_file():
        raise InputFileError(f"input path is not a file: {path}")
    try:
        with path.open("rb") as f:
            raw_header = f.readline()
            data_start = f.tell()
    except OSError as exc:
        raise InputFileError(f"cannot read input file {path}: {exc.strerror or exc}") from exc

    try:
        header = raw_header.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputFileError(f"input file is not valid UTF-8: {path}") from exc

    header = header.rstrip("\r\n")
    if not header.strip():
        raise InvalidHeaderError([])

    names = [name.strip() for name in header.split(",")]
    positions: dict[str, int] = {}
    for position, name in enumerate(names):
        positions.setdefault(name, position)

    missing = [column for column in REQUIRED_COLUMNS if column not in positions]
    if missing:
        raise InvalidHeaderError(missing)

    index = ColumnIndex(
        campaign_id=positions["campaign_id"],
        impressions=positions["impressions"],
        clicks=positions["clicks"],
        spend=positions["spend"],
        conversions=positions["conversions"],
        field_count=len(names),
    )
    return index, data_start


def parse_row(fields: list[str], idx: ColumnIndex) -> ParsedRow:
    """Validate one row and return (campaign_id, impressions, clicks, spend_micros, conversions).

    Raises MalformedRowError with one of these reasons:
    field_count, empty_campaign_id, invalid_integer, invalid_spend.
    """
    if len(fields) != idx.field_count:
        raise MalformedRowError("field_count")

    campaign_id = fields[idx.campaign_id].strip()
    if not campaign_id:
        raise MalformedRowError("empty_campaign_id")

    return (
        campaign_id,
        _parse_count(fields[idx.impressions]),
        _parse_count(fields[idx.clicks]),
        _parse_spend_micros(fields[idx.spend]),
        _parse_count(fields[idx.conversions]),
    )


def _parse_count(text: str) -> int:
    # isascii() is needed because str.isdigit() also accepts characters such as "²".
    if text.isascii() and text.isdigit():
        return int(text)
    raise MalformedRowError("invalid_integer")


def _parse_spend_micros(text: str) -> int:
    try:
        value = float(text)
    except ValueError:
        raise MalformedRowError("invalid_spend") from None
    if not math.isfinite(value) or value < 0:
        raise MalformedRowError("invalid_spend")
    return round(value * MICROS_PER_UNIT)
