import json
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.material import MaterialFile
from ..models.extraction import ExtractedData
from ..utils.constants import EXTRACTION_CATEGORIES, CATEGORY_KEYWORDS
from .pdf_parser import PdfParser
from .docx_parser import DocxParser, StructuredTable
from .xlsx_parser import XlsxParser
from .plain_text_parser import PlainTextParser
from .data_classifier import DataClassifier
from .data_normalizer import DataNormalizer


class DataExtractor:
    def __init__(self, ai_service=None):
        self.pdf_parser = PdfParser()
        self.docx_parser = DocxParser()
        self.xlsx_parser = XlsxParser()
        self.txt_parser = PlainTextParser()
        self.classifier = DataClassifier()
        self.normalizer = DataNormalizer()
        self.ai_service = ai_service

    async def extract_from_file(
        self,
        db: AsyncSession,
        material: MaterialFile,
        use_ai: bool = False,
        confidence_override: float = None,
        replace_existing: bool = False,
    ) -> list[ExtractedData]:
        file_path = Path(material.stored_path)
        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在: {material.stored_path}")

        if material.file_type == "pdf":
            results = await self._extract_pdf(db, material, file_path, use_ai)
        elif material.file_type in ("docx", "doc"):
            results = await self._extract_docx(db, material, file_path, use_ai)
        elif material.file_type in ("xlsx", "xls"):
            results = await self._extract_xlsx(db, material, file_path, use_ai)
        elif material.file_type in ("txt",):
            results = await self._extract_txt(db, material, file_path, use_ai)
        elif material.file_type in ("csv",):
            results = await self._extract_csv(db, material, file_path, use_ai)
        else:
            return []

        # ── Apply confidence override ──
        if confidence_override is not None:
            for r in results:
                r.confidence = confidence_override

        # ── Post-processing: normalize + dedup + validate ──
        results, warnings = self.normalizer.process(results, dedup=True, validate=True)
        for w in warnings:
            pass

        # ── Conflict resolution: replace old data with new ──
        replaced_count = 0
        if replace_existing:
            from sqlalchemy import delete as sqla_delete
            for r in results:
                stmt = sqla_delete(ExtractedData).where(
                    ExtractedData.project_id == material.project_id,
                    ExtractedData.category == r.category,
                    ExtractedData.data_key == r.data_key,
                    ExtractedData.confidence < (r.confidence or 1.0),
                )
                delete_result = await db.execute(stmt)
                replaced_count += delete_result.rowcount

        # ── Persist ──
        for r in results:
            db.add(r)

        material.extraction_status = "done"
        await db.commit()

        # Attach replaced count for caller
        for r in results:
            r._replaced_count = replaced_count

        return results

    # ═══════════════════════════════════════════════════════
    # PDF extraction
    # ═══════════════════════════════════════════════════════

    async def _extract_pdf(
        self, db: AsyncSession, material: MaterialFile,
        file_path: Path, use_ai: bool
    ) -> list[ExtractedData]:
        text = self.pdf_parser.extract_text(file_path)
        tables = self.pdf_parser.extract_tables(file_path)
        kv_pairs = self.pdf_parser.extract_key_value_pairs(file_path)

        if tables:
            return await self._extract_pdf_tables_structured(
                db, material, tables, text, use_ai
            )

        results: list[ExtractedData] = []

        for key, value in kv_pairs.items():
            category = self.classifier.classify_key(key)
            results.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category=category, data_key=key, data_value=str(value),
                source_text=f"{key}: {value}", confidence=0.8,
            ))

        if text:
            results.extend(self._classify_text_to_items(material, text))

        if use_ai and self.ai_service and text:
            results.extend(await self._ai_extract(material, text, []))

        return results

    async def _extract_pdf_tables_structured(
        self, db: AsyncSession, material: MaterialFile,
        tables: list[list[list[str]]], text: str, use_ai: bool
    ) -> list[ExtractedData]:
        results: list[ExtractedData] = []

        if text.strip():
            results.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category="project_basic_info",
                data_key=f"PDF全文: {material.original_name}",
                data_value=f"[全文 {len(text)} 字符，用于AI辅助提取参考]",
                source_text=text[:2000], confidence=0.5,
            ))

        for ti, table in enumerate(tables):
            if len(table) < 2:
                continue

            header_row = table[0]
            clean_headers = [str(h or "").replace("\n", " ").strip() for h in header_row]

            table_rows: list[dict[str, str]] = []
            prev_row: dict[str, str] = {}
            for row in table[1:]:
                non_empty_count = sum(1 for c in row if str(c or "").strip())
                if non_empty_count == 0:
                    continue

                row_dict = {}
                for ci, cell in enumerate(row):
                    val = str(cell or "").replace("\n", " ").strip()
                    if ci < len(clean_headers) and clean_headers[ci]:
                        key = clean_headers[ci]
                    else:
                        key = f"col_{ci}"
                    if not val and prev_row and key in prev_row:
                        val = prev_row.get(key, "")
                    if val:
                        row_dict[key] = val

                if row_dict:
                    table_rows.append(row_dict)
                    prev_row = row_dict

            if not table_rows:
                continue

            table_json = json.dumps({
                "headers": clean_headers, "rows": table_rows,
            }, ensure_ascii=False)

            results.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category="building_parameters",
                data_key=f"PDF表格{ti + 1}: {material.original_name}",
                data_value=f"{len(table_rows)} 行 x {len(clean_headers)} 列",
                source_text=table_json[:2000], confidence=0.85,
            ))

            for row in table_rows:
                row_key = (
                    row.get("序号") or row.get("序\n号") or
                    row.get("审查内容") or row.get("审查\n内容") or
                    next((v for k, v in row.items() if "col_0" not in k and len(str(v)) < 20), "")
                )
                if row_key and len(str(row_key)) >= 1:
                    params = {k: v for k, v in row.items() if v and k not in ("序号", "序\n号")}
                    results.append(ExtractedData(
                        project_id=material.project_id, material_id=material.id,
                        category="building_parameters",
                        data_key=f"审查项: {str(row_key)[:80]}",
                        data_value=json.dumps(params, ensure_ascii=False),
                        source_text=f"{material.original_name} 表格{ti + 1}",
                        confidence=0.8,
                    ))

        return results

    # ═══════════════════════════════════════════════════════
    # DOCX extraction (enhanced)
    # ═══════════════════════════════════════════════════════

    async def _extract_docx(
        self, db: AsyncSession, material: MaterialFile,
        file_path: Path, use_ai: bool
    ) -> list[ExtractedData]:
        results: list[ExtractedData] = []

        text = self.docx_parser.extract_text(file_path)
        raw_tables = self.docx_parser.extract_tables(file_path)

        # ── 1. Extract paragraph-level KV pairs ──
        kv_pairs = self.docx_parser.extract_kv_from_paragraphs(file_path)
        for key, value in kv_pairs.items():
            category = self.classifier.classify_key(key)
            results.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category=category, data_key=key, data_value=value,
                source_text=f"{key}: {value}", confidence=0.8,
            ))

        # ── 2. Extract structured tables (with header detection) ──
        structured_tables = self.docx_parser.extract_structured_tables(file_path)
        table_json_list: list[dict] = []
        for st in structured_tables:
            tbl_dict = {
                "title": st.title,
                "headers": st.headers,
                "rows": st.rows,
            }
            table_json_list.append(tbl_dict)

            results.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category="equipment_list",
                data_key=f"DOCX表: {st.title}",
                data_value=f"{len(st.rows)} 行 x {len(st.headers)} 列 | headers: {', '.join(st.headers[:8])}",
                source_text=json.dumps(tbl_dict, ensure_ascii=False)[:2000],
                confidence=0.85,
            ))

            # Per-row extraction
            for row in st.rows:
                device_name = (
                    row.get("设备名称") or row.get("型号规格") or
                    row.get("设备") or row.get("名称") or ""
                )
                if not device_name and st.headers:
                    for h in st.headers:
                        if h and "序号" not in h and "编号" not in h:
                            v = row.get(h, "")
                            if v and len(v) > 1:
                                device_name = v
                                break
                if device_name and device_name.strip():
                    params = {k: v for k, v in row.items() if v and k not in ("序号", "编号", "")}
                    results.append(ExtractedData(
                        project_id=material.project_id, material_id=material.id,
                        category="equipment_list",
                        data_key=f"{st.title}: {device_name.strip()[:80]}",
                        data_value=json.dumps(params, ensure_ascii=False),
                        source_text=f"{st.title}",
                        confidence=0.8,
                    ))

        # ── 3. Extract 2-column KV tables ──
        kv_tables = self.docx_parser.extract_kv_tables(file_path)
        for kv_table in kv_tables:
            for key, value in kv_table.items():
                category = self.classifier.classify_key(key)
                results.append(ExtractedData(
                    project_id=material.project_id, material_id=material.id,
                    category=category, data_key=key, data_value=value,
                    source_text=f"DOCX-KV表: {key}={value}", confidence=0.75,
                ))

        # ── 4. Classify remaining raw tables ──
        for table in raw_tables:
            for row in table:
                row_text = " ".join(str(c) for c in row)
                category, key, value = self.classifier.classify_table_row(row)
                if key:
                    results.append(ExtractedData(
                        project_id=material.project_id, material_id=material.id,
                        category=category, data_key=key, data_value=str(value),
                        source_text=row_text[:500], confidence=0.6,
                    ))

        # ── 5. Text line classification ──
        if text:
            results.extend(self._classify_text_to_items(material, text))

        # ── 6. AI extraction with table context ──
        if use_ai and self.ai_service and (text or table_json_list):
            results.extend(await self._ai_extract(material, text, table_json_list))

        return results

    # ═══════════════════════════════════════════════════════
    # XLSX/XLS extraction (enhanced)
    # ═══════════════════════════════════════════════════════

    async def _extract_xlsx(
        self, db: AsyncSession, material: MaterialFile,
        file_path: Path, use_ai: bool
    ) -> list[ExtractedData]:
        # Already enhanced: merged cells + horizontal layout in XlsxParser
        return await self._extract_from_spreadsheet_structured(
            db, material, file_path
        )

    async def _extract_from_spreadsheet_structured(
        self, db: AsyncSession, material: MaterialFile, file_path: Path
    ) -> list[ExtractedData]:
        structured = self.xlsx_parser.extract_structured(file_path)

        results: list[ExtractedData] = []

        results.append(ExtractedData(
            project_id=material.project_id, material_id=material.id,
            category="equipment_list",
            data_key=f"表格文件: {material.original_name}",
            data_value=f"[共 {len(structured)} 个工作表]",
            source_text="电子表格结构化解析",
            confidence=0.95,
        ))

        table_json_list: list[dict] = []

        for sheet in structured:
            for table in sheet.tables:
                if not table.rows:
                    continue

                table_json = json.dumps({
                    "sheet": sheet.name,
                    "title": table.title,
                    "headers": table.headers,
                    "rows": table.rows,
                }, ensure_ascii=False)
                table_json_list.append({
                    "sheet": sheet.name,
                    "title": table.title,
                    "headers": table.headers,
                    "rows": table.rows,
                })

                # Check if this is a horizontal-layout KV table
                is_horizontal_kv = (
                    table.headers == ["label", "value"] and
                    "水平布局" in table.title
                )

                if is_horizontal_kv:
                    # Extract KV pairs from horizontal layout
                    for row in table.rows:
                        key = row.get("label", "")
                        value = row.get("value", "")
                        if key and value:
                            category = self.classifier.classify_key(key)
                            results.append(ExtractedData(
                                project_id=material.project_id, material_id=material.id,
                                category=category, data_key=key, data_value=value,
                                source_text=f"{sheet.name}: {key}={value}",
                                confidence=0.75,
                            ))
                else:
                    results.append(ExtractedData(
                        project_id=material.project_id, material_id=material.id,
                        category="equipment_list",
                        data_key=f"表: {sheet.name} - {table.title[:60]}",
                        data_value=f"{len(table.rows)} 行 x {len(table.headers)} 列 | headers: {', '.join(table.headers[:8])}",
                        source_text=table_json[:2000], confidence=0.9,
                    ))

                # Per-row device extraction
                for row in table.rows:
                    device_name = (
                        row.get("设备名称") or row.get("型号规格") or
                        row.get("设备") or row.get("名称") or
                        row.get("电：设备名称") or ""
                    )
                    if not device_name and table.headers:
                        for h in table.headers:
                            if h and "序号" not in h and "编号" not in h:
                                v = row.get(h, "")
                                if v and len(v) > 1:
                                    device_name = v
                                    break

                    if device_name and device_name.strip():
                        params = {k: v for k, v in row.items() if v and k not in ("序号", "编号", "")}
                        results.append(ExtractedData(
                            project_id=material.project_id, material_id=material.id,
                            category="equipment_list",
                            data_key=f"{sheet.name}: {device_name.strip()[:80]}",
                            data_value=json.dumps(params, ensure_ascii=False),
                            source_text=f"{sheet.name} - {table.title}",
                            confidence=0.85,
                        ))

                    # ── General column-level classification ──
                    # Classify every meaningful column:value pair in every row
                    skip_keys = {"序号", "编号", "col_6", "col_7", ""}
                    for col_key, col_val in row.items():
                        if not col_val or not str(col_val).strip():
                            continue
                        if col_key in skip_keys or col_key.startswith("col_"):
                            continue
                        val_str = str(col_val).strip()
                        if len(val_str) < 1 or len(val_str) > 500:
                            continue

                        category = self.classifier.classify_key(col_key)
                        if category == "other":
                            continue

                        dedup_key = f"{sheet.name}|{col_key}|{val_str[:40]}"
                        already_exists = any(
                            r.data_key == col_key and r.data_value == val_str and r.category == category
                            for r in results
                        )
                        if already_exists:
                            continue

                        results.append(ExtractedData(
                            project_id=material.project_id, material_id=material.id,
                            category=category,
                            data_key=col_key,
                            data_value=val_str,
                            source_text=f"{sheet.name}/{table.title}: {col_key}={val_str[:200]}",
                            confidence=0.7,
                        ))

        # AI extraction with table context (for the markdown/full text)
        if self.ai_service:
            markdown = self.xlsx_parser.to_markdown(file_path)
            if markdown.strip():
                # Use table-augmented extraction
                ai_data = await self.ai_service.extract_data_with_tables(
                    text="", table_json_list=table_json_list
                )
                if ai_data and "_raw_response" not in ai_data:
                    for key, value in ai_data.items():
                        if value:
                            category = self.classifier.classify_key(key)
                            exists = any(
                                r.data_key == key and r.category == category
                                for r in results
                            )
                            if not exists:
                                results.append(ExtractedData(
                                    project_id=material.project_id, material_id=material.id,
                                    category=category, data_key=str(key),
                                    data_value=str(value),
                                    source_text=f"AI表格提取: {key}={value}",
                                    confidence=0.85, is_ai_generated=True,
                                ))

        return results

    # ═══════════════════════════════════════════════════════
    # TXT extraction (NEW)
    # ═══════════════════════════════════════════════════════

    async def _extract_txt(
        self, db: AsyncSession, material: MaterialFile,
        file_path: Path, use_ai: bool
    ) -> list[ExtractedData]:
        results: list[ExtractedData] = []

        text = self.txt_parser.extract_text(file_path)
        if not text.strip():
            return results

        # ── 1. Extract KV pairs from whole document ──
        kv_pairs = self.txt_parser.extract_key_value_pairs(file_path)
        for key, value in kv_pairs.items():
            category = self.classifier.classify_key(key)
            results.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category=category, data_key=key, data_value=value,
                source_text=f"{key}: {value}", confidence=0.8,
            ))

        # ── 2. Extract paragraph blocks ──
        blocks = self.txt_parser.extract_paragraphs(file_path)
        for block in blocks:
            # KV pairs within the block
            for key, value in block.kv_pairs.items():
                category = self.classifier.classify_key(key)
                results.append(ExtractedData(
                    project_id=material.project_id, material_id=material.id,
                    category=category, data_key=key, data_value=value,
                    source_text=f"{block.title} / {key}: {value}", confidence=0.7,
                ))

        # ── 3. Text line classification ──
        results.extend(self._classify_text_to_items(material, text))

        # ── 4. Markdown table extraction ──
        md_tables = self.txt_parser.extract_markdown_tables(file_path)
        table_json_list: list[dict] = []
        for mdt in md_tables:
            tbl_dict = {
                "title": mdt.title,
                "headers": mdt.headers,
                "rows": mdt.rows,
            }
            table_json_list.append(tbl_dict)

            results.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category="building_parameters",
                data_key=f"审查表: {mdt.title}",
                data_value=f"{len(mdt.rows)} 行 x {len(mdt.headers)} 列 | headers: {', '.join(mdt.headers[:8])}",
                source_text=json.dumps(tbl_dict, ensure_ascii=False)[:2000],
                confidence=0.85,
            ))

            # Per-row extraction
            for row in mdt.rows:
                row_key = (
                    row.get("序号") or row.get("审查内容") or
                    next((v for k, v in row.items() if "审查" in k), "")
                )
                if not row_key:
                    # Use first meaningful column
                    for k, v in row.items():
                        if v and k not in ("序号", "编号", "") and len(v) < 40:
                            row_key = v
                            break
                if row_key and len(str(row_key)) >= 1:
                    params = {k: v for k, v in row.items() if v and k not in ("序号", "编号", "")}
                    results.append(ExtractedData(
                        project_id=material.project_id, material_id=material.id,
                        category="building_parameters",
                        data_key=f"审查项: {str(row_key)[:80]}",
                        data_value=json.dumps(params, ensure_ascii=False),
                        source_text=f"{material.original_name} - {mdt.title}",
                        confidence=0.8,
                    ))

        # ── 5. AI extraction ──
        if use_ai and self.ai_service:
            results.extend(await self._ai_extract(material, text, table_json_list))

        return results

    # ═══════════════════════════════════════════════════════
    # CSV extraction (NEW)
    # ═══════════════════════════════════════════════════════

    async def _extract_csv(
        self, db: AsyncSession, material: MaterialFile,
        file_path: Path, use_ai: bool
    ) -> list[ExtractedData]:
        results: list[ExtractedData] = []

        # ── 1. Structured table extraction ──
        tables = self.txt_parser.extract_structured(file_path)
        for table in tables:
            table_json = json.dumps({
                "title": table.title,
                "headers": table.headers,
                "rows": table.rows,
            }, ensure_ascii=False)

            results.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category="equipment_list",
                data_key=f"CSV表: {table.title}",
                data_value=f"{len(table.rows)} 行 x {len(table.headers)} 列 | headers: {', '.join(table.headers[:8])}",
                source_text=table_json[:2000], confidence=0.9,
            ))

            # Per-row extraction
            for row in table.rows:
                for key, value in row.items():
                    if value and not key.startswith("col_"):
                        category = self.classifier.classify_key(key)
                        exists = any(
                            r.data_key == key and r.category == category
                            for r in results
                        )
                        if not exists:
                            results.append(ExtractedData(
                                project_id=material.project_id, material_id=material.id,
                                category=category, data_key=key, data_value=value,
                                source_text=f"CSV/{table.title}/{key}={value}",
                                confidence=0.8,
                            ))

            # Per-row device extraction
            for row in table.rows:
                device_name = (
                    row.get("设备名称") or row.get("型号规格") or
                    row.get("设备") or row.get("名称") or ""
                )
                if not device_name and table.headers:
                    for h in table.headers:
                        if h and "序号" not in h and "编号" not in h:
                            v = row.get(h, "")
                            if v and len(v) > 1:
                                device_name = v
                                break
                if device_name and device_name.strip():
                    params = {k: v for k, v in row.items() if v and k not in ("序号", "编号", "")}
                    results.append(ExtractedData(
                        project_id=material.project_id, material_id=material.id,
                        category="equipment_list",
                        data_key=f"CSV/{table.title}: {device_name.strip()[:80]}",
                        data_value=json.dumps(params, ensure_ascii=False),
                        source_text=f"CSV/{table.title}",
                        confidence=0.8,
                    ))

        # ── 2. Flat row classification ──
        flat_rows = self.txt_parser.extract_flat_rows(file_path)
        for row in flat_rows:
            row_text = " ".join(c for c in row)
            category, key, value = self.classifier.classify_table_row(row)
            if key:
                results.append(ExtractedData(
                    project_id=material.project_id, material_id=material.id,
                    category=category, data_key=key, data_value=str(value),
                    source_text=row_text[:500], confidence=0.6,
                ))

        # ── 3. AI extraction from CSV markdown representation ──
        if use_ai and self.ai_service:
            text = self.txt_parser.extract_text(file_path)
            table_json_list = [
                {"title": t.title, "headers": t.headers, "rows": t.rows}
                for t in tables
            ]
            results.extend(await self._ai_extract(material, text, table_json_list))

        return results

    # ═══════════════════════════════════════════════════════
    # Shared helpers
    # ═══════════════════════════════════════════════════════

    def _classify_text_to_items(
        self, material: MaterialFile, text: str
    ) -> list[ExtractedData]:
        """Run expanded classifier on text and return ExtractedData items."""
        items: list[ExtractedData] = []
        line_results = self.classifier.classify_text_lines(text)
        for item in line_results:
            items.append(ExtractedData(
                project_id=material.project_id, material_id=material.id,
                category=item.get("category", "other"),
                data_key=item.get("key", ""),
                data_value=item.get("value", ""),
                data_unit=item.get("unit", ""),
                source_text=item.get("source", "")[:500],
                confidence=item.get("confidence", 0.5),
            ))
        return items

    async def _ai_extract(
        self, material: MaterialFile, text: str,
        table_json_list: list[dict],
    ) -> list[ExtractedData]:
        """Run AI extraction with text + optional table context."""
        items: list[ExtractedData] = []
        try:
            if table_json_list:
                ai_data = await self.ai_service.extract_data_with_tables(
                    text=text[:6000], table_json_list=table_json_list
                )
            else:
                ai_data = await self.ai_service.extract_data_from_text(text[:12000])

            if ai_data and "_raw_response" not in ai_data:
                for key, value in ai_data.items():
                    if value:
                        category = self.classifier.classify_key(key)
                        items.append(ExtractedData(
                            project_id=material.project_id, material_id=material.id,
                            category=category, data_key=str(key),
                            data_value=str(value),
                            source_text=f"AI提取: {key}={value}",
                            confidence=0.85, is_ai_generated=True,
                        ))
        except Exception:
            pass
        return items
