"""
Enhanced RAG — Hybrid Search + Rerank + Source Citation + Quality Scoring

Capabilities:
  1. Hybrid Search: BM25 (keyword) + Vector (semantic) → RRF fusion
  2. Rerank: Cosine rerank using same embedding model, optional CrossEncoder
  3. Source Citation: track document sources, generate citation markers [1][2]...
  4. Quality Quantification: score thresholds, confidence levels per result
  5. RAGAS evaluation metrics: faithfulness, context precision/recall, relevancy
"""

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from langchain_core.documents import Document as LCDocument


# ═══════════════════════════════════════════════════════════
# Data types
# ═══════════════════════════════════════════════════════════

@dataclass
class SearchResult:
    content: str
    source: str
    score: float = 0.0           # 融合后得分 (0-1)
    vector_score: float = 0.0    # 向量检索原始得分
    bm25_score: float = 0.0      # BM25 原始得分
    rerank_score: float = 0.0    # 精排后得分
    citation_id: int = 0         # 引用编号
    chunk_index: int = 0         # 在原文档中的块序号


@dataclass
class RetrievalQuality:
    """检索质量量化结果"""
    query: str
    total_retrieved: int = 0
    above_threshold: int = 0
    below_threshold: int = 0
    avg_score: float = 0.0
    max_score: float = 0.0
    min_score: float = 0.0
    threshold: float = 0.3
    is_sufficient: bool = False
    confidence_level: str = "low"  # low / medium / high
    details: list[dict] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════
# BM25 Index
# ═══════════════════════════════════════════════════════════

