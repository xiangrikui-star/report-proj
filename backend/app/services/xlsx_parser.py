"""Spreadsheet parser — handles .xls (xlrd) and .xlsx (openpyxl). Detects table headers and returns structured JSON."""
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class StructuredTable:
    """A detected table within a sheet"""
    title: str = ""                     # sheet name or detected title
    headers: list[str] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)
    raw_matrix: list[list[str]] = field(default_factory=list)


@dataclass
class ParsedSheet:
    name: str
    tables: list[StructuredTable]
    raw_rows: list[list[str]]


class XlsxParser:
    """Parse spreadsheets, detecting structured tables."""

    def extract_all_sheets(self, file_path: Path) -> dict[str, list[list]]:
        suffix = file_path.suffix.lower()
        if suffix == ".xls":
            return self._extract_xls_raw(file_path)
        return self._extract_xlsx_raw(file_path)

    def extract_structured(self, file_path: Path) -> list[ParsedSheet]:
        """Parse spreadsheet, detect tables, return structured format."""
        suffix = file_path.suffix.lower()
        raw_sheets = self._extract_xls_raw(file_path) if suffix == ".xls" else self._extract_xlsx_raw(file_path)

        results = []
        for sheet_name, rows in raw_sheets.items():
            # Skip error messages
            if sheet_name.startswith("_"):
                continue

            parsed = ParsedSheet(name=sheet_name, tables=[], raw_rows=rows)
            parsed.tables = self._detect_tables(sheet_name, rows)

            # Try summary-KV extraction for metadata/info sheets
            kv_table = self._detect_summary_kv(sheet_name, rows)
            if kv_table:
                parsed.tables.insert(0, kv_table)  # prepend as primary data

            # Also try horizontal-layout extraction for sheets with few vertical tables
            h_tables = self._detect_horizontal_layout(sheet_name, rows)
            if h_tables:
                parsed.tables.extend(h_tables)

            results.append(parsed)
        return results

    def to_json(self, file_path: Path) -> list[dict]:
        """Extract all tables as JSON-serializable dicts."""
        structured = self.extract_structured(file_path)
        output = []
        for sheet in structured:
            for table in sheet.tables:
                output.append({
                    "sheet": sheet.name,
                    "title": table.title,
                    "headers": table.headers,
                    "rows": table.rows,
                    "row_count": len(table.rows),
                })
        return output

    def to_markdown(self, file_path: Path) -> str:
        """Convert all tables to Markdown."""
        structured = self.extract_structured(file_path)
        lines = [f"# 设备信息表解析结果\n"]
        for sheet in structured:
            lines.append(f"## {sheet.name}\n")
            for table in sheet.tables:
                lines.append(f"### {table.title}\n")
                if table.headers:
                    lines.append("| " + " | ".join(table.headers) + " |")
                    lines.append("|" + "|".join(["---"] * len(table.headers)) + "|")
                    for row in table.rows:
                        vals = [row.get(h, "") for h in table.headers]
                        lines.append("| " + " | ".join(vals) + " |")
                lines.append("")
        return "\n".join(lines)

    # ── Table detection ──

    # ── 示例/模板行检测（多关键词 + 位置启发式）──

    EXAMPLE_MARKERS = {
        "例", "示例", "样例", "举例", "模板", "范例",
        "eg", "eg.", "e.g.", "Eg", "E.g.",
        "参考", "填写说明", "备注", "注",
    }

    @staticmethod
    def _is_example_marker(val: str) -> bool:
        """检查单个值是否为示例/模板标记"""
        v = val.strip().lower()
        if v in XlsxParser.EXAMPLE_MARKERS:
            return True
        if len(v) > 2 and v[0] in "([【（" and v[-1] in ")]】）":
            inner = v[1:-1]
            if inner in XlsxParser.EXAMPLE_MARKERS or inner in {"例", "示例", "样例"}:
                return True
        return False

    @staticmethod
    def _is_example_row(clean: list[str], non_empty: list[str]) -> bool:
        """
        多关键词 + 位置启发式检测示例/模板行。
        策略：
          1. 任意列命中示例标记 → 示例行
          2. 行数据稀疏（≤2个有效值）且存在标记词 → 模板行
          3. 首列或第二列为标记词（处理合并单元格偏移）
        """
        for cell in non_empty:
            if XlsxParser._is_example_marker(cell):
                return True
        if len(non_empty) <= 2:
            for cell in non_empty:
                if any(kw in cell for kw in ["例", "示", "模板", "参考", "填写", "说明", "备注", "样"]):
                    return True
        for idx in (0, 1):
            if idx < len(clean) and clean[idx]:
                if XlsxParser._is_example_marker(clean[idx]):
                    return True
        return False


    @staticmethod
    def _is_empty_template_table(table: StructuredTable) -> bool:
        """Check if a table has only sequence numbers and no real data."""
        if not table.rows:
            return False  # keep truly empty tables (they indicate presence)
        seq_keys = {"序号", "编号", "No", "NO"}
        for row in table.rows:
            meaningful = {k: v for k, v in row.items()
                          if v.strip() and k not in seq_keys and not k.startswith("col_")}
            if meaningful:
                return False  # found real data, keep it
        return True  # all rows are just sequence numbers

    def _detect_tables(self, sheet_name: str, rows: list[list[str]]) -> list[StructuredTable]:
        """Detect one or more tables within a sheet's rows."""
        tables = []
        current_header_row_idx = -1
        current_headers: list[str] = []
        current_data_rows: list[dict[str, str]] = []
        current_title = sheet_name
        merge_depth = 0  # how many header rows have been merged (max 2)

        for ri, row in enumerate(rows):
            # Clean row
            clean = [c.strip() for c in row]
            non_empty = [c for c in clean if c]

            # Skip fully empty rows
            if not non_empty:
                continue

            # Check if this row looks like a header row (has multiple meaningful labels, not just numbers)
            if self._is_header_row(clean, rows, ri):
                # Sub-header merge: only merge up to 2 levels (depth 0→1)
                if current_headers and not current_data_rows and ri == current_header_row_idx + 1 and merge_depth < 2:
                    current_headers = self._merge_headers(current_headers, clean)
                    current_header_row_idx = ri
                    merge_depth += 1
                    continue

                # Third+ header level: save previous table, start fresh with newest headers
                if current_headers and not current_data_rows and ri == current_header_row_idx + 1 and merge_depth >= 2:
                    # Use this row's labels as the actual column names (most granular level)
                    # But keep parent context by only replacing empty slots
                    new_headers = []
                    for ci in range(max(len(current_headers), len(clean))):
                        child_val = clean[ci] if ci < len(clean) and clean[ci] else ""
                        parent_val = current_headers[ci] if ci < len(current_headers) else ""
                        if child_val:
                            new_headers.append(child_val)
                        else:
                            new_headers.append(parent_val)
                    current_headers = new_headers
                    current_header_row_idx = ri
                    merge_depth = 0  # reset — this is the "real" header now
                    continue

                # Save previous table if it had data
                if current_headers and current_data_rows:
                    tables.append(StructuredTable(
                        title=current_title,
                        headers=current_headers,
                        rows=current_data_rows,
                    ))
                current_headers = clean
                current_data_rows = []
                current_header_row_idx = ri
                merge_depth = 0
                # Check if previous row was a title
                if ri > 0:
                    prev = [c.strip() for c in rows[ri - 1] if c.strip()]
                    if prev and len(prev) == 1 and not any(c.isdigit() for c in prev[0]):
                        current_title = prev[0]
                    else:
                        current_title = sheet_name
                continue

            # If we haven't found a header yet, try to use this as title
            if current_header_row_idx < 0:
                if len(non_empty) == 1 and len(non_empty[0]) > 5:
                    current_title = non_empty[0]
                continue

            # Skip rows that are section separators / sub-titles
            # One long text cell (>10 chars, no or few digits) → likely a title
            if len(non_empty) == 1 and len(non_empty[0]) > 10:
                digit_count = sum(1 for c in non_empty[0] if c.isdigit())
                if digit_count < 5:  # Not a data value
                    if current_headers and current_data_rows:
                        tables.append(StructuredTable(
                            title=current_title,
                            headers=current_headers,
                            rows=current_data_rows,
                        ))
                    current_title = non_empty[0]
                    current_headers = []
                    current_data_rows = []
                    current_header_row_idx = -1
                    continue

            # Data row: map to headers
            if current_headers:
                # Skip example/template rows: first cell is "例"
                if non_empty and non_empty[0].strip() == "例":
                    continue
                if self._is_example_row(clean, non_empty):
                    continue

                row_dict = {}
                for ci, val in enumerate(clean):
                    if ci < len(current_headers) and current_headers[ci]:
                        row_dict[current_headers[ci]] = val
                    elif val:
                        row_dict[f"col_{ci}"] = val
                # Only keep rows with meaningful data
                non_empty_vals = {k: v for k, v in row_dict.items() if v and k not in ("序号", "编号", "col_6", "col_7")}
                if non_empty_vals:
                    current_data_rows.append(row_dict)

        # Save last table
        if current_headers and current_data_rows:
            tables.append(StructuredTable(
                title=current_title,
                headers=current_headers,
                rows=current_data_rows,
            ))

        # Filter: remove template tables where all rows are empty/sequence-only
        tables = [t for t in tables if not self._is_empty_template_table(t)]

        return tables

    @staticmethod
    def _merge_headers(parent: list[str], child: list[str]) -> list[str]:
        """Merge two header rows. If parent is a title row (all non-empty values
        identical), use child headers directly instead of concatenating."""
        # Detect title row: all non-empty parent values are the same
        parent_vals = [v.strip() for v in parent if v.strip()]
        if parent_vals and len(set(parent_vals)) == 1:
            result = []
            for ci, c in enumerate(child):
                cv = c.strip()
                if cv:
                    result.append(cv)
                elif ci < len(parent):
                    result.append(parent[ci].strip())
                else:
                    result.append("")
            return result

        result = []
        for ci in range(max(len(parent), len(child))):
            p = parent[ci].strip() if ci < len(parent) else ""
            c = child[ci].strip() if ci < len(child) else ""
            if p and c and p != c:
                result.append(f"{p}-{c}")
            elif p:
                result.append(p)
            elif c:
                result.append(c)
            else:
                result.append("")
        return result

    def _detect_summary_kv(self, sheet_name: str, rows: list[list[str]]) -> StructuredTable | None:
        """Detect summary/info sheets where data is organized as label-value pairs
        across merged cells, rather than vertical tables.

        Characteristics: few data rows, many merged cells, short row count, sparse.
        Returns a StructuredTable with ['label','value'] headers or None.
        """
        if len(rows) < 3 or len(rows) > 60:
            return None

        # Cell density check: summary sheets are sparse (<30% non-empty cells)
        total_cells = len(rows) * max(len(r) for r in rows) if rows else 0
        if total_cells > 0:
            non_empty_count = sum(1 for r in rows for c in r if c.strip())
            density = non_empty_count / total_cells
            if density > 0.30:
                return None  # Dense table, not a summary sheet

        kv_pairs: list[dict[str, str]] = []
        seen_keys: set[str] = set()

        for row in rows:
            clean = [c.strip() for c in row]
            non_empty = [(ci, c) for ci, c in enumerate(clean) if c]

            if len(non_empty) < 2:
                continue

            # Try adjacent-pair extraction: label-col then value-col
            i = 0
            while i + 1 < len(non_empty):
                ci1, label = non_empty[i]
                ci2, value = non_empty[i + 1]

                # Skip adjacent duplicates (merge-cell fill artifacts):
                # if label==value, the "label" is actually a duplicate of the previous
                # cell's value, not a real label. Skip one position forward.
                if label == value:
                    i += 1
                    continue

                # Label criteria: contains Chinese, 2-20 chars, not purely numeric
                has_chinese = any('一' <= c <= '鿿' for c in label)
                is_numeric_label = False
                try:
                    float(label.replace(",", "").replace("%", "").replace("/", ""))
                    is_numeric_label = True
                except ValueError:
                    pass

                if has_chinese and not is_numeric_label and 2 <= len(label) <= 30 and len(value) <= 300:
                    dedup_key = label
                    if dedup_key not in seen_keys:
                        seen_keys.add(dedup_key)
                        # Clean value: replace newlines with spaces
                        clean_value = value.replace('\n', ' ').replace('\r', ' ')
                        kv_pairs.append({'label': label, 'value': clean_value})
                    i += 2
                else:
                    i += 1

        if len(kv_pairs) >= 5:  # Need at least 5 meaningful pairs
            return StructuredTable(
                title=f'{sheet_name}-项目信息',
                headers=['label', 'value'],
                rows=kv_pairs,
            )
        return None

    def _detect_horizontal_layout(self, sheet_name: str, rows: list[list[str]]) -> list[StructuredTable]:
        """Detect horizontal '属性: 值 | 属性: 值' layouts and convert to key-value tables.

        Only activated when the sheet has very few vertical tables (≤1).
        Horizontal layouts are metadata rows at the TOP of a sheet, not repeating data rows.
        """
        if len(rows) < 2:
            return []

        # ── Pre-scan: if many consecutive rows show the same paired pattern,
        #     it's data rows, not a horizontal KV layout ──
        candidate_rows: list[tuple[int, list[str], list[str]]] = []  # (ri, clean, non_empty)
        for ri, row in enumerate(rows):
            clean = [c.strip() for c in row]
            non_empty = [c for c in clean if c]
            if len(non_empty) < 4:
                continue
            # Require at least 3 labels (Chinese text) for a genuine horizontal KV row
            label_count = sum(1 for c in non_empty if any('一' <= ch <= '鿿' for ch in c))
            if label_count < 3:
                continue
            candidate_rows.append((ri, clean, non_empty))

        if not candidate_rows:
            return []

        # Heuristic: if >5 candidate rows, it's data, not KV metadata
        if len(candidate_rows) > 5:
            return []

        tables = []
        for ri, clean, non_empty in candidate_rows:
            # Count labels (Chinese text) vs values (numbers)
            label_count = 0
            numeric_count = 0
            for cell in non_empty:
                try:
                    float(cell.replace(",", "").replace("%", "").replace("/", ""))
                    numeric_count += 1
                except ValueError:
                    if any("一" <= c <= "鿿" for c in cell):
                        label_count += 1

            # Horizontal KV needs: at least 3 labels, and labels >= numeric cells
            if label_count < 3:
                continue
            if label_count < numeric_count:
                continue

            # Build KV from paired columns
            kv_rows: list[dict[str, str]] = []
            i = 0
            while i + 1 < len(clean):
                key = clean[i]
                val = clean[i + 1]
                if not key or not val:
                    i += 2
                    continue

                # Key must contain Chinese (real label) OR be a recognized short label
                has_chinese = any("一" <= c <= "鿿" for c in key)
                if not has_chinese and len(key) > 10:
                    i += 2
                    continue
                if not has_chinese:
                    # Non-Chinese key: must be very short and paired with a number
                    try:
                        float(val.replace(",", "").replace("%", ""))
                    except ValueError:
                        i += 2
                        continue

                # Value must be non-empty and reasonably short
                if len(val) > 80:
                    i += 2
                    continue

                kv_rows.append({"label": key, "value": val})
                i += 2

            if len(kv_rows) >= 3:
                tables.append(StructuredTable(
                    title=f"{sheet_name}-属性表" if ri < 3 else f"{sheet_name}-属性表{ri + 1}",
                    headers=["label", "value"],
                    rows=kv_rows,
                ))

        return tables

    def _is_header_row(self, row: list[str], all_rows: list[list[str]], ri: int) -> bool:
        """Detect if a row is a table header."""
        non_empty = [c for c in row if c]
        if not non_empty:
            return False

        # Reject: first non-empty cell is a special marker
        first_val = non_empty[0] if non_empty else ""
        if self._is_example_marker(first_val):
            return False
        # Reject: aggregate row
        if first_val.strip() in ("合计", "小计", "总计", "合  计", "合   计"):
            return False
        # Reject: first cell is a numeric 序号 (integer 1-30) → data row, not header
        try:
            fv = float(first_val.replace(",", ""))
            if fv == int(fv) and 0 < fv <= 30:
                return False
            if fv > 20:
                return False
        except ValueError:
            pass

        # Reject: row has >3 numeric values that are all integers — likely data row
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

        # Data row: 3+ integers and few labels → reject
        if int_count >= 3 and label_count <= 1:
            return False

        # Data row: dominated by numbers, no Chinese chars → reject
        has_chinese = any('一' <= c <= '鿿' for cell in non_empty for c in cell)
        if numeric_count > label_count and not has_chinese:
            return False

        # Header: mostly labels
        if label_count >= 2 and label_count >= numeric_count:
            return True

        # Check if first meaningful column contains 序号/编号
        if any(kw in non_empty[0] for kw in ["序号", "编号", "No", "NO", "月份", "序号/"]):
            return True

        # 序号 might be in second column (first col empty in some sheets)
        if len(non_empty) >= 2 and any(kw in non_empty[1] for kw in ["序号", "编号"]):
            return True

        # Check for common header keywords (need 2+ hits)
        header_keywords = ["名称", "型号", "规格", "数量", "功率", "单位", "备注", "位置",
                          "参数", "能效", "容量", "电压", "电流", "设备", "系统", "月份",
                          "产品", "成本", "消耗", "产量", "产值"]
        kw_hits = sum(1 for kw in header_keywords for cell in non_empty if kw in cell)
        if kw_hits >= 2:
            return True

        return False

    # ── Raw extraction ──

    def _extract_xls_raw(self, file_path: Path) -> dict[str, list[list]]:
        try:
            import xlrd
            wb = xlrd.open_workbook(str(file_path), formatting_info=True)
            result = {}
            for name in wb.sheet_names():
                ws = wb.sheet_by_name(name)
                rows = []
                for r in range(ws.nrows):
                    row = []
                    for c in range(ws.ncols):
                        val = ws.cell_value(r, c)
                        if isinstance(val, float):
                            if val == int(val) and abs(val) < 100000:
                                s = str(int(val))
                            else:
                                s = str(round(val, 4)).rstrip("0").rstrip(".")
                        else:
                            s = str(val).strip()
                        row.append(s)
                    if any(c for c in row):
                        rows.append(row)
                # Forward-fill merged cells
                rows = self._fill_merged_cells_xls(rows, ws)
                result[name] = rows
            return result
        except Exception as e:
            return {"_error": str(e)}

    @staticmethod
    def _fill_merged_cells_xls(rows: list[list[str]], ws) -> list[list[str]]:
        """Forward-fill empty cells that fall within xlrd merged ranges."""
        if not rows or ws.nrows == 0:
            return rows
        try:
            merged = ws.merged_cells  # list of (rlo, rhi, clo, chi)
        except Exception:
            return rows

        # Build a fill map: (r,c) → value from top-left of its merged range
        fill_map: dict[tuple[int, int], tuple[int, int]] = {}
        for rlo, rhi, clo, chi in merged:
            if rhi - rlo <= 1 and chi - clo <= 1:
                continue
            for r in range(rlo, min(rhi, len(rows))):
                for c in range(clo, chi):
                    if r == rlo and c == clo:
                        continue
                    fill_map[(r, c)] = (rlo, clo)

        for r in range(len(rows)):
            for c in range(len(rows[r])):
                if (r, c) in fill_map and not rows[r][c].strip():
                    src_r, src_c = fill_map[(r, c)]
                    if src_r < len(rows) and src_c < len(rows[src_r]):
                        rows[r][c] = rows[src_r][src_c]

        return rows

    # Error strings from formula failures
    _FORMULA_ERRORS = {"#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#N/A", "#NULL!", "#NUM!"}

    @staticmethod
    def _is_grey_font(cell) -> bool:
        """Check if a cell has grey/light/unimportant font color."""
        if not cell.font or not cell.font.color:
            return False
        color = cell.font.color
        grey_rgbs = {
            '00808080', '00C0C0C0', '00A0A0A0', '00999999',
            '00BEBEBE', '00D3D3D3', '00D9D9D9', '00BFBFBF',
            '00CCCCCC', '00E0E0E0', '00AAAAAA', '00B0B0B0',
        }
        if color.rgb and str(color.rgb) in grey_rgbs:
            return True
        if color.theme is not None and color.tint is not None and color.tint > 0.15:
            return True
        return False

    def _extract_xlsx_raw(self, file_path: Path) -> dict[str, list[list]]:
        try:
            from openpyxl import load_workbook

            wb_data = load_workbook(str(file_path), data_only=True)

            # Only load format workbook if sheets have merged cells
            wb_fmt = None
            needs_fmt = False
            for name in wb_data.sheetnames:
                try:
                    if wb_data[name].merged_cells.ranges:
                        needs_fmt = True
                        break
                except Exception:
                    pass
            if needs_fmt:
                wb_fmt = load_workbook(str(file_path), data_only=False)

            result = {}
            for name in wb_data.sheetnames:
                ws_data = wb_data[name]
                ws_fmt = wb_fmt[name] if wb_fmt else None
                rows = []
                for row in ws_data.iter_rows(values_only=True):
                    clean = []
                    for c in row:
                        if c is None:
                            clean.append("")
                        elif isinstance(c, float):
                            if c == int(c) and abs(c) < 100000:
                                clean.append(str(int(c)))
                            else:
                                clean.append(str(round(c, 4)).rstrip("0").rstrip("."))
                        elif isinstance(c, str):
                            stripped = c.strip()
                            if stripped in self._FORMULA_ERRORS:
                                clean.append(f"[ERROR]{stripped}")
                            else:
                                clean.append(stripped)
                        else:
                            clean.append(str(c).strip())
                    if any(clean):
                        rows.append(clean)

                # Forward-fill merged cells
                if ws_fmt is not None:
                    rows = self._fill_merged_cells_xlsx(rows, ws_fmt)

                # Grey-font filter: optional pass if format wb loaded
                if wb_fmt is not None:
                    ws_fmt2 = wb_fmt[name]
                    rows = self._filter_grey_rows(rows, ws_fmt2)

                result[name] = rows

            wb_data.close()
            if wb_fmt:
                wb_fmt.close()
            return result
        except Exception as e:
            return {"_error": str(e)}

    @staticmethod
    def _filter_grey_rows(rows: list[list[str]], ws) -> list[list[str]]:
        """Filter out rows where ALL non-empty cells have grey/light font."""
        if not rows:
            return rows
        grey_rgbs = {
            '00808080', '00C0C0C0', '00A0A0A0', '00999999',
            '00BEBEBE', '00D3D3D3', '00D9D9D9', '00BFBFBF',
            '00CCCCCC', '00E0E0E0', '00AAAAAA', '00B0B0B0',
        }

        def _cell_is_grey(cell) -> bool:
            if not cell.font or not cell.font.color:
                return False
            color = cell.font.color
            if color.rgb and str(color.rgb) in grey_rgbs:
                return True
            if color.theme is not None and color.tint is not None and color.tint > 0.15:
                return True
            return False

        # Build a coordinate→Cell map from the format worksheet
        cell_map = {}
        for row in ws.iter_rows(min_row=1, max_row=len(rows), values_only=False):
            for cell in row:
                if cell.value is not None:
                    cell_map[(cell.row - 1, cell.column - 1)] = cell

        # Filter: if a row is entirely grey-font, remove all its values
        filtered = []
        for ri, row in enumerate(rows):
            non_empty_cols = [ci for ci, v in enumerate(row) if v.strip()]
            if not non_empty_cols:
                filtered.append(row)
                continue
            grey_cols = [ci for ci in non_empty_cols if (ri, ci) in cell_map and _cell_is_grey(cell_map[(ri, ci)])]
            # Only filter if >80% of non-empty cells in this row are grey
            if len(grey_cols) > len(non_empty_cols) * 0.8:
                filtered.append(["" for _ in row])
            else:
                filtered.append(row)
        return filtered

    @staticmethod
    def _fill_merged_cells_xlsx(rows: list[list[str]], ws) -> list[list[str]]:
        """Forward-fill empty cells that fall within openpyxl merged ranges."""
        if not rows:
            return rows
        try:
            merged = list(ws.merged_cells.ranges)
        except Exception:
            return rows
        if not merged:
            return rows

        fill_map: dict[tuple[int, int], tuple[int, int]] = {}
        for m_range in merged:
            rlo = m_range.min_row - 1  # 0-indexed
            rhi = m_range.max_row - 1
            clo = m_range.min_col - 1
            chi = m_range.max_col - 1
            if rhi - rlo == 0 and chi - clo == 0:
                continue
            for r in range(rlo, min(rhi + 1, len(rows))):
                for c in range(clo, chi + 1):
                    if r == rlo and c == clo:
                        continue
                    fill_map[(r, c)] = (rlo, clo)

        for r in range(len(rows)):
            for c in range(len(rows[r])):
                if (r, c) in fill_map and not rows[r][c].strip():
                    src_r, src_c = fill_map[(r, c)]
                    if src_r < len(rows) and src_c < len(rows[src_r]):
                        rows[r][c] = rows[src_r][src_c]

        return rows

    # ── Legacy helpers ──

    def extract_labeled_data(self, file_path: Path, labels: list[str]) -> dict:
        sheets = self.extract_all_sheets(file_path)
        result = {}
        for sheet_name, rows in sheets.items():
            for row in rows:
                for i, cell in enumerate(row):
                    cell_clean = str(cell).strip().replace(" ", "")
                    for label in labels:
                        if label in cell_clean and i + 1 < len(row):
                            result[label] = row[i + 1]
        return result

    @staticmethod
    def extract_building_area(file_path: Path) -> dict:
        parser = XlsxParser()
        sheets = parser.extract_all_sheets(file_path)
        area_labels = ["建筑面积", "用地面积", "总建筑面积", "地上面积", "地下面积"]
        return parser.extract_labeled_data(file_path, area_labels)
