import pytest

from ad_aggregator.errors import InputFileError, InvalidHeaderError, MalformedRowError
from ad_aggregator.reader import ColumnIndex, parse_row, read_header

CANONICAL_HEADER = "campaign_id,date,impressions,clicks,spend,conversions"
CANONICAL_INDEX = ColumnIndex(
    campaign_id=0, impressions=2, clicks=3, spend=4, conversions=5, field_count=6
)


def write_bytes(tmp_path, content: bytes, name="input.csv"):
    path = tmp_path / name
    path.write_bytes(content)
    return path


# --- read_header ---------------------------------------------------------------


@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_read_header_canonical(tmp_path, line_ending):
    header = (CANONICAL_HEADER + line_ending).encode()
    path = write_bytes(tmp_path, header + b"CMP001,2025-01-01,100,5,1.50,1" + line_ending.encode())

    index, data_start = read_header(path)

    assert index == CANONICAL_INDEX
    assert data_start == len(header)


def test_read_header_reordered_columns(tmp_path):
    path = write_bytes(tmp_path, b"spend,conversions,campaign_id,clicks,impressions\n")

    index, _ = read_header(path)

    assert index == ColumnIndex(
        campaign_id=2, impressions=4, clicks=3, spend=0, conversions=1, field_count=5
    )


def test_read_header_extra_columns_and_no_date(tmp_path):
    path = write_bytes(tmp_path, b"region,campaign_id,impressions,clicks,spend,conversions,note\n")

    index, _ = read_header(path)

    assert index == ColumnIndex(
        campaign_id=1, impressions=2, clicks=3, spend=4, conversions=5, field_count=7
    )


def test_read_header_strips_bom_and_counts_its_bytes(tmp_path):
    header = b"\xef\xbb\xbf" + CANONICAL_HEADER.encode() + b"\r\n"
    path = write_bytes(tmp_path, header + b"CMP001,2025-01-01,100,5,1.50,1\r\n")

    index, data_start = read_header(path)

    assert index == CANONICAL_INDEX
    assert data_start == len(header)


def test_read_header_strips_whitespace_around_names(tmp_path):
    path = write_bytes(tmp_path, b" campaign_id , impressions,clicks ,spend,conversions\n")

    index, _ = read_header(path)

    assert index.campaign_id == 0
    assert index.field_count == 5


def test_read_header_without_trailing_newline(tmp_path):
    path = write_bytes(tmp_path, CANONICAL_HEADER.encode())

    index, data_start = read_header(path)

    assert index == CANONICAL_INDEX
    assert data_start == len(CANONICAL_HEADER)


@pytest.mark.parametrize("content", [b"", b"\n", b"\r\n", b"   \n"])
def test_read_header_empty_file(tmp_path, content):
    path = write_bytes(tmp_path, content)

    with pytest.raises(InvalidHeaderError, match="empty") as excinfo:
        read_header(path)

    assert excinfo.value.missing_columns == []


def test_read_header_one_missing_column(tmp_path):
    path = write_bytes(tmp_path, b"campaign_id,date,impressions,clicks,conversions\n")

    with pytest.raises(InvalidHeaderError, match="spend") as excinfo:
        read_header(path)

    assert excinfo.value.missing_columns == ["spend"]


def test_read_header_several_missing_columns_are_all_named(tmp_path):
    path = write_bytes(tmp_path, b"campaign_id,date,impressions\n")

    with pytest.raises(InvalidHeaderError) as excinfo:
        read_header(path)

    assert excinfo.value.missing_columns == ["clicks", "spend", "conversions"]
    assert "clicks, spend, conversions" in str(excinfo.value)


def test_read_header_column_names_are_case_sensitive(tmp_path):
    path = write_bytes(tmp_path, b"Campaign_ID,impressions,clicks,spend,conversions\n")

    with pytest.raises(InvalidHeaderError) as excinfo:
        read_header(path)

    assert excinfo.value.missing_columns == ["campaign_id"]


def test_read_header_missing_file(tmp_path):
    with pytest.raises(InputFileError, match="not found"):
        read_header(tmp_path / "missing.csv")


def test_read_header_directory(tmp_path):
    with pytest.raises(InputFileError, match="not a file"):
        read_header(tmp_path)


def test_read_header_invalid_utf8(tmp_path):
    path = write_bytes(tmp_path, b"campaign_id,\xff\xfe,impressions\n")

    with pytest.raises(InputFileError, match="UTF-8"):
        read_header(path)


# --- parse_row -----------------------------------------------------------------


def fields(campaign_id="CMP001", impressions="12000", clicks="300", spend="45.50", conversions="12"):
    return [campaign_id, "2025-01-01", impressions, clicks, spend, conversions]


def test_parse_row_valid():
    assert parse_row(fields(), CANONICAL_INDEX) == ("CMP001", 12000, 300, 45_500_000, 12)


def test_parse_row_uses_column_index():
    index = ColumnIndex(campaign_id=2, impressions=4, clicks=3, spend=0, conversions=1, field_count=5)

    assert parse_row(["1.25", "7", "CMP009", "40", "800"], index) == (
        "CMP009",
        800,
        40,
        1_250_000,
        7,
    )


def test_parse_row_strips_campaign_id_and_preserves_case():
    assert parse_row(fields(campaign_id="  cmp001 "), CANONICAL_INDEX)[0] == "cmp001"


def test_parse_row_accepts_zero_values():
    assert parse_row(fields(impressions="0", clicks="0", spend="0", conversions="0"), CANONICAL_INDEX) == (
        "CMP001",
        0,
        0,
        0,
        0,
    )


def test_parse_row_accepts_clicks_greater_than_impressions():
    assert parse_row(fields(impressions="10", clicks="20"), CANONICAL_INDEX)[1:3] == (10, 20)


@pytest.mark.parametrize(
    ("spend", "micros"),
    [
        ("45", 45_000_000),
        ("45.5", 45_500_000),
        ("45.50", 45_500_000),
        ("0.01", 10_000),
        ("1394.62", 1_394_620_000),
        ("0.123456", 123_456),
        ("99999999.99", 99_999_999_990_000),
    ],
)
def test_parse_row_spend_to_micros(spend, micros):
    assert parse_row(fields(spend=spend), CANONICAL_INDEX)[3] == micros


@pytest.mark.parametrize(
    ("row", "reason"),
    [
        (fields()[:-1], "field_count"),
        (fields() + ["extra"], "field_count"),
        ([], "field_count"),
        (fields(campaign_id=""), "empty_campaign_id"),
        (fields(campaign_id="   "), "empty_campaign_id"),
        (fields(impressions=""), "invalid_integer"),
        (fields(impressions="-1"), "invalid_integer"),
        (fields(impressions="+3"), "invalid_integer"),
        (fields(clicks="1.5"), "invalid_integer"),
        (fields(clicks="abc"), "invalid_integer"),
        (fields(clicks=" 3"), "invalid_integer"),
        (fields(conversions="1e3"), "invalid_integer"),
        (fields(conversions="²"), "invalid_integer"),
        (fields(conversions="١٢"), "invalid_integer"),
        (fields(spend=""), "invalid_spend"),
        (fields(spend="abc"), "invalid_spend"),
        (fields(spend="-1.0"), "invalid_spend"),
        (fields(spend="nan"), "invalid_spend"),
        (fields(spend="inf"), "invalid_spend"),
        (fields(spend="-inf"), "invalid_spend"),
    ],
)
def test_parse_row_malformed(row, reason):
    with pytest.raises(MalformedRowError) as excinfo:
        parse_row(row, CANONICAL_INDEX)

    assert excinfo.value.reason == reason