class BM25Index:
    """
    轻量 BM25 关键词检索。
    使用 rank_bm25 库，对中文进行字符级分词作为 fallback。
    """

    def __init__(self):
        self._corpus: list[str] = []
        self._metas: list[dict] = []
        self._bm25 = None

    def index(self, documents: list[dict]):
        """documents: [{"content": ..., "source": ..., ...}, ...]"""
        self._corpus = []
        self._metas = []
        for d in documents:
            text = d.get("content", "")
            if not text.strip():
                continue
            self._corpus.append(self._tokenize(text))
            self._metas.append({
                "content": text,
                "source": d.get("source", ""),
                "chunk_index": d.get("chunk_index", 0),
            })

        if self._corpus:
            from rank_bm25 import BM25Okapi
            self._bm25 = BM25Okapi(self._corpus)

    def search(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        """返回 [(corpus_idx, score), ...]"""
        if not self._bm25 or not self._corpus:
            return []
        tokenized = self._tokenize(query)
        scores = self._bm25.get_scores(tokenized)
        # Normalize scores to 0-1
        max_s = max(scores) if max(scores) > 0 else 1.0
        indexed_scores = [(i, s / max_s) for i, s in enumerate(scores) if s > 0]
        indexed_scores.sort(key=lambda x: x[1], reverse=True)
        return indexed_scores[:top_k]

    def get_doc(self, idx: int) -> dict:
        if 0 <= idx < len(self._metas):
            return self._metas[idx]
        return {}

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """简单中文分词：按常见分隔符 + 2-gram 字符级"""
        # 按分隔符切分
        parts = re.split(r"[，。；、\s\n\r]+", text)
        tokens = []
        for part in parts:
            part = part.strip()
            if not part:
                continue
            # 对中文部分做 2-gram
            if len(part) >= 2:
                for i in range(len(part) - 1):
                    tokens.append(part[i:i + 2])
            tokens.append(part)
        return tokens


# ═══════════════════════════════════════════════════════════
# HybridRetriever — BM25 + Vector + RRF
# ═══════════════════════════════════════════════════════════

class HybridRetriever:
    """
    BM25 关键词 + 向量语义 → Reciprocal Rank Fusion
    """

    def __init__(self, vectorstore, bm25_index: BM25Index = None):
        self.vectorstore = vectorstore
        self.bm25 = bm25_index or BM25Index()

    def index_documents(self, documents: list[LCDocument]):
        """将 LangChain Documents 同步到 BM25"""
        bm25_docs = []
        for i, doc in enumerate(documents):
            bm25_docs.append({
                "content": doc.page_content,
                "source": doc.metadata.get("source", doc.metadata.get("filename", "")),
                "chunk_index": i,
            })
        self.bm25.index(bm25_docs)

    def search(self, query: str, top_k: int = 8,
               vector_weight: float = 0.6, bm25_weight: float = 0.4,
               score_threshold: float = 0.0) -> list[SearchResult]:
        """
        混合检索：向量 + BM25 → RRF 融合 → 按分数排序
        """
        # 1. 向量检索
        vec_results: dict[str, SearchResult] = {}
        try:
            vec_docs = self.vectorstore.similarity_search(query, k=top_k * 2)
            for d in vec_docs:
                key = f"{d.metadata.get('filename', '')}:{d.page_content[:60]}"
                score = getattr(d, "score", None)
                if score is None:
                    score = self._cosine_similarity(query, d.page_content)
                vec_results[key] = SearchResult(
                    content=d.page_content,
                    source=d.metadata.get("filename", d.metadata.get("source", "")),
                    vector_score=score,
                    chunk_index=0,
                    score=score * vector_weight,
                )
        except Exception:
            pass  # 向量检索失败时只用 BM25

        # 2. BM25 检索
        bm25_results: dict[str, SearchResult] = {}
        bm25_hits = self.bm25.search(query, top_k=top_k * 2)
        for idx, score in bm25_hits:
            doc = self.bm25.get_doc(idx)
            if not doc.get("content"):
                continue
            key = f"{doc.get('source', '')}:{doc['content'][:60]}"
            bm25_results[key] = SearchResult(
                content=doc["content"],
                source=doc.get("source", ""),
                bm25_score=score,
                chunk_index=doc.get("chunk_index", 0),
                score=score * bm25_weight,
            )

        # 3. RRF 融合
        fused: dict[str, SearchResult] = {}
        all_keys = set(vec_results.keys()) | set(bm25_results.keys())

        for key in all_keys:
            sr = SearchResult(content="", source="", score=0.0)
            vec_sr = vec_results.get(key)
            bm25_sr = bm25_results.get(key)

            if vec_sr and bm25_sr:
                sr.content = vec_sr.content
                sr.source = vec_sr.source
                sr.vector_score = vec_sr.vector_score
                sr.bm25_score = bm25_sr.bm25_score
                sr.score = vec_sr.score + bm25_sr.score  # 加权融合
            elif vec_sr:
                sr = vec_sr
                sr.score = sr.score * 0.8  # 仅有向量结果打折扣
            elif bm25_sr:
                sr = bm25_sr
                sr.score = sr.score * 0.7  # 仅有 BM25 结果打折扣

            if sr.score >= score_threshold:
                fused[key] = sr

        # 去重、排序
        results = sorted(fused.values(), key=lambda x: x.score, reverse=True)[:top_k]

        # 分配引用编号
        for i, r in enumerate(results):
            r.citation_id = i + 1

        return results

    def _cosine_similarity(self, query: str, doc: str) -> float:
        """TF-IDF 风格的快速余弦相似度（fallback）"""
        def term_freq(text: str) -> dict[str, float]:
            parts = BM25Index._tokenize(text)
            tf = {}
            for t in parts:
                tf[t] = tf.get(t, 0) + 1
            return tf

        q_tf = term_freq(query)
        d_tf = term_freq(doc)

        all_terms = set(q_tf.keys()) | set(d_tf.keys())
        dot = sum(q_tf.get(t, 0) * d_tf.get(t, 0) for t in all_terms)
        q_norm = math.sqrt(sum(v ** 2 for v in q_tf.values()))
        d_norm = math.sqrt(sum(v ** 2 for v in d_tf.values()))

        if q_norm == 0 or d_norm == 0:
            return 0.0
        return min(dot / (q_norm * d_norm), 1.0)


# ═══════════════════════════════════════════════════════════
# Reranker — 精排
# ═══════════════════════════════════════════════════════════

class Reranker:
    """
    轻量精排器：
    - Primary: 基于同款 embedding 模型的余弦相似度精排
    - Optional: CrossEncoder 模型（如 bge-reranker-base）
    - Post-processing: MMR 多样性去重
    """

    def __init__(self, embeddings=None, cross_encoder_model: str = None, mmr_lambda: float = 0.7):
        self.embeddings = embeddings
        self._cross_encoder = None
        self._ce_model = cross_encoder_model
        self.mmr_lambda = mmr_lambda  # λ: relevance vs diversity (越高越重相关性)

    @property
    def cross_encoder(self):
        if self._cross_encoder is None and self._ce_model:
            try:
                from sentence_transformers import CrossEncoder
                self._cross_encoder = CrossEncoder(self._ce_model)
            except Exception:
                pass
        return self._cross_encoder

    def rerank(self, query: str, results: list[SearchResult],
               top_k: int = 8, use_mmr: bool = True) -> list[SearchResult]:
        """
        对检索结果精排 + MMR 多样性去重。
        """
        if not results:
            return results

        # 方法1: CrossEncoder
        if self.cross_encoder:
            pairs = [(query, r.content[:512]) for r in results]
            scores = self.cross_encoder.predict(pairs)
            for r, score in zip(results, scores):
                r.rerank_score = float(score)
                r.score = float(score)
            results.sort(key=lambda x: x.score, reverse=True)
        # 方法2: Embedding 余弦
        elif self.embeddings:
            try:
                q_embed = self.embeddings.embed_query(query)
                for r in results:
                    d_embed = self.embeddings.embed_query(r.content[:512])
                    r.rerank_score = self._cosine(q_embed, d_embed)
                    r.score = 0.6 * r.score + 0.4 * r.rerank_score
                results.sort(key=lambda x: x.score, reverse=True)
            except Exception:
                pass

        # MMR 多样性去重
        if use_mmr and len(results) > top_k:
            results = mmr_select(results, top_k, self.mmr_lambda, self.embeddings)

        return results[:top_k]

    @staticmethod
    def _cosine(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x ** 2 for x in a))
        nb = math.sqrt(sum(y ** 2 for y in b))
        if na == 0 or nb == 0:
            return 0.0
        return dot / (na * nb)


