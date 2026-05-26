"""
RAGAS + CRAG Evaluation — 评估增强 RAG 的 5 项指标并对比 CRAG 改写效果

运行: cd backend && python tests/evaluate_ragas.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.knowledge_base import KnowledgeBase
from app.services.rag_enhanced import (
    EnhancedKB, CRAGEnhancedKB,
    run_ragas_evaluation, RAGASReport,
    evaluate_context_recall, evaluate_retrieval_quality,
    QueryRewriter, CRAGRetriever,
)


# Test document set with variant phrasings to test CRAG rewriting
SEED_DOCS = [
    # Core documents (authoritative)
    ("《中华人民共和国节约能源法》是我国节约能源的基本法律，规定了节能管理、合理使用能源、"
     "节能技术进步等内容。固定资产投资项目应进行节能审查。", "节约能源法"),
    ("《固定资产投资项目节能审查办法》规定，年综合能源消费量达到1000吨标准煤以上"
     "或年电力消费量达到500万千瓦时以上的固定资产投资项目，应进行节能审查。", "节能审查办法"),
    ("GB/T 2589-2008《综合能耗计算通则》规定：电力折标煤系数为1.229 tce/万kWh（当量值）；"
     "天然气折标煤系数为13.3 tce/万m3；柴油折标煤系数为1.4571 tce/t。", "综合能耗计算通则"),
    ("《公共建筑节能设计标准》GB50189-2015规定建筑体形系数应控制在一定范围内。"
     "建筑体形系数越大，单位建筑面积对应的外表面积越大，传热损失就越大，不利于节能。", "GB50189-2015"),
    ("广东省2021年电网碳排放因子为6.379 t-CO2/万kWh，天然气直接排放因子为"
     "21.867219 t-CO2/万m3，柴油直接排放因子为3.2094531 t-CO2/t。", "碳排放因子"),
    ("节能报告应包含以下章节：一、项目概况；二、分析评价依据；"
     "三、项目建设及运营方案节能低碳论证和比选；四、项目能源消耗分析。", "节能报告编制规范"),
    # Variant phrasings (same topics, different wording — tests CRAG rewrite hit rate)
    ("固定资产投资项目进行节能审查，需依据国家节能法律法规和相关标准规范。"
     "节能审查是项目审批的前置条件。", "节能审查规定摘要"),
    ("根据节约能源法和广东省节能条例，新建改建扩建项目必须通过节能审查。"
     "审查内容包括项目用能工艺、设备能效、综合能耗等。", "广东省节能审查要求"),
    ("能源节约是国家基本国策。项目建设单位应在可研报告中编制节能专篇，"
     "对项目的能源利用效率进行评估。", "节能评估要求"),
    ("项目碳排放总量等于各类能源消费量乘以对应排放因子之和。"
     "电力排放因子按省级电网最新数据取用。", "碳排放计算说明"),
    ("温室气体排放核算采用排放因子法。计算公式：E = AD x EF，"
     "其中AD为活动数据，EF为排放因子。", "碳排放核算方法"),
    ("二氧化碳排放量计算需要收集项目年用电量、天然气用量等数据，"
     "乘以对应的碳排放系数。", "CO2排放量计算"),
    ("建筑物设计应优化体形系数、控制窗墙面积比，减少围护结构传热损失。"
     "体型系数越小越有利于建筑节能。", "建筑节能设计要点"),
    ("公共建筑节能设计需满足GB50189规范要求，包括体形系数限值、"
     "围护结构热工性能、供暖空调系统能效等。", "公共建筑节能规范"),
    ("降低建筑能耗的有效措施包括优化建筑朝向、控制体型系数、"
     "采用高效保温材料和节能门窗。", "建筑节能技术措施"),
    ("综合能耗折标煤计算按照GB/T 2589标准执行。不同能源品种有不同的"
     "折算系数，电力为1.229吨标准煤/万千瓦时。", "折标煤计算方法"),
    ("项目综合能耗应将各种能源消耗量统一折算为标准煤。"
     "折算系数：电力1.229，天然气13.3，柴油1.4571。", "综合能耗折算系数表"),
    ("能源折算标准煤参考值（当量值）：1万kWh电=1.229tce，"
     "1万m3天然气=13.3tce，1t柴油=1.4571tce。", "标准煤折算参考"),
    ("节能报告编制大纲：第一章项目概况，第二章评价依据，"
     "第三章建设方案节能论证，第四章能源消耗分析。", "节能报告编制大纲"),
    ("节能评估报告应涵盖项目基本情况、节能评估依据、"
     "项目用能方案分析、能源消耗测算等内容。", "节能评估报告内容"),
]

TEST_CASES = [
    {
        "query": "节能审查依据哪些法律法规？",
        "reference": "节能审查应依据《中华人民共和国节约能源法》《固定资产投资项目节能审查办法》"
                    "《广东省节约能源条例》等法律法规，以及相关国家标准如GB/T 2589《综合能耗计算通则》。",
    },
    {
        "query": "建筑体形系数的节能要求是什么？",
        "reference": "根据《公共建筑节能设计标准》GB50189-2015，建筑体形系数越大越不利于节能，"
                    "设计时应控制建筑外形减少外表面积。",
    },
    {
        "query": "折标煤计算中电力系数是多少？",
        "reference": "根据GB/T 2589-2008《综合能耗计算通则》，电力折标煤系数为1.229 tce/万kWh（当量值）。",
    },
    {
        "query": "碳排放如何计算？",
        "reference": "碳排放计算采用碳排放因子法，电力间接排放采用电网碳排放因子6.379 t-CO2/万kWh，"
                    "天然气直接排放因子为21.867 t-CO2/万m3，柴油直接排放因子为3.209 t-CO2/t。",
    },
    {
        "query": "节能报告应该包含哪些章节？",
        "reference": "节能报告应包含项目概况、分析评价依据、项目建设及运营方案节能低碳论证和比选、"
                    "项目能源消耗分析等章节。",
    },
]


def print_divider(title=""):
    print(f"\n{'='*65}")
    if title:
        print(f"  {title}")
        print(f"{'='*65}")


def print_metric(name, score):
    filled = int(score * 40)
    bar = "#" * filled + "-" * (40 - filled)
    tag = "GOOD" if score >= 0.7 else ("OK" if score >= 0.4 else "LOW")
    print(f"  {name:<22} [{bar}] {score:.1%} ({tag})")


def run_evaluation():
    print_divider("RAGAS + CRAG Evaluation")

    # Step 1: Create temp KB with all seed documents
    print("\n[1] Creating temp KB with 20 test documents...")
    tmp_dir = Path(tempfile.mkdtemp()) / "crag_eval_kb"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    class TempKB(KnowledgeBase):
        def __init__(self):
            super().__init__(persist_dir=tmp_dir, collection_name="crag_eval")

    test_kb = TempKB()
    for text, source in SEED_DOCS:
        test_kb.index_text(text, source)
    total = test_kb.get_stats().get("total_chunks", 0)
    print(f"    Indexed: {total} chunks from {len(SEED_DOCS)} documents")

    # Step 2: QueryRewriter test
    print_divider("QueryRewriter Test")
    rewriter = QueryRewriter()
    for q in ["建筑体形系数节能要求", "碳排放计算方法", "电力折标煤系数"]:
        variants = rewriter.rewrite(q)
        print(f"  {q}")
        print(f"    -> {variants}")

    # Step 3: Before vs After CRAG comparison
    print_divider("CRAG Before/After Comparison (20 docs, 5 queries)")

    kb_before = EnhancedKB(test_kb, embeddings=test_kb.embeddings)
    kb_before._sync_bm25()
    kb_after = CRAGEnhancedKB(test_kb, embeddings=test_kb.embeddings)
    kb_after._sync_bm25()

    rec_before_all, rec_after_all = [], []
    overall_before_all, overall_after_all = [], []

    for case in TEST_CASES:
        q = case["query"]
        ref = case["reference"]

        # Before
        res_b, qual_b = kb_before.search_with_quality(q, top_k=8, threshold=0.3)
        ctx_b = [r.content for r in res_b]
        rec_b = evaluate_context_recall(ctx_b, ref)["score"]

        # After (CRAG)
        res_a, qual_a = kb_after.search_with_quality(q, top_k=8, threshold=0.3)
        ctx_a = [r.content for r in res_a]
        rec_a = evaluate_context_recall(ctx_a, ref)["score"]

        gen_b = "Based on standards. " + "".join(ctx_b[:2])[:500]
        gen_a = "Based on standards. " + "".join(ctx_a[:2])[:500]
        rep_b = run_ragas_evaluation(q, gen_b, ctx_b, ref)
        rep_a = run_ragas_evaluation(q, gen_a, ctx_a, ref)

        rec_before_all.append(rec_b)
        rec_after_all.append(rec_a)
        overall_before_all.append(rep_b.overall_score)
        overall_after_all.append(rep_a.overall_score)

        delta_rec = rec_a - rec_b
        arrow = "+" if delta_rec > 0.01 else ("-" if delta_rec < -0.01 else "=")
        print(f"  {q[:35]:<35} | Rec: {rec_b:.1%}->{rec_a:.1%} {arrow}{abs(delta_rec):.1%} "
              f"| Ov: {rep_b.overall_score:.1%}->{rep_a.overall_score:.1%}")

    avg_rb = sum(rec_before_all) / len(rec_before_all)
    avg_ra = sum(rec_after_all) / len(rec_after_all)
    avg_ob = sum(overall_before_all) / len(overall_before_all)
    avg_oa = sum(overall_after_all) / len(overall_after_all)

    print(f"\n  {'Metric':<22} {'Before':>8} {'After':>8} {'Delta':>8}")
    print(f"  {'-'*46}")
    print(f"  {'Context Recall':<22} {avg_rb:>7.1%} {avg_ra:>7.1%} {avg_ra-avg_rb:>+7.1%}")
    print(f"  {'Overall Score':<22} {avg_ob:>7.1%} {avg_oa:>7.1%} {avg_oa-avg_ob:>+7.1%}")

    # Step 4: Detailed RAGAS per case (CRAG path)
    print_divider("Detailed RAGAS Scores (CRAG path)")
    all_reports = []
    for i, case in enumerate(TEST_CASES):
        q = case["query"]
        ref = case["reference"]
        results, quality = kb_after.search_with_quality(q, top_k=8, threshold=0.3)
        ctx = [r.content for r in results]
        gen = "Based on standards and regulations, combined with project data. " + "".join(ctx[:2])[:500]
        report = run_ragas_evaluation(q, gen, ctx, ref)
        all_reports.append(report)

        print(f"  Case {i+1}: {q[:40]}")
        print(f"    Retrieved: {len(results)}, Confidence: {quality.confidence_level}")
        crag_info = [d for d in quality.details if isinstance(d, dict) and d.get('crag_rewrite')]
        if crag_info:
            ci = crag_info[0]
            print(f"    CRAG Rewrite: triggered, queries={ci.get('rewrite_queries', [])[:2]}, "
                  f"improved={ci.get('quality_improved', False)}")
        print(f"    F={report.faithfulness:.1%} CP={report.context_precision:.1%} "
              f"CR={report.context_recall:.1%} CRel={report.context_relevancy:.1%} "
              f"AR={report.answer_relevancy:.1%} O={report.overall_score:.1%}")

    # Step 5: Summary
    print_divider("RAGAS Summary")
    avg_f = sum(r.faithfulness for r in all_reports) / len(all_reports)
    avg_cp = sum(r.context_precision for r in all_reports) / len(all_reports)
    avg_cr = sum(r.context_recall for r in all_reports) / len(all_reports)
    avg_crel = sum(r.context_relevancy for r in all_reports) / len(all_reports)
    avg_ar = sum(r.answer_relevancy for r in all_reports) / len(all_reports)
    avg_ov = sum(r.overall_score for r in all_reports) / len(all_reports)

    print_metric("Faithfulness", avg_f)
    print_metric("Context Precision", avg_cp)
    print_metric("Context Recall", avg_cr)
    print_metric("Context Relevancy", avg_crel)
    print_metric("Answer Relevancy", avg_ar)
    print(f"\n  {'Overall Score':<22} {'*' * int(avg_ov * 10)} {avg_ov:.1%}")

    if avg_ov >= 0.7:
        print("  RAG Health: GOOD")
    elif avg_ov >= 0.4:
        print("  RAG Health: OK")
    else:
        print("  RAG Health: LOW")

    # JSON output
    print_divider("JSON Report")
    print(json.dumps({
        "avg_metrics": {
            "faithfulness": round(avg_f, 4),
            "context_precision": round(avg_cp, 4),
            "context_recall": round(avg_cr, 4),
            "context_relevancy": round(avg_crel, 4),
            "answer_relevancy": round(avg_ar, 4),
            "overall_score": round(avg_ov, 4),
        },
        "crag_impact": {
            "recall_before": round(avg_rb, 4),
            "recall_after": round(avg_ra, 4),
            "recall_delta": round(avg_ra - avg_rb, 4),
            "overall_before": round(avg_ob, 4),
            "overall_after": round(avg_oa, 4),
            "overall_delta": round(avg_oa - avg_ob, 4),
        },
        "kb_chunks": total,
        "test_cases": len(TEST_CASES),
    }, ensure_ascii=False, indent=2))

    # Cleanup
    import shutil
    shutil.rmtree(tmp_dir, ignore_errors=True)

    return avg_ov


if __name__ == "__main__":
    score = run_evaluation()
    sys.exit(0 if score >= 0.3 else 1)
