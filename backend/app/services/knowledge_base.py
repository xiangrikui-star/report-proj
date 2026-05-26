"""
双向量库 RAG 服务 — 通用知识库 + 项目素材库
- GeneralKB: 节能规范、公式、案例 (collection: general_energy)
- ProjectKB: 项目专属素材 (collection: project_{id})
"""
import os
import re
import json
import shutil
from pathlib import Path
from typing import Optional

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma
from langchain_community.embeddings.fastembed import FastEmbedEmbeddings
from langchain_core.documents import Document

from .rag_enhanced import BM25Index

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


class KnowledgeBase:
    """Base class with collection-based isolation + Hybrid Search (BM25 + Vector)."""

    def __init__(self, persist_dir: Path, collection_name: str = "default"):
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=800, chunk_overlap=120,
            separators=["\n\n", "\n", "。", "；", ".", ";", " ", ""],
        )
        self._embeddings = None
        self._vectorstore: Optional[Chroma] = None
        self._bm25: Optional[BM25Index] = None
        self._bm25_loaded: bool = False
        self._json_cache: dict[str, dict] = {}  # source_name -> parsed JSON standards

    @property
    def embeddings(self):
        if self._embeddings is None:
            self._embeddings = FastEmbedEmbeddings(
                model_name="BAAI/bge-small-zh-v1.5",
                max_length=512,
                cache_dir=str(BACKEND_DIR / "data" / "embedding_cache"),
            )
        return self._embeddings

    @property
    def vectorstore(self) -> Chroma:
        if self._vectorstore is None:
            self._vectorstore = Chroma(
                collection_name=self.collection_name,
                persist_directory=str(self.persist_dir),
                embedding_function=self.embeddings,
            )
        return self._vectorstore

    # ── file loading ──

    def load_text_from_file(self, file_path: Path) -> str:
        ext = file_path.suffix.lower()
        if ext == ".pdf":      return self._load_pdf(file_path)
        elif ext == ".docx":   return self._load_docx(file_path)
        elif ext in (".xlsx", ".xls"): return self._load_xlsx(file_path)
        elif ext in (".txt", ".csv", ".md"): return file_path.read_text(encoding="utf-8", errors="replace")
        return ""

    def _load_pdf(self, path: Path) -> str:
        try:
            import pdfplumber
            texts = []
            with pdfplumber.open(str(path)) as pdf:
                for page in pdf.pages:
                    t = page.extract_text()
                    if t: texts.append(t)
            return "\n".join(texts)
        except Exception:
            return ""

    def _load_docx(self, path: Path) -> str:
        try:
            from docx import Document
            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception:
            return ""

    def _load_xlsx(self, path: Path) -> str:
        try:
            from openpyxl import load_workbook
            wb = load_workbook(str(path), data_only=True)
            lines = []
            for name in wb.sheetnames:
                ws = wb[name]
                lines.append(f"Sheet: {name}")
                for row in ws.iter_rows(values_only=True):
                    vals = [str(c) for c in row if c is not None]
                    if vals: lines.append(" | ".join(vals))
            wb.close()
            return "\n".join(lines)
        except Exception:
            return ""

    # ── indexing ──

    def _preprocess_text(self, text: str, source_name: str) -> str:
        """Clean text for vector indexing. Also cache extracted JSON data."""
        import re

        # 0. Extract and cache JSON blocks before stripping
        json_matches = list(re.finditer(r'```json\s*\n(.*?)\n```', text, re.DOTALL))
        for m in json_matches:
            try:
                self._json_cache[source_name] = json.loads(m.group(1))
                self._save_json_to_db(source_name, self._json_cache[source_name])
            except Exception:
                pass

        # 1. Strip JSON code blocks from vector text
        text = re.sub(r'```json\s*\n.*?\n```', '', text, flags=re.DOTALL)

        # 2. Strip YAML frontmatter
        text = re.sub(r'^---\s*\n.*?\n---\s*\n', '', text, flags=re.DOTALL)

        # 3. Remove noise sections
        noise_patterns = [
            r'### 不适用对象\s*\n.*?(?=\n---|\n##|\Z)',
            r'## 专利声明\s*\n.*?(?=\n---|\n##|\Z)',
        ]
        for pat in noise_patterns:
            text = re.sub(pat, '', text, flags=re.DOTALL)

        # 4. Detect transformer type and prefix sections
        is_dry = '干式' in source_name or '干式' in text[:500]
        is_oil = '油浸式' in source_name or '油浸式' in text[:500]
        type_tag = ''
        if is_dry and not is_oil:
            type_tag = '[干式] '
        elif is_oil and not is_dry:
            type_tag = '[油浸式] '
        else:
            m = re.search(r'transformer_type:\s*(\S+)', text)
            if m:
                type_tag = f'[{m.group(1)}] '

        if type_tag:
            text = re.sub(r'(### 容量 \d+)', type_tag + r'\1', text)
            text = re.sub(r'(# 表\d+)', type_tag + r'\1', text, count=1)

        return text

    def index_file(self, file_path: Path) -> int:
        text = self.load_text_from_file(file_path)
        if not text.strip():
            return 0
        text = self._preprocess_text(text, file_path.name)
        chunks = self.splitter.split_text(text)
        docs = []
        for c in chunks:
            chunk_type = self._classify_chunk_type(c)
            docs.append(Document(
                page_content=c,
                metadata={
                    "source": str(file_path),
                    "filename": file_path.name,
                    "chunk_type": chunk_type,
                },
            ))
        self.vectorstore.add_documents(docs)
        self._bm25_loaded = False
        return len(chunks)

    def index_text(self, text: str, source_name: str = "manual") -> int:
        if not text.strip():
            return 0
        text = self._preprocess_text(text, source_name)
        chunks = self.splitter.split_text(text)
        docs = []
        for c in chunks:
            chunk_type = self._classify_chunk_type(c)
            docs.append(Document(
                page_content=c,
                metadata={
                    "source": source_name,
                    "filename": source_name,
                    "chunk_type": chunk_type,
                },
            ))
        self.vectorstore.add_documents(docs)
        self._bm25_loaded = False
        return len(chunks)

    def _ensure_bm25(self):
        """Lazy-load BM25 index and JSON cache from disk."""
        if self._bm25_loaded and self._bm25 is not None:
            # Also try to load JSON cache if empty
            if not self._json_cache:
                self._load_json_cache()
            return
        try:
            col = self.vectorstore._collection
            if col and col.count() > 0:
                all_data = col.get(include=["documents", "metadatas"])
                docs = []
                for i, content in enumerate(all_data.get("documents", [])):
                    meta = all_data.get("metadatas", [{}])[i] if i < len(all_data.get("metadatas", [])) else {}
                    docs.append({
                        "content": content,
                        "source": meta.get("filename", meta.get("source", "")),
                        "chunk_index": i,
                    })
                if docs:
                    self._bm25 = BM25Index()
                    self._bm25.index(docs)
        except Exception:
            self._bm25 = BM25Index()
        self._load_json_cache()
        self._bm25_loaded = True

    def _save_json_to_db(self, source_name: str, jd: dict):
        """Persist parsed JSON standard data to SQLite (synchronous)."""
        import sqlite3
        from ..config import settings
        try:
            db_path = settings.DATABASE_URL.replace("sqlite+aiosqlite:///", "")
            conn = sqlite3.connect(db_path)
            conn.execute("""CREATE TABLE IF NOT EXISTS standard_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_name TEXT UNIQUE,
                standard_id TEXT DEFAULT '',
                table_id TEXT DEFAULT '',
                voltage_level TEXT DEFAULT '',
                transformer_type TEXT DEFAULT '',
                capacity_count INTEGER DEFAULT 0,
                data_json TEXT DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""")
            caps = jd.get("容量表", {})
            data_str = json.dumps(jd, ensure_ascii=False)
            conn.execute(
                """INSERT OR REPLACE INTO standard_data
                   (source_name, standard_id, table_id, voltage_level,
                    transformer_type, capacity_count, data_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (source_name, jd.get("standard_id", ""), jd.get("table_id", ""),
                 jd.get("voltage_level", ""), jd.get("transformer_type", ""),
                 len(caps), data_str)
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    def _load_json_cache(self):
        """Load JSON standard data from SQLite into memory cache."""
        import sqlite3, logging
        from ..config import settings
        if self._json_cache:
            return  # already loaded
        _log = logging.getLogger("kb_json")
        try:
            db_path = settings.DATABASE_URL.replace("sqlite+aiosqlite:///", "")
            if db_path.startswith("./"):
                from pathlib import Path as _Path
                db_path = str(_Path(__file__).resolve().parent.parent.parent / db_path.lstrip("./"))
            _log.info(f"Loading JSON cache from {db_path}")
            conn = sqlite3.connect(db_path)
            rows = conn.execute(
                "SELECT source_name, data_json FROM standard_data"
            ).fetchall()
            for src, data_str in rows:
                try:
                    self._json_cache[src] = json.loads(data_str)
                except Exception:
                    pass
            conn.close()
        except Exception as e:
            import logging
            logging.getLogger("kb_json").error(f"Failed to load JSON cache: {e}")

    @staticmethod
    def _classify_chunk_type(text: str) -> str:
        """Classify chunk by content type for retrieval weighting.
        - 'data': numerical tables, capacity-specific data, facts (default)
        - 'overview': introductory text, version history (filtered in search)
        """
        t80 = text[:200]
        if any(kw in t80 for kw in ['前言', '版本变更', '专利声明']):
            return 'overview'
        return 'data'  # default: treat as useful data

    def index_directory(self, dir_path: Path) -> dict:
        results = {"total_files": 0, "total_chunks": 0, "failed": []}
        supported = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".txt", ".csv", ".md"}
        for file_path in sorted(dir_path.rglob("*")):
            if file_path.is_file() and file_path.suffix.lower() in supported:
                try:
                    chunks = self.index_file(file_path)
                    results["total_files"] += 1
                    results["total_chunks"] += chunks
                except Exception as e:
                    results["failed"].append({"file": file_path.name, "error": str(e)})
        return results

    # ── hybrid search: BM25 + Vector → RRF fusion ──

    def search(self, query: str, top_k: int = 8,
               vector_weight: float = 0.45, bm25_weight: float = 0.55) -> list[dict]:
        """Hybrid search: BM25 keyword + Vector semantic → RRF fusion.
        BM25 excels at exact keyword matching (油浸式 vs 干式),
        Vector excels at semantic similarity (变压器 → 配电变压器).
        """
        self._ensure_bm25()  # lazy-load BM25 from disk
        fetch_k = max(top_k * 4, 40)
        RRF_K = 60

        # ── 1. Vector search ──
        vec_results: dict[str, dict] = {}
        try:
            vec_docs = self.vectorstore.similarity_search(query, k=fetch_k)
            for rank, doc in enumerate(vec_docs):
                ct = doc.metadata.get("chunk_type", "")
                if ct == "overview":
                    continue
                key = f"{doc.metadata.get('filename','')}:{doc.page_content[:80]}"
                vec_results[key] = {
                    "content": doc.page_content,
                    "source": doc.metadata.get("filename", ""),
                    "chunk_type": ct,
                    "vec_rank": rank + 1,
                }
        except Exception:
            pass

        # ── 2. BM25 keyword search ──
        bm25_results: dict[str, dict] = {}
        if self._bm25:
            try:
                bm25_hits = self._bm25.search(query, top_k=fetch_k)
                for rank, (idx, score) in enumerate(bm25_hits):
                    doc = self._bm25.get_doc(idx)
                    key = f"{doc.get('source','')}:{doc.get('content','')[:80]}"
                    bm25_results[key] = {
                        "content": doc.get("content", ""),
                        "source": doc.get("source", ""),
                        "chunk_type": "data",
                        "bm25_rank": rank + 1,
                        "bm25_raw": round(score, 4),
                    }
            except Exception:
                pass

        # ── 3. RRF fusion ──
        fused: dict[str, dict] = {}
        for key, info in vec_results.items():
            fused[key] = dict(info)
            fused[key]["_rrf"] = vector_weight / (RRF_K + info["vec_rank"])

        for key, info in bm25_results.items():
            bm25_rrf = bm25_weight / (RRF_K + info["bm25_rank"])
            if key in fused:
                fused[key]["_rrf"] += bm25_rrf
                fused[key]["bm25_rank"] = info["bm25_rank"]
                fused[key]["bm25_raw"] = info.get("bm25_raw", 0)
            else:
                fused[key] = dict(info)
                content = info.get("content", "")
                has_table_data = "|" in content and "---" in content
                bm25_raw = info.get("bm25_raw", 0)

                # Fixed synthetic score for BM25-only results (deterministic)
                if has_table_data and bm25_raw > 0.3:
                    fused[key]["_rrf"] = bm25_rrf + 0.004  # fixed small boost
                else:
                    fused[key]["_rrf"] = bm25_rrf

        # Sort by RRF score descending
        sorted_results = sorted(fused.items(), key=lambda x: x[1].get("_rrf", 0), reverse=True)

        results = []
        for key, info in sorted_results:
            results.append({
                "content": info.get("content", ""),
                "source": info.get("source", ""),
                "score": round(info.get("_rrf", 0), 6),
                "chunk_type": info.get("chunk_type", ""),
                "bm25_rank": info.get("bm25_rank"),
                "vec_rank": info.get("vec_rank"),
            })
            if len(results) >= top_k * 2:
                break

        # ── 4. Text re-ranking ──
        results = self._rerank_by_keywords(query, results)
        return results[:top_k]

    @staticmethod
    def _rerank_by_keywords(query: str, docs: list[dict]) -> list[dict]:
        """Boost documents that contain key query terms in their content.
        Handles type disambiguation (油浸式 vs 干式) and capacity matching (2000kVA).
        """
        import re

        # Extract key signals from query
        type_signals = []
        if '干式' in query:
            type_signals.append('干式')
        if '油浸式' in query or '油浸' in query:
            type_signals.append('油浸式')
        # Capacity: match patterns like 2000kVA, 630kVA, 30kVA
        cap_match = re.search(r'(\d+)\s*kVA', query)
        cap_signal = cap_match.group(1) + 'kVA' if cap_match else None

        boost = 0.10  # score boost per keyword match

        for doc in docs:
            content = doc.get('content', '')
            src = doc.get('source', '')
            score = doc.get('score', 0) or 0

            # Type match boost
            type_matches = sum(1 for t in type_signals if t in content or t in src)
            score += boost * type_matches

            # Capacity exact match boost
            if cap_signal and cap_signal in content:
                score += 0.50

            # Fact chunk boost for explanation/comparison queries
            fact_kw = ['区别', '为什么', '百分之几', '是什么', '含义', '概览', '分段', '规则']
            if any(kw in query for kw in fact_kw) and '事实清单' in content:
                score += 0.50

            # Penalize type mismatch
            if type_signals:
                opposing = '干式' if '油浸式' in type_signals else ('油浸式' if '干式' in type_signals else None)
                if opposing and opposing in content and all(t not in content for t in type_signals):
                    score -= 0.20

            doc['score'] = round(max(score, 0.1), 4)

        return sorted(docs, key=lambda d: d.get('score', 0), reverse=True)

    def search_context(self, query: str, top_k: int = 5) -> str:
        docs = self.search(query, top_k)
        return "\n\n---\n\n".join(
            f"[来源: {d['source']}]\n{d['content']}" for d in docs
        )

    # ── stats ──

    def get_stats(self) -> dict:
        try:
            col = self.vectorstore._collection
            count = col.count() if col else 0
        except Exception:
            count = 0
        return {"total_chunks": count, "collection": self.collection_name,
                "storage_dir": str(self.persist_dir)}

    def lookup_json(self, query: str) -> str:
        """Lookup JSON standards data. Returns specific capacities if mentioned,
        or a full markdown table if the query asks for a general overview."""
        self._load_json_cache()  # always reload (cheap if already loaded)
        import re, logging
        _log = logging.getLogger("kb_json")
        if not self._json_cache:
            _log.warning("JSON cache is empty after load attempt")
            return ""

        # Match transformer type and voltage from query
        q_volt = None
        for v in ['10kV','35kV','66kV','110kV']:
            if v in query: q_volt = v; break
        q_type = None
        if '干式' in query: q_type = '干式'
        elif '油浸' in query: q_type = '油浸式'
        q_table = None
        tm = re.search(r'表\s*(\d+)', query)
        if tm: q_table = f'表{tm.group(1)}'

        # Extract capacities: match "2000kVA", "2000 kVA", and "SCB18-2500" → "2500kVA"
        caps_in_query = re.findall(r'(\d+)\s*kVA', query)
        caps_in_query = [f'{c}kVA' for c in caps_in_query]
        # Also match transformer model numbers like SCB18-2500, SCB10-2000
        model_caps = re.findall(r'SCB\d+[- ](\d+)', query, re.IGNORECASE)
        for c in model_caps:
            cap_str = f'{c}kVA'
            if cap_str not in caps_in_query:
                caps_in_query.append(cap_str)
        # Also match bare capacity mentions like "容量2500" or "2500kVA变压器"
        bare_caps = re.findall(r'(?:容量|额定)[^\d]*(\d+)\s*(?:kVA|KVA|kva)?', query, re.IGNORECASE)
        for c in bare_caps:
            cap_str = f'{c}kVA'
            if cap_str not in caps_in_query:
                caps_in_query.append(cap_str)
        is_overview = (q_table is not None
                       or any(kw in query for kw in ['能效等级','能效限值','能效标准','标准数据',
                                                      '全部','所有容量','完整','数据','表格','表1','表2',
                                                      '空载损耗','负载损耗','损耗数据','参数','限值']))

        results = []
        for src, jd in self._json_cache.items():
            tbl = jd.get('容量表', {})
            if not tbl: continue
            # Filter by voltage/type/table if specified
            if q_volt and q_volt not in jd.get('voltage_level',''): continue
            if q_type and q_type not in jd.get('transformer_type',''): continue
            if q_table and q_table != jd.get('table_id',''): continue

            if caps_in_query:
                # Specific capacity query — return detailed rows
                for cap in caps_in_query:
                    if cap in tbl:
                        entry = tbl[cap]
                        lines = [f"### {jd.get('table_id','')} {jd.get('voltage_level','')} {jd.get('transformer_type','')} {cap}"]
                        lines.append(f"短路阻抗: {entry.get('短路阻抗','?')}")
                        for level in ['1级','2级','3级']:
                            if level not in entry: continue
                            lv = entry[level]
                            if '电工钢带' in lv:
                                e = lv['电工钢带']
                                ld = f"  {level} 电工钢带: 空载={e.get('空载损耗','?')}W"
                                if '负载损耗' in e:
                                    for k, v in e['负载损耗'].items():
                                        ld += f" 负载({k})={v}W"
                                lines.append(ld)
                            if '非晶合金' in lv:
                                e = lv['非晶合金']
                                ld = f"  {level} 非晶合金: 空载={e.get('空载损耗','?')}W"
                                if '负载损耗' in e:
                                    for k, v in e['负载损耗'].items():
                                        ld += f" 负载({k})={v}W"
                                lines.append(ld)
                            if '空载损耗' in lv:
                                lines.append(f"  {level}: 空载={lv.get('空载损耗','?')}kW 负载={lv.get('负载损耗','?')}kW")
                        results.append('\n'.join(lines))

            elif is_overview or q_table:
                # General overview — return full markdown table
                title = f"{jd.get('table_id','')} {jd.get('voltage_level','')} {jd.get('transformer_type','')}"
                lines = [f"### {title}"]
                meta = []
                if jd.get('短路阻抗分段'):
                    meta.append(f"短路阻抗: {json.dumps(jd['短路阻抗分段'], ensure_ascii=False)}")
                if jd.get('Yyn0规则'):
                    meta.append(f"联结组规则: {jd['Yyn0规则']}")
                if jd.get('非晶比例'):
                    meta.append(f"非晶比例: {jd['非晶比例']}")
                if meta: lines.append('  '.join(meta))

                # Build markdown table — only 电工钢带, 1-3级, Dyn11, first 5 + last 3 capacities
                keys = sorted(tbl.keys(), key=lambda x: int(re.findall(r'\d+', x)[0]))
                lines.append('')
                has_yyn0 = any(e.get('有Yyn0', False) for e in tbl.values())
                if has_yyn0:
                    lines.append('| 容量 | 1级空载 | 1级负载(Dyn11/Yyn0) | 2级空载 | 2级负载(Dyn11/Yyn0) | 3级空载 | 3级负载(Dyn11/Yyn0) | Z |')
                    lines.append('|------|---------|---------------------|---------|---------------------|---------|---------------------|----|')
                    for cap in keys:
                        e = tbl[cap]
                        def _ld(entry, mat='电工钢带'):
                            if mat not in entry: return '-'
                            ld = entry[mat].get('负载损耗',{})
                            d = ld.get('Dyn11','-')
                            y = ld.get('Yyn0','')
                            return f'{d}/{y}' if y else str(d)
                        e1 = e['1级']; e2 = e['2级']; e3 = e['3级']
                        lines.append(f'| {cap} | {e1["电工钢带"]["空载损耗"]}W | {_ld(e1)}W | {e2["电工钢带"]["空载损耗"]}W | {_ld(e2)}W | {e3["电工钢带"]["空载损耗"]}W | {_ld(e3)}W | {e.get("短路阻抗","?")} |')
                else:
                    lines.append('| 容量 | 1级空载 | 1级负载 | 2级空载 | 2级负载 | 3级空载 | 3级负载 | Z |')
                    lines.append('|------|---------|---------|---------|---------|---------|---------|-----|')
                    for cap in keys:
                        e = tbl[cap]
                        def _get_lv(entry):
                            if '电工钢带' in entry: return entry['电工钢带']
                            if '非晶合金' in entry: return entry['非晶合金']
                            return entry
                        def _get_ld(entry):
                            ld = entry.get('负载损耗', 0)
                            if isinstance(ld, dict):
                                return list(ld.values())[0] if ld else 0
                            return ld if isinstance(ld, (int,float)) else 0
                        e1 = _get_lv(e['1级']); e2 = _get_lv(e['2级']); e3 = _get_lv(e['3级'])
                        l1 = _get_ld(e1); l2 = _get_ld(e2); l3 = _get_ld(e3)
                        unit = 'kW' if jd.get('voltage_level','') in ('35kV','66kV','110kV') else 'W'
                        lines.append(f'| {cap} | {e1["空载损耗"]}{unit} | {l1}{unit} | {e2["空载损耗"]}{unit} | {l2}{unit} | {e3["空载损耗"]}{unit} | {l3}{unit} | {e.get("短路阻抗","?")} |')
                results.append('\n'.join(lines))

        if results:
            return "## JSON标准数据（GB国标精确值，禁止修改）\n\n" + "\n\n".join(results)
        return ""

    def delete(self):
        self._vectorstore = None
        self._bm25 = None
        self._bm25_loaded = False
        self._json_cache = {}
        if self.persist_dir.exists():
            shutil.rmtree(str(self.persist_dir))
        self.persist_dir.mkdir(parents=True, exist_ok=True)


# ── singleton instances ──

class GeneralKB(KnowledgeBase):
    """通用节能知识库 — 规范、公式、案例"""
    def __init__(self):
        super().__init__(
            persist_dir=BACKEND_DIR / "data" / "general_kb",
            collection_name="general_energy",
        )


class ProjectKB(KnowledgeBase):
    """项目专属素材库 — 按 project_id 隔离"""
    def __init__(self, project_id: int):
        super().__init__(
            persist_dir=BACKEND_DIR / "data" / "projects" / str(project_id) / "chromadb",
            collection_name=f"project_{project_id}",
        )


# 全局单例
general_kb = GeneralKB()

# 增强的 RAG 实例（懒加载，避免在无网络时初始化 embedding 失败）
_enhanced_kb_cache: dict[str, object] = {}


def get_enhanced_kb(source: str = "general") -> object:
    """获取增强版 KB（含 CRAG），延迟加载"""
    from .rag_enhanced import CRAGEnhancedKB

    if source not in _enhanced_kb_cache:
        if source == "general":
            kb = general_kb
        else:
            kb = get_project_kb(int(source.split("_")[1]) if "_" in source else 0)

        try:
            _enhanced_kb_cache[source] = CRAGEnhancedKB(kb, embeddings=kb.embeddings)
        except Exception:
            _enhanced_kb_cache[source] = kb

    return _enhanced_kb_cache[source]


# 项目 KB 实例缓存
_project_kb_cache: dict[int, ProjectKB] = {}


def get_project_kb(project_id: int) -> ProjectKB:
    if project_id not in _project_kb_cache:
        _project_kb_cache[project_id] = ProjectKB(project_id)
    return _project_kb_cache[project_id]