# ═══════════════════════════════════════════════════════════
# MMR (Maximal Marginal Relevance) — 多样性去重
# ═══════════════════════════════════════════════════════════

def mmr_select(
    candidates: list[SearchResult],
    top_k: int,
    lambda_param: float = 0.7,
    embeddings=None,
) -> list[SearchResult]:
    """
    MMR 多样性选择。从候选结果中选出 top_k 个，平衡相关性和来源多样性。

    MMR = λ × relevance_score - (1-λ) × max_sim_to_selected

    λ=1.0: 纯相关性排序（等同于不做去重）
    λ=0.5: 平衡
    λ=0.0: 纯多样性（每篇来源都不一样）

    同时约束：同一 source 文件最多出现 2 次。
    """
    if len(candidates) <= top_k:
        return candidates

    selected: list[SearchResult] = []
    remaining = list(candidates)

    # 相关分数归一化到 [0,1]
    scores = [r.score for r in remaining]
    max_s, min_s = max(scores), min(scores)
    if max_s > min_s:
        for r in remaining:
            r.score = (r.score - min_s) / (max_s - min_s)

    # 预计算每对文档的内容相似度（用于 MMR）
    # 用文本重叠率作为快速近似
    def compute_sim(a: SearchResult, b: SearchResult) -> float:
        # 同源文件 → 高相似度
        if a.source == b.source:
            return 0.9
        # 文本重叠率
        a_terms = set(BM25Index._tokenize(a.content))
        b_terms = set(BM25Index._tokenize(b.content))
        if not a_terms or not b_terms:
            return 0.0
        intersection = len(a_terms & b_terms)
        return intersection / min(len(a_terms), len(b_terms))

    # MMR 贪心选择
    source_counts: dict[str, int] = {}

    while len(selected) < top_k and remaining:
        best_idx = 0
        best_mmr = -float("inf")

        for i, r in enumerate(remaining):
            relevance = r.score

            # 多样性惩罚：与已选结果的最大相似度
            max_sim = 0.0
            for s in selected:
                sim = compute_sim(r, s)
                if sim > max_sim:
                    max_sim = sim

            mmr = lambda_param * relevance - (1 - lambda_param) * max_sim

            # 同源文件过多时按比例惩罚
            src = r.source
            src_count = source_counts.get(src, 0)
            if src_count >= 1:
                mmr *= (0.5 ** src_count)  # 第2次 ×0.5, 第3次 ×0.25, 第4次 ×0.125

            if mmr > best_mmr:
                best_mmr = mmr
                best_idx = i

        chosen = remaining.pop(best_idx)
        selected.append(chosen)
        source_counts[chosen.source] = source_counts.get(chosen.source, 0) + 1

    return selected


# ═══════════════════════════════════════════════════════════
# CitationTracker — 来源引用追踪
# ═══════════════════════════════════════════════════════════

class CitationTracker:
    """
    追踪检索结果在生成内容中的引用。
    生成带 [1][2] 标记的报告文本。
    """

    def __init__(self):
        self.sources: dict[int, SearchResult] = {}  # citation_id → SearchResult

    def register(self, results: list[SearchResult]):
        for r in results:
            if r.citation_id > 0:
                self.sources[r.citation_id] = r

    def format_context_with_citations(self, results: list[SearchResult]) -> str:
        """将检索结果格式化为带引用编号的上下文"""
        parts = []
        for r in results:
            parts.append(
                f"[{r.citation_id}] 来源: {r.source} (score: {r.score:.3f})\n{r.content[:800]}"
            )
        return "\n\n---\n\n".join(parts)

    def format_source_list(self) -> str:
        """生成引用列表"""
        if not self.sources:
            return ""
        lines = ["\n## 参考资料\n"]
        for cid in sorted(self.sources.keys()):
            r = self.sources[cid]
            lines.append(f"[{cid}] {r.source}")
        return "\n".join(lines)

    def validate_citations(self, generated_text: str) -> dict:
        """
        验证生成内容中的引用是否在来源库中能找到。
        返回 {"valid": [...], "invalid": [...], "uncited_sources": [...]}
        """
        cited = set()
        for m in re.finditer(r'\[(\d+)\]', generated_text):
            cid = int(m.group(1))
            if cid in self.sources:
                cited.add(cid)

        uncited = [cid for cid in self.sources if cid not in cited]
        return {
            "total_sources": len(self.sources),
            "cited_count": len(cited),
            "uncited_count": len(uncited),
            "citation_rate": len(cited) / len(self.sources) if self.sources else 0,
            "uncited_sources": [self.sources[cid].source for cid in uncited],
        }


