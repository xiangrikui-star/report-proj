import re
from pathlib import Path
from dataclasses import dataclass, field


class ParsedDocx:
    def __init__(self):
        self.paragraphs: list[str] = []
        self.tables: list[list[list[str]]] = []
        self.headings: list[tuple[int, str]] = []
        self.full_text: str = ""


@dataclass
class StructuredTable:
    """A detected table within a document."""
    title: str = ""
    headers: list[str] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)


class DocxParser:
    def extract_text(self, file_path: Path) -> str:
        try:
            from docx import Document
            doc = Document(str(file_path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception:
            return ""

    def extract_tables(self, file_path: Path) -> list[list[list[str]]]:
        try:
            from docx import Document
            doc = Document(str(file_path))
            result = []
            for table in doc.tables:
                rows = []
                for row in table.rows:
                    cells = [cell.text for cell in row.cells]
                    rows.append(cells)
                result.append(rows)
            return result
        except Exception:
            return []

    def extract_structure(self, file_path: Path) -> ParsedDocx:
        result = ParsedDocx()
        try:
            from docx import Document
            doc = Document(str(file_path))

            for p in doc.paragraphs:
                text = p.text.strip()
                if not text:
                    continue
                result.paragraphs.append(text)

                if p.style and p.style.name and p.style.name.startswith("Heading"):
                    try:
                        level = int(p.style.name.replace("Heading ", "").strip())
                    except ValueError:
                        level = 1
                    result.headings.append((level, text))

            for table in doc.tables:
                rows = []
                for row in table.rows:
                    cells = [cell.text for cell in row.cells]
                    rows.append(cells)
                result.tables.append(rows)

            result.full_text = "\n".join(result.paragraphs)
        except Exception:
            pass
        return result

    def extract_by_heading(self, file_path: Path, heading_text: str) -> str:
        from docx import Document
        doc = Document(str(file_path))
        collecting = False
        result = []
        for p in doc.paragraphs:
            text = p.text.strip()
            if not text:
                continue
            if heading_text in text and (p.style and "Heading" in (p.style.name or "")):
                collecting = True
                continue
            if collecting:
                if p.style and "Heading" in (p.style.name or ""):
                    break
                result.append(text)
        return "\n".join(result)

    # ── Enhanced extraction ─────────────────────────────

    def extract_structured_tables(self, file_path: Path) -> list[StructuredTable]:
        """Extract tables with header detection, returning structured format."""
        raw_tables = self.extract_tables(file_path)
        stem = file_path.stem
        results = []
        for ti, table in enumerate(raw_tables):
            if len(table) < 2:
                continue
            header_row = table[0]
            if not self._is_header_row(header_row):
                continue
            headers = [c.strip() for c in header_row]
            rows = []
            for data_row in table[1:]:
                row_dict = {}
                for ci, val in enumerate(data_row):
                    val = val.strip()
                    if not val:
                        continue
                    if ci < len(headers) and headers[ci]:
                        row_dict[headers[ci]] = val
                    else:
                        row_dict[f"col_{ci}"] = val
                if row_dict:
                    rows.append(row_dict)
            if rows:
                results.append(StructuredTable(
                    title=f"{stem}_表{ti + 1}",
                    headers=headers,
                    rows=rows,
                ))
        return results

    def extract_kv_tables(self, file_path: Path) -> list[dict[str, str]]:
        """Recognize 2-column tables as key-value pairs."""
        raw_tables = self.extract_tables(file_path)
        kv_list: list[dict[str, str]] = []
        for table in raw_tables:
            pairs: dict[str, str] = {}
            for row in table:
                # Table may have more columns, but only first two are meaningful
                if len(row) >= 2:
                    key = row[0].strip()
                    val = row[1].strip()
                    if key and val and len(key) <= 30:
                        pairs[key] = val
            if len(pairs) >= 3:  # Need at least 3 pairs to be considered a KV table
                kv_list.append(pairs)
        return kv_list

    def extract_kv_from_paragraphs(self, file_path: Path) -> dict[str, str]:
        """Extract key-value pairs from paragraph text using regex."""
        text = self.extract_text(file_path)
        pairs: dict[str, str] = {}
        patterns = [
            # Chinese colon separator
            (r"([一-鿿\w]+)\s*[：:]\s*(.+)", None),
        ]
        for line in text.split("\n"):
            line = line.strip()
            if not line or len(line) > 200:
                continue
            for pattern, _ in patterns:
                m = re.match(pattern, line)
                if m:
                    key = m.group(1).strip()
                    value = m.group(2).strip()
                    # Filter: key should look like a label
                    if len(key) >= 2 and len(key) <= 30 and value:
                        # Avoid capturing full sentences as KV
                        if "。" not in value and "\n" not in value:
                            pairs[key] = value
                    break
        return pairs

    # ── Header detection ────────────────────────────────

    @staticmethod
    def _is_header_row(row: list[str]) -> bool:
        """Detect if a table row is a header row (ported from XlsxParser logic)."""
        non_empty = [c.strip() for c in row if c.strip()]
        if not non_empty:
            return False

        first_val = non_empty[0]

        # Reject: aggregate row
        if first_val in ("合计", "小计", "总计", "合  计"):
            return False

        # Reject: first cell is a small integer (序号)
        try:
            fv = float(first_val.replace(",", ""))
            if fv == int(fv) and 0 < fv <= 30:
                return False
            if fv > 20:
                return False
        except ValueError:
            pass

        # Reject: row dominated by numbers with few labels
        numeric_count = 0
        int_count = 0
        label_count = 0
        for cell in non_empty:
            try:
                v = float(cell.replace(",", "").replace("%", "").replace("/", "").replace(" ", ""))
                numeric_count += 1
                if v == int(v) and v > 0:
                    int_count += 1
            except ValueError:
                label_count += 1

        if int_count >= 3 and label_count <= 1:
            return False

        has_chinese = any("一" <= c <= "鿿" for cell in non_empty for c in cell)
        if numeric_count > label_count and not has_chinese:
            return False

        if label_count >= 2 and label_count >= numeric_count:
            return True

        if any(kw in non_empty[0] for kw in ["序号", "编号", "No", "NO", "月份"]):
            return True

        if len(non_empty) >= 2 and any(kw in non_empty[1] for kw in ["序号", "编号"]):
            return True

        header_keywords = [
            "名称", "型号", "规格", "数量", "功率", "单位", "备注", "位置",
            "参数", "能效", "容量", "电压", "电流", "设备", "系统", "月份",
            "产品", "成本", "消耗", "产量", "产值",
        ]
        kw_hits = sum(1 for kw in header_keywords for cell in non_empty if kw in cell)
        if kw_hits >= 2:
            return True

        return False
