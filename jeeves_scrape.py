#!/usr/bin/env python3
"""Export Jeeves documentation table fields to CSV or XLSX.

Example:
    python jeeves_scrape.py bh
    python jeeves_scrape.py --input tables.txt
    python jeeves_scrape.py bh --format xlsx
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


BASE_URL = "https://docs.jeeves.cloud"
DEFAULT_APPLICATION = "999"
DEFAULT_OUTPUT_DIR = "output"


class MessagePackReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def read(self) -> Any:
        code = self._byte()

        if code <= 0x7F:
            return code
        if 0x80 <= code <= 0x8F:
            return self._map(code & 0x0F)
        if 0x90 <= code <= 0x9F:
            return self._array(code & 0x0F)
        if 0xA0 <= code <= 0xBF:
            return self._string(code & 0x1F)
        if code >= 0xE0:
            return code - 0x100

        if code == 0xC0:
            return None
        if code == 0xC2:
            return False
        if code == 0xC3:
            return True
        if code == 0xC4:
            return self._bytes(self._byte())
        if code == 0xC5:
            return self._bytes(self._uint(">H"))
        if code == 0xC6:
            return self._bytes(self._uint(">I"))
        if code == 0xCA:
            return self._unpack(">f")
        if code == 0xCB:
            return self._unpack(">d")
        if code == 0xCC:
            return self._byte()
        if code == 0xCD:
            return self._uint(">H")
        if code == 0xCE:
            return self._uint(">I")
        if code == 0xCF:
            return self._uint(">Q")
        if code == 0xD0:
            return self._int(">b")
        if code == 0xD1:
            return self._int(">h")
        if code == 0xD2:
            return self._int(">i")
        if code == 0xD3:
            return self._int(">q")
        if code == 0xD9:
            return self._string(self._byte())
        if code == 0xDA:
            return self._string(self._uint(">H"))
        if code == 0xDB:
            return self._string(self._uint(">I"))
        if code == 0xDC:
            return self._array(self._uint(">H"))
        if code == 0xDD:
            return self._array(self._uint(">I"))
        if code == 0xDE:
            return self._map(self._uint(">H"))
        if code == 0xDF:
            return self._map(self._uint(">I"))

        raise ValueError(f"Unsupported MessagePack byte 0x{code:02x} at offset {self.pos - 1}")

    def _byte(self) -> int:
        value = self.data[self.pos]
        self.pos += 1
        return value

    def _bytes(self, size: int) -> bytes:
        value = self.data[self.pos : self.pos + size]
        self.pos += size
        return value

    def _string(self, size: int) -> str:
        return self._bytes(size).decode("utf-8")

    def _array(self, size: int) -> list[Any]:
        return [self.read() for _ in range(size)]

    def _map(self, size: int) -> dict[Any, Any]:
        return {self.read(): self.read() for _ in range(size)}

    def _uint(self, fmt: str) -> int:
        return self._unpack(fmt)

    def _int(self, fmt: str) -> int:
        return self._unpack(fmt)

    def _unpack(self, fmt: str) -> Any:
        size = struct.calcsize(fmt)
        value = struct.unpack(fmt, self._bytes(size))[0]
        return value


def fetch_bytes(url: str) -> bytes:
    try:
        with urlopen(url, timeout=30) as response:
            return response.read()
    except HTTPError as exc:
        raise SystemExit(f"Could not fetch {url}: HTTP {exc.code}") from exc
    except URLError as exc:
        raise SystemExit(f"Could not fetch {url}: {exc.reason}") from exc


def latest_version(base_url: str) -> str:
    for suffix in ("data/versions.mp", "data/versions.json"):
        url = f"{base_url.rstrip('/')}/{suffix}"
        try:
            payload = fetch_bytes(url)
        except SystemExit:
            continue

        if suffix.endswith(".mp"):
            data = MessagePackReader(payload).read()
        else:
            data = json.loads(payload.decode("utf-8-sig"))

        versions = find_key(data, "VersionCollection")
        if not versions:
            continue

        return str(versions[-1]["VersionNumber"])

    raise SystemExit("Could not discover available Jeeves documentation versions.")


def find_key(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        if key in value:
            return value[key]
        for child in value.values():
            found = find_key(child, key)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = find_key(child, key)
            if found is not None:
                return found
    return None


def normalize_table_name(raw: str) -> str:
    raw = raw.strip()
    if "/" in raw:
        raw = raw.rstrip("/").split("/")[-1]
    if not re.fullmatch(r"[A-Za-z0-9_+-]+", raw):
        raise SystemExit(f"Invalid table name: {raw!r}")
    return raw


def table_url(base_url: str, version: str, application: str, table_name: str) -> str:
    return f"{base_url.rstrip('/')}/data/{version}/{application}/table/{table_name}.mp"


def extract_rows(table_payload: Any) -> tuple[str, list[dict[str, Any]]]:
    title = table_payload[3] if isinstance(table_payload, list) and len(table_payload) > 3 else ""
    field_rows = find_field_rows(table_payload)
    if not field_rows:
        raise SystemExit("Decoded the table payload, but could not find field rows.")

    rows = [field_array_to_row(item) for item in field_rows]
    return str(title), rows


def find_field_rows(value: Any) -> list[list[Any]]:
    candidates: list[list[Any]] = []
    collect_field_lists(value, candidates)
    if not candidates:
        return []
    return max(candidates, key=len)


def collect_field_lists(value: Any, lists: list[list[Any]]) -> None:
    if isinstance(value, list):
        if value and all(isinstance(item, list) and len(item) >= 10 for item in value):
            scored = [item for item in value if looks_like_field_row(item)]
            if len(scored) >= 2:
                lists.append(scored)
        for item in value:
            collect_field_lists(item, lists)
    elif isinstance(value, dict):
        for item in value.values():
            collect_field_lists(item, lists)


def looks_like_field_row(row: list[Any]) -> bool:
    return (
        isinstance(row[2], str)
        and isinstance(row[3], str)
        and isinstance(row[6], str)
        and row[9] is not None
    )


def field_array_to_row(row: list[Any]) -> dict[str, Any]:
    return {
        "Prompt": row[3],
        "Data name": row[2],
        "Jeeves data type": row[6],
        "Number of characters": row[7],
        "Decimal places": row[8],
        "SQL data type": row[9],
    }


def flatten_dict(value: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for key, item in value.items():
        if isinstance(item, (dict, list)):
            row[str(key)] = json.dumps(item, ensure_ascii=False)
        else:
            row[str(key)] = item
    return row


def ordered_columns(rows: list[dict[str, Any]]) -> list[str]:
    preferred = [
        "Prompt",
        "Data name",
        "Jeeves data type",
        "Number of characters",
        "Decimal places",
        "SQL data type",
    ]
    columns: list[str] = []
    for column in preferred:
        if any(column in row for row in rows):
            columns.append(column)
    for row in rows:
        for column in row:
            if column not in columns:
                columns.append(column)
    return columns


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore", delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def write_xlsx(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    try:
        from openpyxl import Workbook
    except ImportError as exc:
        raise SystemExit("XLSX export needs openpyxl. Install it with: python -m pip install openpyxl") from exc

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Jeeves table"
    sheet.append(columns)
    for row in rows:
        sheet.append([row.get(column) for column in columns])
    workbook.save(path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export a Jeeves docs table to CSV or XLSX.")
    parser.add_argument("table", nargs="?", help="Table name or Jeeves table URL, e.g. bh or https://docs.jeeves.cloud/Table/bh")
    parser.add_argument("--input", "-i", help="Text file with one table name or table URL per line")
    parser.add_argument("--format", choices=("csv", "xlsx"), default="csv", help="Output format. Default: csv")
    parser.add_argument(
        "--output",
        "-o",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output folder. Default: {DEFAULT_OUTPUT_DIR}",
    )
    parser.add_argument("--version", help="Jeeves version number. Default: latest from data/versions.mp")
    parser.add_argument("--application", default=DEFAULT_APPLICATION, help="Application id. Default: 999")
    parser.add_argument("--base-url", default=BASE_URL, help=f"Docs base URL. Default: {BASE_URL}")
    return parser.parse_args()


def read_table_inputs(args: argparse.Namespace) -> list[str]:
    tables: list[str] = []
    if args.input:
        input_path = Path(args.input)
        if not input_path.exists():
            raise SystemExit(f"Input file does not exist: {input_path}")
        for line in input_path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                tables.append(line)
    if args.table:
        tables.append(args.table)
    if not tables:
        raise SystemExit("Provide a table name or use --input tables.txt")
    return tables


def output_path(args: argparse.Namespace, table_name: str, batch_mode: bool) -> Path:
    path = Path(args.output)
    path.mkdir(parents=True, exist_ok=True)
    return path / f"{table_name}.{args.format}"


def export_table(args: argparse.Namespace, table_ref: str, version: str, batch_mode: bool) -> None:
    table_name = normalize_table_name(table_ref)
    output = output_path(args, table_name, batch_mode)

    url = table_url(args.base_url, version, args.application, table_name)
    payload = MessagePackReader(fetch_bytes(url)).read()
    title, rows = extract_rows(payload)
    columns = ordered_columns(rows)

    if args.format == "xlsx":
        write_xlsx(output, rows, columns)
    else:
        write_csv(output, rows, columns)

    print(f"Exported {len(rows)} rows from {title or table_name} ({table_name}) to {output}")


def main() -> None:
    args = parse_args()
    table_refs = read_table_inputs(args)
    version = args.version or latest_version(args.base_url)
    batch_mode = len(table_refs) > 1 or bool(args.input)
    for table_ref in table_refs:
        export_table(args, table_ref, version, batch_mode)


if __name__ == "__main__":
    main()