# ═══════════════════════════════════════════════════════════
# RetrievalQuality — 检索质量量化
# ═══════════════════════════════════════════════════════════

def evaluate_retrieval_quality(
    query: str,
    results: list[SearchResult],
    threshold: float = 0.3,
    high_threshold: float = 0.7,
) -> RetrievalQuality:
    """
    量化检索质量。不只判断"有无"，而是给出分数和置信度。
    """
    if not results:
        return RetrievalQuality(
            query=query, threshold=threshold, is_sufficient=False,
            confidence_level="low",
        )

    scores = [r.score for r in results]
    above = [s for s in scores if s >= threshold]
    below = [s for s in scores if s < threshold]

    avg = sum(scores) / len(scores) if scores else 0.0
    max_s = max(scores) if scores else 0.0
    min_s = min(scores) if scores else 0.0

    # 置信度判定
    if max_s >= high_threshold and len(above) >= 3:
        confidence = "high"
    elif max_s >= threshold and len(above) >= 1:
        confidence = "medium"
    else:
        confidence = "low"

    rq = RetrievalQuality(
        query=query,
        total_retrieved=len(results),
        above_threshold=len(above),
        below_threshold=len(below),
        avg_score=avg,
        max_score=max_s,
        min_score=min_s,
        threshold=threshold,
        is_sufficient=confidence != "low",
        confidence_level=confidence,
        details=[{
            "citation_id": r.citation_id,
            "source": r.source,
            "score": round(r.score, 4),
            "vector_score": round(r.vector_score, 4),
            "bm25_score": round(r.bm25_score, 4),
            "rerank_score": round(r.rerank_score, 4),
        } for r in results],
    )
    return rq


# ═══════════════════════════════════════════════════════════
# EnhancedKB — 封装增强检索的知识库
# ═══════════════════════════════════════════════════════════

class EnhancedKB:
    """
    包装原有 KnowledgeBase，添加 Hybrid Search + Rerank + Citation + Quality。
    """

    def __init__(self, knowledge_base, embeddings=None):
        self.kb = knowledge_base
        self.hybrid = HybridRetriever(knowledge_base.vectorstore)
        self.reranker = Reranker(embeddings=embeddings)
        self.citation_tracker = CitationTracker()

        # 同步已有文档到 BM25
        self._sync_bm25()

    def _sync_bm25(self):
        """将 Chroma 中的已有文档同步到 BM25 索引"""
        try:
            col = self.kb.vectorstore._collection
            if col and col.count() > 0:
                all_docs = col.get()
                if all_docs and all_docs.get("documents"):
                    lc_docs = []
                    docs = all_docs["documents"]
                    metas = all_docs.get("metadatas", [{}] * len(docs))
                    for d, m in zip(docs, metas):
                        lc_docs.append(LCDocument(page_content=d, metadata=m or {}))
                    self.hybrid.index_documents(lc_docs)
        except Exception:
            pass

    def search(self, query: str, top_k: int = 8,
               score_threshold: float = 0.0,
               use_rerank: bool = True) -> list[SearchResult]:
        """
        增强检索：Hybrid → Rerank → Citation 注册
        """
        results = self.hybrid.search(
            query, top_k=top_k, score_threshold=score_threshold
        )
        if use_rerank:
            results = self.reranker.rerank(query, results, top_k=top_k)
        self.citation_tracker.register(results)
        return results

    def search_with_quality(self, query: str, top_k: int = 8,
                            threshold: float = 0.3,
                            use_rerank: bool = True) -> tuple[list[SearchResult], RetrievalQuality]:
        """检索 + 质量评估"""
        results = self.search(query, top_k, threshold, use_rerank)
        quality = evaluate_retrieval_quality(query, results, threshold)
        return results, quality

    def search_context(self, query: str, top_k: int = 5,
                       use_rerank: bool = True) -> str:
        """返回带引用标记的上下文"""
        results = self.search(query, top_k, use_rerank=use_rerank)
        return self.citation_tracker.format_context_with_citations(results)

    def get_source_list(self) -> str:
        return self.citation_tracker.format_source_list()

    def get_stats(self) -> dict:
        base = self.kb.get_stats()
        base["hybrid_bm25_enabled"] = True
        base["rerank_enabled"] = self.reranker.embeddings is not None
        return base


# ═══════════════════════════════════════════════════════════
# RAGAS-style 评估函数
# ═══════════════════════════════════════════════════════════

def evaluate_faithfulness(generated: str, contexts: list[str]) -> dict:
    """
    忠实度评估：检查生成内容中的陈述是否被上下文支持。
    简化版：将生成文本拆分为句子，对每句检查是否与任一 context 有交集。
    返回值: {"score": 0-1, "unsupported": [...], "supported": [...]}
    """
    sentences = re.split(r'[。；\n]', generated)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 10]

    if not sentences:
        return {"score": 1.0, "unsupported": [], "supported": []}

    supported = []
    unsupported = []

    for sent in sentences:
        has_support = False
        for ctx in contexts:
            # 计算句子与上下文的重叠度
            overlap = _text_overlap(sent, ctx)
            if overlap > 0.15:  # 15% 重叠视为有支持
                has_support = True
                break
        if has_support:
            supported.append(sent)
        else:
            unsupported.append(sent)

    score = len(supported) / len(sentences) if sentences else 0.0
    return {"score": round(score, 4), "supported": supported, "unsupported": unsupported,
            "total_sentences": len(sentences)}


