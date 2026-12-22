"""Parse an uploaded CSV of company websites.

Rules:
  - must be a .csv file, UTF-8 (a BOM is fine), at most `max_csv_bytes`;
  - must have a header row with one of the accepted column names (case-insensitive);
  - blank rows are reported, not silently dropped;
  - every row keeps its line number so problems can be pointed at.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from app.core.errors import AppError

ACCEPTED_COLUMNS = ("website", "url", "domain", "company_website", "website_url", "homepage")


class CsvError(AppError):
    status_code = 422
    code = "invalid_csv"


@dataclass
class CsvRow:
    row_number: int  # 1-based line number in the file, header = 1
    value: str  # "" for a blank row


def parse_csv(filename: str | None, content_type: str | None, data: bytes, *, max_bytes: int, max_rows: int
              ) -> list[CsvRow]:
    if not filename or not filename.lower().endswith(".csv"):
        raise CsvError("Upload a file with the .csv extension.")
    if content_type and content_type.split(";")[0].strip().lower() not in (
        "text/csv", "application/csv", "application/vnd.ms-excel", "text/plain", "application/octet-stream", ""
    ):
        raise CsvError(f"Unsupported file type ({content_type}). Upload a CSV file.")
    if len(data) == 0:
        raise CsvError("The CSV file is empty.")
    if len(data) > max_bytes:
        raise CsvError(f"The CSV file is larger than {max_bytes // 1000} KB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CsvError("The CSV must be UTF-8 encoded.") from exc
    if "\x00" in text:
        raise CsvError("The file does not look like a text CSV.")

    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration as exc:
        raise CsvError("The CSV file is empty.") from exc
    except csv.Error as exc:
        raise CsvError("The CSV file could not be read.") from exc

    normalised = [h.strip().lower().replace(" ", "_") for h in header]
    column = next((normalised.index(c) for c in ACCEPTED_COLUMNS if c in normalised), None)
    if column is None:
        raise CsvError(
            "Missing a website column. Name one column: " + ", ".join(ACCEPTED_COLUMNS) + ".",
            details={"found_columns": [h.strip() for h in header][:20], "accepted_columns": list(ACCEPTED_COLUMNS)},
        )

    rows: list[CsvRow] = []
    try:
        for record in reader:
            line = reader.line_num
            value = record[column].strip() if column < len(record) else ""
            rows.append(CsvRow(row_number=line, value=value))
            if len(rows) > max_rows:
                raise CsvError(f"The CSV has more than {max_rows} rows. Split it into smaller files.")
    except csv.Error as exc:
        raise CsvError(f"The CSV is malformed near line {reader.line_num}.") from exc

    # Trailing blank lines at the end of a file are not meaningful rows.
    while rows and rows[-1].value == "":
        rows.pop()
    if not rows:
        raise CsvError("The CSV has a header but no rows.")
    return rows
