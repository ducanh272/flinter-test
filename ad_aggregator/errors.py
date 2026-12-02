"""Domain exceptions.

Every error the CLI reports as a one-line message derives from AggregatorError,
so the CLI can catch them in one place and map them to exit code 1.
"""


class AggregatorError(Exception):
    """Base class for expected, user-facing errors."""


class InputFileError(AggregatorError):
    """The input file is missing, not a regular file, unreadable, or badly encoded."""


class InvalidHeaderError(AggregatorError):
    """The input file is empty or its header lacks required columns."""

    def __init__(self, missing_columns: list[str]) -> None:
        self.missing_columns = list(missing_columns)
        if self.missing_columns:
            message = "header is missing required columns: " + ", ".join(self.missing_columns)
        else:
            message = "input file is empty (no header row)"
        super().__init__(message)


class OutputError(AggregatorError):
    """The output directory cannot be created or written."""


class MalformedRowError(AggregatorError):
    """A data row failed validation. Caught per row and counted; never reaches the CLI."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)