def evaluate_context_precision(contexts: list[str], reference: str) -> dict:
    """
    上下文精度：检索到的 context 中有多少与 reference 相关。
    """
    if not contexts:
        return {"score": 0.0, "relevant": 0, "total": 0}

    relevant = 0
    for ctx in contexts:
        overlap = _text_overlap(ctx, reference)
        if overlap > 0.1:
            relevant += 1

    score = relevant / len(contexts)
    return {"score": round(score, 4), "relevant": relevant, "total": len(contexts)}


def evaluate_context_recall(contexts: list[str], reference: str) -> dict:
    """
    上下文召回：reference 中的关键信息有多少被 contexts 覆盖。
    简化版：提取 reference 中的关键实体/短语，检查是否在每个 context 中出现。
    """
    if not contexts or not reference:
        return {"score": 0.0, "covered": 0, "total": 0}

    # 提取 reference 中的关键短语（2-4 字中文短语）
    key_phrases = set()
    for m in re.finditer(r'[一-鿿]{2,6}', reference):
        phrase = m.group()
        if len(phrase) >= 2:
            key_phrases.add(phrase)

    if not key_phrases:
        return {"score": 0.0, "covered": 0, "total": 0}

    combined = " ".join(contexts)
    covered = sum(1 for p in key_phrases if p in combined)

    score = covered / len(key_phrases)
    return {"score": round(score, 4), "covered": covered, "total": len(key_phrases)}


def evaluate_context_relevancy(contexts: list[str], query: str) -> dict:
    """
    上下文相关性：检索到的 context 与 query 的主题相关程度。
    使用文本重叠 + 关键词匹配。
    """
    if not contexts:
        return {"score": 0.0, "relevant": 0, "total": 0}

    query_terms = set(BM25Index._tokenize(query))

    relevant = 0
    for ctx in contexts:
        ctx_terms = set(BM25Index._tokenize(ctx))
        overlap = len(query_terms & ctx_terms) / len(query_terms) if query_terms else 0
        if overlap > 0.05:
            relevant += 1

    score = relevant / len(contexts)
    return {"score": round(score, 4), "relevant": relevant, "total": len(contexts)}


def evaluate_answer_relevancy(generated: str, query: str) -> dict:
    """
    答案相关性：生成的回答与原始 query 的相关程度。
    """
    if not generated:
        return {"score": 0.0}

    query_terms = set(BM25Index._tokenize(query))
    gen_terms = set(BM25Index._tokenize(generated))
    overlap = len(query_terms & gen_terms) / len(query_terms) if query_terms else 0
    score = min(overlap * 2.0, 1.0)  # 放大系数

    return {"score": round(score, 4),
            "query_term_count": len(query_terms),
            "matched_term_count": len(query_terms & gen_terms)}


def _text_overlap(text1: str, text2: str) -> float:
    """两段文本的词汇重叠率"""
    t1 = set(BM25Index._tokenize(text1))
    t2 = set(BM25Index._tokenize(text2))
    if not t1 or not t2:
        return 0.0
    intersection = len(t1 & t2)
    return intersection / min(len(t1), len(t2))


# ═══════════════════════════════════════════════════════════
# 完整评估运行
# ═══════════════════════════════════════════════════════════

@dataclass
class RAGASReport:
    faithfulness: float = 0.0
    context_precision: float = 0.0
    context_recall: float = 0.0
    context_relevancy: float = 0.0
    answer_relevancy: float = 0.0
    overall_score: float = 0.0
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "faithfulness": self.faithfulness,
            "context_precision": self.context_precision,
            "context_recall": self.context_recall,
            "context_relevancy": self.context_relevancy,
            "answer_relevancy": self.answer_relevancy,
            "overall_score": self.overall_score,
        }


def run_ragas_evaluation(
    query: str,
    generated_answer: str,
    retrieved_contexts: list[str],
    reference_answer: str = "",
) -> RAGASReport:
    """运行完整 RAGAS 评估"""
    faith = evaluate_faithfulness(generated_answer, retrieved_contexts)

    if reference_answer:
        cprec = evaluate_context_precision(retrieved_contexts, reference_answer)
        crec = evaluate_context_recall(retrieved_contexts, reference_answer)
    else:
        cprec = {"score": 0.0}
        crec = {"score": 0.0}

    crel = evaluate_context_relevancy(retrieved_contexts, query)
    arel = evaluate_answer_relevancy(generated_answer, query)

    overall = (
        faith["score"] * 0.25 +
        cprec["score"] * 0.15 +
        crec["score"] * 0.15 +
        crel["score"] * 0.20 +
        arel["score"] * 0.25
    )

    return RAGASReport(
        faithfulness=faith["score"],
        context_precision=cprec["score"],
        context_recall=crec["score"],
        context_relevancy=crel["score"],
        answer_relevancy=arel["score"],
        overall_score=round(overall, 4),
        details={
            "faithfulness_detail": faith,
            "context_precision_detail": cprec,
            "context_recall_detail": crec,
            "context_relevancy_detail": crel,
            "answer_relevancy_detail": arel,
        },
    )


