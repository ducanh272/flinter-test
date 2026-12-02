import pytest

from tests.data_gen import HEADER, generate_lines


@pytest.fixture
def make_csv(tmp_path):
    """Write a CSV built from `lines` (or generated rows) and return its path."""

    def _make_csv(
        lines=None,
        *,
        n_rows: int = 1000,
        seed: int = 0,
        malformed_rate: float = 0.0,
        crlf: bool = False,
        trailing_newline: bool = True,
        name: str = "data.csv",
    ):
        if lines is None:
            lines = generate_lines(n_rows, seed, malformed_rate=malformed_rate)
        newline = "\r\n" if crlf else "\n"
        content = newline.join([HEADER, *lines])
        if trailing_newline:
            content += newline
        path = tmp_path / name
        path.write_bytes(content.encode("utf-8"))
        return path

    return _make_csv
