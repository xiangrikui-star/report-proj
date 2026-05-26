"""Plain-text and CSV parser for data extraction.
Handles .txt (encoding detection + paragraph splitting) and .csv (dialect sniffing + structured table conversion).
"""

import csv
import re
from pathlib import Path
from dataclasses import dataclass, field
from io import StringIO


@dataclass
class ParsedTextBlock:
    title: str = ""
    lines: list[str] = field(default_factory=list)
    kv_pairs: dict[str, str] = field(default_factory=dict)


@dataclass
class StructuredTable:
    title: str = ""
    headers: list[str] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)
    raw_matrix: list[list[str]] = field(default_factory=list)


class PlainTextParser:
    """Parse .txt and .csv files into structured data for classification."""

    # Common encodings for Chinese documents, in priority order
    ENCODINGS = ["utf-8", "gbk", "gb2312", "gb18030", "utf-16", "latin-1"]

    # ── TXT ────────────────────────────────────────────

    def extract_text(self, file_path: Path) -> str:
        """Read text file with encoding auto-detection."""
        raw = file_path.read_bytes()

        # Try BOM first
        if raw[:3] == b"\xef\xbb\xbf":
            return raw[3:].decode("utf-8", errors="replace")
        if raw[:2] == b"\xff\xfe":
            return raw[2:].decode("utf-16-le", errors="replace")
        if raw[:2] == b"\xfe\xff":
            return raw[2:].decode("utf-16-be", errors="replace")

        for enc in self.ENCODINGS:
            try:
                return raw.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        return raw.decode("utf-8", errors="replace")

    def extract_paragraphs(self, file_path: Path) -> list[ParsedTextBlock]:
        """Split text into titled blocks by section headers and blank lines."""
        text = self.extract_text(file_path)
        if not text.strip():
            return []

        blocks: list[ParsedTextBlock] = []
        current_block = ParsedTextBlock()

        # Section header pattern: "一、", "1.", "（一）", "第X章", etc.
        section_re = re.compile(
            r"^([（(]?[一二三四五六七八九十]+[）)]?[、．.]|"
            r"第[一二三四五六七八九十\d]+[章节条]|"
            r"\d+[.、．]\s|"
            r"[（(][一二三四五六七八九十\d]+[）)])"
        )

        lines = text.split("\n")
        for line in lines:
            stripped = line.strip()
            if not stripped:
                # Blank line → flush current block if it has content
                if current_block.lines or current_block.kv_pairs:
                    blocks.append(current_block)
                    current_block = ParsedTextBlock()
                continue

            # Check for section header
            m = section_re.match(stripped)
            if m and len(stripped) > 3:
                if current_block.lines or current_block.kv_pairs:
                    blocks.append(current_block)
                    current_block = ParsedTextBlock()
                current_block.title = stripped
                continue

            # Check for key-value line
            kv = self._parse_kv_line(stripped)
            if kv:
                current_block.kv_pairs[kv[0]] = kv[1]
            else:
                current_block.lines.append(stripped)

        if current_block.lines or current_block.kv_pairs:
            blocks.append(current_block)

        return blocks

    def extract_key_value_pairs(self, file_path: Path) -> dict[str, str]:
        """Extract all key-value pairs from a text file."""
        text = self.extract_text(file_path)
        pairs: dict[str, str] = {}
        for line in text.split("\n"):
            kv = self._parse_kv_line(line.strip())
            if kv:
                pairs[kv[0]] = kv[1]
        return pairs

    def _parse_kv_line(self, line: str) -> tuple[str, str] | None:
        """Try to parse a line as 'key: value' or 'key： value'."""
        # Match: "标签：值" or "标签: 值"
        m = re.match(
            r"([一-鿿\w]+)\s*[：:]\s*(.+)",
            line,
        )
        if m:
            key = m.group(1).strip()
            value = m.group(2).strip()
            # Only treat as KV if key looks like a label (2-15 Chinese chars, or contains specific terms)
            if len(key) >= 2 and len(value) <= 200:
                return (key, value)
        return None

    # ── CSV ────────────────────────────────────────────

    def extract_structured(self, file_path: Path) -> list[StructuredTable]:
        """Parse CSV into structured tables with header detection."""
        text = self.extract_text(file_path)
        if not text.strip():
            return []

        # Sniff dialect
        try:
            dialect = csv.Sniffer().sniff(text[:4096])
            has_header = csv.Sniffer().has_header(text[:4096])
        except csv.Error:
            dialect = csv.excel
            has_header = False

        reader = csv.reader(StringIO(text), dialect)
        raw_rows = [row for row in reader if any(c.strip() for c in row)]

        if not raw_rows:
            return []

        # Determine if first row is a header
        first_row = raw_rows[0]
        first_is_header = has_header or self._is_header_row(first_row)

        if first_is_header:
            headers = [c.strip() for c in first_row]
            data_start = 1
        else:
            headers = [f"col_{i}" for i in range(len(first_row))]
            data_start = 0

        # Build rows
        table_rows: list[dict[str, str]] = []
        for row in raw_rows[data_start:]:
            row_dict: dict[str, str] = {}
            for ci, val in enumerate(row):
                val = val.strip()
                if not val:
                    continue
                if ci < len(headers) and headers[ci]:
                    row_dict[headers[ci]] = val
                else:
                    row_dict[f"col_{ci}"] = val
            if row_dict:
                table_rows.append(row_dict)

        stem = file_path.stem
        table = StructuredTable(
            title=stem,
            headers=headers,
            rows=table_rows,
            raw_matrix=raw_rows,
        )
        return [table]

    def extract_flat_rows(self, file_path: Path) -> list[list[str]]:
        """Extract all rows as flat lists (for simple line-by-line classification)."""
        text = self.extract_text(file_path)
        if not text.strip():
            return []

        try:
            dialect = csv.Sniffer().sniff(text[:4096])
        except csv.Error:
            dialect = csv.excel

        reader = csv.reader(StringIO(text), dialect)
        return [[c.strip() for c in row] for row in reader if any(c.strip() for c in row)]

    # ── Markdown table detection ───────────────────────

    def extract_markdown_tables(self, file_path: Path) -> list[StructuredTable]:
        """Detect and parse Markdown pipe tables from a text file."""
        text = self.extract_text(file_path)
        if not text.strip():
            return []

        lines = text.split("\n")
        tables: list[StructuredTable] = []
        current_title = file_path.stem
        header: list[str] = []
        rows: list[dict[str, str]] = []

        def flush_table():
            nonlocal header, rows
            if header and rows:
                tables.append(StructuredTable(
                    title=current_title,
                    headers=header,
                    rows=rows,
                ))
            header = []
            rows = []

        i = 0
        while i < len(lines):
            line = lines[i].strip()

            # Detect table start: line with | that is not just formatting
            if line.startswith("|") and line.endswith("|") and not self._is_md_separator(line):
                # This is either a header or data row
                cells = self._split_md_row(line)
                if not cells:
                    i += 1
                    continue

                # Check if next line is a separator row
                has_separator = (i + 1 < len(lines) and
                                 self._is_md_separator(lines[i + 1].strip()))

                if has_separator:
                    # This is a header row → new table
                    flush_table()
                    header = cells
                    i += 2  # Skip separator row

                    # Read data rows
                    while i < len(lines):
                        data_line = lines[i].strip()
                        if not data_line.startswith("|"):
                            break
                        if self._is_md_separator(data_line):
                            i += 1
                            continue
                        data_cells = self._split_md_row(data_line)
                        if data_cells:
                            row_dict = {}
                            for ci, val in enumerate(data_cells):
                                if ci < len(header) and header[ci]:
                                    row_dict[header[ci]] = val
                                elif val:
                                    row_dict[f"col_{ci}"] = val
                            if row_dict:
                                rows.append(row_dict)
                        i += 1

                    flush_table()
                    # Check if previous non-empty line was a title
                    for j in range(i - len(rows) - 3, -1, -1):
                        prev = lines[j].strip()
                        if prev and not prev.startswith("|") and not prev.startswith("#"):
                            if len(prev) <= 60:
                                current_title = prev
                            break
                    continue

                else:
                    # No separator → might be a data row of current table
                    if header:
                        data_cells = self._split_md_row(line)
                        if data_cells:
                            row_dict = {}
                            for ci, val in enumerate(data_cells):
                                if ci < len(header) and header[ci]:
                                    row_dict[header[ci]] = val
                                elif val:
                                    row_dict[f"col_{ci}"] = val
                            if row_dict:
                                rows.append(row_dict)

            i += 1

        flush_table()
        return tables

    @staticmethod
    def _is_md_separator(line: str) -> bool:
        """Check if a Markdown table row is a separator line like |---|---|."""
        if not (line.startswith("|") and line.endswith("|")):
            return False
        inner = line[1:-1]
        parts = inner.split("|")
        return all(
            p.strip().replace("-", "").replace(":", "").replace(" ", "") == ""
            for p in parts
            if p.strip()
        )

    @staticmethod
    def _split_md_row(line: str) -> list[str]:
        """Split a Markdown table row into cells, handling <br> tags."""
        # Remove leading/trailing |
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|"):
            line = line[:-1]
        cells = line.split("|")
        # Merge <br> into newlines for readability
        return [c.strip().replace("<br>", "\n").replace("<br/>", "\n") for c in cells]

    # ── Header detection (reuse XlsxParser logic) ──────

    @staticmethod
    def _is_header_row(row: list[str]) -> bool:
        """Detect if a CSV row is a header row."""
        non_empty = [c.strip() for c in row if c.strip()]
        if not non_empty:
            return False

        # Exit if first cell is a number (likely data)
        try:
            float(non_empty[0].replace(",", "").replace("%", ""))
            # If first cell is numeric AND row has many numbers, it's data
            num_count = 0
            for c in non_empty:
                try:
                    float(c.replace(",", "").replace("%", ""))
                    num_count += 1
                except ValueError:
                    pass
            if num_count >= len(non_empty) * 0.6:
                return False
        except ValueError:
            pass

        # Check for header keywords
        header_keywords = [
            "名称", "型号", "规格", "数量", "功率", "单位", "备注",
            "参数", "能效", "容量", "电压", "电流", "设备", "系统",
            "序号", "编号", "月份", "产品", "产值", "面积", "能耗",
        ]
        kw_hits = sum(1 for kw in header_keywords for cell in non_empty if kw in cell)
        if kw_hits >= 2:
            return True

        # Has Chinese text labels → likely header
        has_chinese = any("一" <= c <= "鿿" for cell in non_empty for c in cell)
        if has_chinese and kw_hits >= 1:
            return True

        return False