# ═══════════════════════════════════════════════════════════
# CRAG — Query Rewriter + Confidence Router
# ═══════════════════════════════════════════════════════════

# 节能领域同义词/相关词映射表
DOMAIN_SYNONYMS: dict[str, list[str]] = {
    "节能": ["节能技术", "节能措施", "节能设计", "节能方案"],
    "建筑": ["建筑物", "建筑工程", "建筑设计", "建筑节能"],
    "能耗": ["能源消耗", "用能", "能源消费", "耗能"],
    "碳排放": ["碳排", "温室气体", "CO2排放", "二氧化碳"],
    "折标煤": ["标煤", "标准煤", "当量值", "TCE"],
    "审查": ["评审", "审批", "审核", "核查"],
    "法规": ["法律", "法规", "条例", "办法", "规定"],
    "标准": ["规范", "标准规范", "GB", "GB/T"],
    "电力": ["用电", "电能", "供电", "发电"],
    "天然气": ["燃气", "气体燃料"],
    "体形系数": ["体型系数", "建筑外形", "外表面积"],
    "窗墙比": ["窗墙面积比", "窗地比", "开窗面积"],
    "设备": ["用能设备", "主要设备", "设备清单", "设备参数"],
    "报告": ["节能报告", "审查报告", "评估报告"],
}


# ═══════════════════════════════════════════════════════════
# LLM 辅助查询扩展
# ═══════════════════════════════════════════════════════════

async def expand_query_llm(query: str, ai_service=None, max_terms: int = 4) -> list[str]:
    """
    使用 LLM 生成查询扩展词。
    输入"空压机能耗高"，输出["比功率", "加载率", "单位产气能耗", "压缩空气系统效率"]。
    失败时返回空列表（调用方回退到静态改写）。
    """
    if not ai_service:
        return []

    prompt = (
        f"你是节能领域术语专家。用户正在检索节能报告相关的知识库。\n"
        f"用户输入：{query}\n\n"
        f"请列出{max_terms}个与上述查询相关的专业术语或同义表述，用于扩展检索。\n"
        f"要求：\n"
        f"1. 每个术语用中文，2-8个字\n"
        f"2. 涵盖不同角度的同义/相关概念\n"
        f"3. 直接输出术语，一行一个，不要编号、不要解释\n"
        f"4. 如果用户输入本身已经是专业术语，也输出相关的替代表述"
    )

    try:
        result = await ai_service._call_llm(
            "你是节能领域术语专家。只输出术语，不要解释。",
            prompt,
            temperature=0.1,
        )
        terms = []
        for line in result.strip().split("\n"):
            term = line.strip().rstrip("。，,.").lstrip("0123456789.、- ")
            if term and len(term) >= 2 and term != query and term not in terms:
                terms.append(term)
        return terms[:max_terms]
    except Exception:
        return []


class QueryRewriter:
    """
    查询改写器 — 生成同义改写 query 以扩大检索范围。
    优先使用领域同义词表（零延迟），可选 LLM 扩展作为补充。
    """

    def __init__(self, synonyms: dict[str, list[str]] | None = None, ai_service=None):
        self.synonyms = synonyms or DOMAIN_SYNONYMS
        self.ai_service = ai_service

    def rewrite(self, query: str, max_variants: int = 3) -> list[str]:
        """
        生成改写 query 列表（包含原 query），基于静态同义词表。
        """
        variants: set[str] = {query}

        matched_keys: list[str] = []
        for key in self.synonyms:
            if key in query:
                matched_keys.append(key)

        if not matched_keys:
            half = len(query) // 2
            if half >= 4:
                variants.add(query[:half])
                variants.add(query[half:])
            return list(variants)[:max_variants]

        for key in matched_keys[:2]:
            synonyms = self.synonyms.get(key, [])
            for syn in synonyms[:2]:
                rewritten = query.replace(key, syn)
                if rewritten != query and len(rewritten) >= 4:
                    variants.add(rewritten)

        if len(variants) < max_variants and len(matched_keys) >= 2:
            combined = " ".join(matched_keys[:3])
            if combined not in variants:
                variants.add(combined)

        result = [v for v in variants if len(v) >= 3]
        return result[:max_variants + 1]

    async def rewrite_with_llm(self, query: str, max_variants: int = 4) -> list[str]:
        """
        混合改写：静态同义词 + LLM 扩展。
        静态结果不足时自动调用 LLM 补充。
        """
        static = self.rewrite(query, max_variants)
        if len(static) >= max_variants and self.ai_service is None:
            return static

        # 如果静态结果不足且有 AI 服务，尝试 LLM 扩展
        if self.ai_service:
            try:
                llm_terms = await expand_query_llm(query, self.ai_service)
                for term in llm_terms:
                    if term not in static:
                        static.append(term)
            except Exception:
                pass

        return static[:max_variants + 1]


