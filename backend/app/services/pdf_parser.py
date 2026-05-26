from pathlib import Path
import re


class ParsedDocument:
    def __init__(self):
        self.text_blocks: list[str] = []
        self.tables: list[list[list[str]]] = []
        self.key_value_pairs: dict[str, str] = {}
        self.pages: list[dict] = []


class PdfParser:
    def extract_text(self, file_path: Path) -> str:
        # 先试 pdfplumber
        text = ""
        try:
            import pdfplumber
            with pdfplumber.open(str(file_path)) as pdf:
                texts = []
                for page in pdf.pages:
                    t = page.extract_text()
                    if t:
                        texts.append(t)
                text = "\n".join(texts)
        except Exception:
            pass

        # pdfplumber 没取到文字 → 试 fitz (PyMuPDF)
        if not text.strip():
            text = self._extract_text_fitz(file_path)

        # 仍然空的 → 扫描件
        if not text.strip():
            text = "[此PDF为扫描件或图片型文档，无可直接提取的文字。请使用OCR工具处理后再上传。]"

        return text

    def extract_tables(self, file_path: Path) -> list[list[list[str]]]:
        try:
            import pdfplumber
            tables = []
            with pdfplumber.open(str(file_path)) as pdf:
                for page in pdf.pages:
                    page_tables = page.extract_tables()
                    for t in page_tables:
                        clean = [[str(c or "") for c in row] for row in t]
                        if any(any(c for c in row) for row in clean):
                            tables.append(clean)
            return tables
        except Exception:
            return []

    def extract_key_value_pairs(self, file_path: Path) -> dict[str, str]:
        text = self.extract_text(file_path)
        pairs = {}
        patterns = [
            (r"(建筑面积|用地面积|总建筑面积)\s*[:：]?\s*([\d,.]+)\s*(㎡|m2|平方米)?", "面积类"),
            (r"(建设单位|项目名称|项目单位)[：:]\s*(.+)", "基本信息"),
            (r"(节能率|体形系数|窗墙比|传热系数)[：:]\s*([\d.]+)", "节能参数"),
            (r"(年用电量|年耗电量|电力消耗)[：:]?\s*([\d,.]+)\s*(万kWh|万kW·h|kWh)?", "能源消耗"),
            (r"(年用气量|天然气消耗)[：:]?\s*([\d,.]+)\s*(万m3|万m³|m³)?", "能源消耗"),
        ]
        for pattern, category in patterns:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                key = m.group(1).strip()
                value = m.group(2).strip() if m.lastindex >= 2 else ""
                pairs[key] = value
        return pairs

    def extract_with_structure(self, file_path: Path) -> ParsedDocument:
        doc = ParsedDocument()
        try:
            import pdfplumber
            with pdfplumber.open(str(file_path)) as pdf:
                for i, page in enumerate(pdf.pages):
                    t = page.extract_text()
                    tables = page.extract_tables() or []
                    page_info = {"page_num": i + 1, "text": t or "", "table_count": len(tables)}
                    doc.pages.append(page_info)
                    if t:
                        doc.text_blocks.append(t)
                    for table in tables:
                        clean = [[str(c or "") for c in row] for row in table]
                        doc.tables.append(clean)
            doc.key_value_pairs = self.extract_key_value_pairs(file_path)
        except Exception:
            pass
        return doc

    def _extract_text_fitz(self, file_path: Path) -> str:
        try:
            import fitz
            doc = fitz.open(str(file_path))
            texts = [page.get_text() for page in doc]
            doc.close()
            return "\n".join(texts)
        except Exception:
            return ""