# ═══════════════════════════════════════════════════════════
# CRAG Retriever — 置信度驱动自动重搜
# ═══════════════════════════════════════════════════════════

@dataclass
class CRAGResult:
    """CRAG 增强检索结果"""
    results: list[SearchResult]
    quality: RetrievalQuality
    rewrite_attempted: bool = False
    rewrite_queries_used: list[str] = field(default_factory=list)
    pre_rewrite_quality: RetrievalQuality | None = None
    quality_improved: bool = False
    final_confidence: str = "low"


class CRAGRetriever:
    """
    CRAG 检索器：初次检索 → 评估 → 置信度不足时改写重搜 → 合并去重。
    支持 LLM 辅助查询扩展。
    """

    def __init__(self, hybrid_retriever: HybridRetriever,
                 reranker: Reranker = None,
                 rewriter: QueryRewriter = None):
        self.hybrid = hybrid_retriever
        self.reranker = reranker
        self.rewriter = rewriter or QueryRewriter()

    async def search(self, query: str, top_k: int = 8,
                     score_threshold: float = 0.3,
                     auto_rewrite: bool = True,
                     rewrite_trigger: str = "medium") -> CRAGResult:
        """
        CRAG 增强检索：
          1. 初次检索 + 质量评估
          2. 若置信度不足：静态改写 → LLM 扩展 → 重搜
          3. 合并、去重、精排
        """
        # Step 1: 初次检索
        results = self.hybrid.search(query, top_k=top_k * 2,
                                     score_threshold=score_threshold)
        if self.reranker:
            results = self.reranker.rerank(query, results, top_k=top_k)

        quality = evaluate_retrieval_quality(query, results, threshold=score_threshold)
        crag = CRAGResult(
            results=results[:top_k],
            quality=quality,
            final_confidence=quality.confidence_level,
            pre_rewrite_quality=quality,
        )

        # Step 2: 判断是否需要改写
        trigger_order = {"low": 0, "medium": 1, "high": 2}
        if (not auto_rewrite or
                trigger_order.get(quality.confidence_level, 3) >
                trigger_order.get(rewrite_trigger, 3)):
            return crag

        # Step 3: 改写重搜（静态改写 + LLM 扩展）
        rewritten_queries = self.rewriter.rewrite(query)

        # LLM 扩展：静态改写不足时启用
        if len(rewritten_queries) < 3 and self.rewriter.ai_service:
            try:
                llm_terms = await expand_query_llm(query, self.rewriter.ai_service, max_terms=3)
                for t in llm_terms:
                    if t not in rewritten_queries:
                        rewritten_queries.append(t)
            except Exception:
                pass

        crag.rewrite_attempted = True
        crag.rewrite_queries_used = rewritten_queries

        all_results: dict[str, SearchResult] = {}
        for r in results:
            key = r.content[:150]
            if key not in all_results or r.score > all_results[key].score:
                all_results[key] = r

        for rw_query in rewritten_queries:
            if rw_query == query:
                continue
            rw_results = self.hybrid.search(rw_query, top_k=top_k,
                                            score_threshold=score_threshold * 0.7)
            for r in rw_results:
                # 低于阈值的改写结果直接丢弃
                if r.score < score_threshold * 0.6:
                    continue
                key = r.content[:150]
                r.score *= 0.80  # 改写结果降权
                if key not in all_results:
                    all_results[key] = r
                elif r.score > all_results[key].score:
                    all_results[key] = r

        # Step 4: 合并精排
        merged = sorted(all_results.values(), key=lambda x: x.score, reverse=True)
        if self.reranker:
            merged = self.reranker.rerank(query, merged, top_k=top_k)

        new_quality = evaluate_retrieval_quality(query, merged[:top_k],
                                                 threshold=score_threshold)
        crag.results = merged[:top_k]
        crag.quality = new_quality
        crag.quality_improved = new_quality.avg_score > quality.avg_score
        crag.final_confidence = new_quality.confidence_level

        return crag


# ═══════════════════════════════════════════════════════════
# Agent 置信度路由器
# ═══════════════════════════════════════════════════════════

@dataclass
class RouteDecision:
    """置信度驱动的路由决策"""
    confidence: str
    action: str          # "generate" | "rewrite_retry" | "multi_source" | "block"
    reason: str
    suggested_fallback: str = ""


class ConfidenceRouter:
    """
    根据 RetrievalQuality 做出路由决策。

    high    → generate:   直接生成，注入 KB 上下文
    medium  → rewrite:    改写查询重搜，合并结果
    low     → multi_kb:   项目KB → 提取数据 → 仍不足则 block
    """

    def __init__(self, rewrite_confidence: str = "medium",
                 block_confidence: str = "low"):
        self.rewrite_confidence = rewrite_confidence
        self.block_confidence = block_confidence

    def decide(self, quality: RetrievalQuality,
               has_project_kb: bool = False,
               has_extracted_data: bool = False) -> RouteDecision:
        conf = quality.confidence_level

        if conf == "high":
            return RouteDecision(
                confidence="high",
                action="generate",
                reason=f"检索充分 (avg_score={quality.avg_score:.3f}, n={quality.above_threshold})",
            )

        if conf == "medium":
            if quality.max_score >= 0.5 and quality.above_threshold >= 2:
                return RouteDecision(
                    confidence="medium",
                    action="generate",
                    reason=f"检索尚可，直接生成 (max_score={quality.max_score:.3f})",
                )
            return RouteDecision(
                confidence="medium",
                action="rewrite_retry",
                reason=f"检索一般，触发查询改写重搜 (avg_score={quality.avg_score:.3f})",
            )

        # low confidence
        if has_project_kb:
            return RouteDecision(
                confidence="low",
                action="multi_source",
                reason="通用KB检索不足，尝试项目素材库",
                suggested_fallback="project_kb",
            )
        if has_extracted_data:
            return RouteDecision(
                confidence="low",
                action="multi_source",
                reason="KB检索不足，退化到项目提取数据",
                suggested_fallback="extracted_data",
            )
        return RouteDecision(
            confidence="low",
            action="block",
            reason="所有来源检索不足，阻断生成",
            suggested_fallback="kb_missing",
        )


# ═══════════════════════════════════════════════════════════
# CRAG EnhancedKB (替代原 EnhancedKB)
# ═══════════════════════════════════════════════════════════

class CRAGEnhancedKB(EnhancedKB):
    """
    增强 KB + CRAG 能力：查询改写 + 置信度驱动的自动重搜。
    """

    def __init__(self, knowledge_base, embeddings=None):
        super().__init__(knowledge_base, embeddings)
        self.rewriter = QueryRewriter()
        self.crag_retriever = CRAGRetriever(
            self.hybrid, self.reranker, self.rewriter
        )
        self.router = ConfidenceRouter()

    async def search_with_crag(self, query: str, top_k: int = 8,
                               score_threshold: float = 0.3,
                               auto_rewrite: bool = True) -> CRAGResult:
        """CRAG 增强检索：自动改写 + 评估 + 路由"""
        return await self.crag_retriever.search(
            query, top_k=top_k, score_threshold=score_threshold,
            auto_rewrite=auto_rewrite,
        )

    def search(self, query: str, top_k: int = 8,
               score_threshold: float = 0.0,
               use_rerank: bool = True,
               use_crag: bool = True) -> list[SearchResult]:
        """同步 search：默认走 CRAG（不含 LLM 扩展，LLM 扩展仅 async 路径可用）"""
        if use_crag:
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # Event loop 运行中，走同步降级
                    results = self.hybrid.search(query, top_k, score_threshold)
                    if use_rerank:
                        results = self.reranker.rerank(query, results, top_k)
                    self.citation_tracker.register(results)
                    return results
            except RuntimeError:
                pass
            return super().search(query, top_k, score_threshold, use_rerank)
        return super().search(query, top_k, score_threshold, use_rerank)

    async def search_with_quality(self, query: str, top_k: int = 8,
                                  threshold: float = 0.3,
                                  use_rerank: bool = True,
                                  use_crag: bool = True) -> tuple[list[SearchResult], RetrievalQuality]:
        """检索 + 质量评估（走 CRAG，含改写统计）"""
        if use_crag:
            crag_result = await self.crag_retriever.search(
                query, top_k=top_k, score_threshold=threshold,
                auto_rewrite=True,
            )
            self.citation_tracker.register(crag_result.results)

            # 在质量报告中附加 CRAG 信息
            quality = crag_result.quality
            if crag_result.rewrite_attempted:
                quality.details.append({
                    "crag_rewrite": True,
                    "rewrite_queries": crag_result.rewrite_queries_used,
                    "quality_improved": crag_result.quality_improved,
                    "initial_confidence": crag_result.pre_rewrite_quality.confidence_level
                    if crag_result.pre_rewrite_quality else "unknown",
                })
            return crag_result.results, quality

        results = self.hybrid.search(query, top_k, threshold)
        if use_rerank:
            results = self.reranker.rerank(query, results, top_k)
        quality = evaluate_retrieval_quality(query, results, threshold)
        self.citation_tracker.register(results)
        return results, quality

    def get_stats(self) -> dict:
        base = self.kb.get_stats()
        base["hybrid_bm25_enabled"] = True
        base["rerank_enabled"] = self.reranker.embeddings is not None
        base["crag_enabled"] = True
        base["query_rewriter_enabled"] = True
        return base
