import asyncio
import json as json_module

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File as FastAPIFile
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..models.project import Project
from ..models.material import MaterialFile
from ..models.extraction import ExtractedData
from ..models.standard import StandardData  # ensure table creation
from ..services.ai_service import AIService
from ..services.calculation_engine import CalculationEngine
from ..services.knowledge_base import general_kb, get_enhanced_kb, get_project_kb
from ..services.file_service import FileService
from ..services.data_extractor import DataExtractor


router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


class AIExtractRequest(BaseModel):
    text: str = Field(..., min_length=1)


class AIWriteSectionRequest(BaseModel):
    project_id: int
    section_name: str
    additional_context: str = ""


class AIClassifyRequest(BaseModel):
    filename: str
    content_preview: str


class AIEnhanceRequest(BaseModel):
    original_text: str
    instruction: str = ""


class AIReviewRequest(BaseModel):
    report_content: str
    requirements: str = ""


class AIChatRequest(BaseModel):
    project_id: int
    message: str
    conversation_history: list[dict] = Field(default_factory=list)


class AISaveSectionRequest(BaseModel):
    project_id: int
    section_name: str
    generated_text: str
    model_used: str = ""
    prompt_used: str = ""


ai_service = AIService()
calc_engine = CalculationEngine()


# ── 将提取数据整理为结构化、可读的章节上下文 ──

CATEGORY_LABELS = {
    "project_basic_info": "项目基本信息",
    "building_parameters": "建筑参数",
    "energy_consumption": "能源消耗数据",
    "energy_coefficients": "折标系数",
    "equipment_list": "设备清单",
    "energy_saving_measures": "节能措施",
    "review_opinions": "审查意见",
    "management_regulations": "管理制度",
    "contracts": "合同文件",
}

# 每章动态 Top-K：信息密度高的章节需要更多检索片段
CHAPTER_TOP_K = {
    "项目概况": 5,                          # 基本信息 + 建筑参数，信息密度低
    "分析评价依据": 10,                     # 法规标准多，需要大量引用
    "项目建设及运营方案节能降碳分析和比选": 12, # 设备多、比选多，信息密度最高
    "项目能源消费情况": 8,                  # 计算为主，中等
    "项目碳排放情况": 8,
    "项目拟采取的节能降碳措施": 8,
    "项目实施对所在地区完成节能降碳目标任务的影响分析": 6,
    "结论": 3,                              # 仅需汇总，最少
    "附录、附件内容": 3,
    "__all__": 8,                           # 聊天模式默认
}

# 置信度阈值：低于此值的数据在 AI 上下文中标注警告
LOW_CONFIDENCE_THRESHOLD = 0.6


def _confidence_mark(confidence: float) -> str:
    """根据置信度返回标注符号"""
    if confidence >= 0.85:
        return ""
    if confidence >= 0.6:
        return " ~"
    return " ⚠"


def _confidence_legend() -> str:
    """置信度标注图例"""
    return (
        "\n## 数据置信度说明\n"
        "- 无标注：置信度 >= 0.85，数据可靠，可直接引用\n"
        "- `~` 标注：置信度 0.6-0.85，基本可信，建议核实后引用\n"
        "- `⚠` 标注：置信度 < 0.6，低置信度，仅供参考，引用时需标注「待核实」\n"
    )


# 每个章节关心的数据类别
CHAPTER_DATA_MAP = {
    "项目概况": ["project_basic_info", "building_parameters"],
    "分析评价依据": [],
    "项目建设及运营方案节能降碳分析和比选": [
        "equipment_list", "building_parameters", "energy_saving_measures"
    ],
    "项目能源消费情况": ["energy_consumption", "energy_coefficients", "equipment_list"],
    "项目碳排放情况": ["energy_consumption"],
    "项目拟采取的节能降碳措施": ["energy_saving_measures", "management_regulations"],
    "项目实施对所在地区完成节能降碳目标任务的影响分析": [],
    "结论": [],
}


def _try_parse_json(val: str) -> dict | None:
    """尝试解析 JSON，失败返回 None"""
    import json
    try:
        obj = json.loads(val)
        if isinstance(obj, dict) and len(obj) >= 2:
            return obj
    except (json.JSONDecodeError, TypeError):
        pass
    return None


def _is_trivial_item(item: ExtractedData) -> bool:
    """跳过无意义的数据行（空能源台账、月份占位等）"""
    obj = _try_parse_json(item.data_value)
    if obj:
        # {"月份": "10"} 这种只有一个有意义字段的跳过
        meaningful = {k: v for k, v in obj.items() if v and k not in ("col_6", "col_7", "")}
        if len(meaningful) <= 1:
            return True
    # 跳过 headers 摘要行
    if "headers:" in item.data_value or "行 ×" in item.data_value:
        return False  # 表头信息保留
    if item.data_value.startswith("[共"):
        return False  # 文件总览保留
    return False


def build_chapter_context(
    project: Project,
    extracted_items: list[ExtractedData],
    section_name: str,
) -> dict:
    """
    构建章节专用的结构化上下文。
    优先以 Markdown 表格形式展示设备清单和参数数据。
    """
    # 按类别分组
    by_category: dict[str, list[ExtractedData]] = {}
    for item in extracted_items:
        by_category.setdefault(item.category, []).append(item)

    if section_name == "__all__":
        relevant_cats = list(by_category.keys())
        other_cats = []
    else:
        relevant_cats = CHAPTER_DATA_MAP.get(section_name, [])
        other_cats = [c for c in by_category if c not in relevant_cats]

    # 统计低置信度数据比例
    low_conf_count = sum(1 for it in extracted_items if it.confidence < LOW_CONFIDENCE_THRESHOLD)
    has_low_conf = low_conf_count > 0

    lines = []
    if has_low_conf:
        lines.append(_confidence_legend())

    lines.append(f"## 项目基本情况")
    lines.append(f"- 项目名称：{project.name or '待补充'}")
    lines.append(f"- 建设单位：{project.owner or '待补充'}")
    if project.owner_code:
        lines.append(f"- 统一社会信用代码：{project.owner_code}")
    lines.append(f"- 建设地点：{project.location or '待补充'}")
    lines.append(f"- 建设性质：{project.project_type or '待补充'}")
    lines.append(f"- 行业类型：{project.industry_type or '待补充'}")
    if project.building_area:
        lines.append(f"- 建筑面积：{project.building_area} m²")
    if project.site_area:
        lines.append(f"- 用地面积：{project.site_area} m²")

    # 处理每个数据类别
    for cat in relevant_cats:
        items = by_category.get(cat, [])
        if not items:
            continue
        label = CATEGORY_LABELS.get(cat, cat)
        lines.append(f"\n## {label}")

        # 尝试将设备数据格式化为 Markdown 表格
        table_data = _build_equipment_tables(items)
        if table_data:
            lines.extend(table_data)
        else:
            # 普通展示
            seen = set()
            for item in items:
                if _is_trivial_item(item):
                    continue
                key = item.data_key
                if key in seen:
                    continue
                seen.add(key)
                mark = _confidence_mark(item.confidence)
                obj = _try_parse_json(item.data_value)
                if obj:
                    params = ", ".join(f"{k}={v}" for k, v in obj.items() if v)
                    lines.append(f"- {key}：{params}{mark}")
                else:
                    val = item.data_value[:300]
                    lines.append(f"- {key}：{val}{mark}")

    # 其他数据简要展示
    if other_cats:
        other_items = []
        for cat in other_cats:
            for item in by_category.get(cat, [])[:3]:
                if _is_trivial_item(item):
                    continue
                mark = _confidence_mark(item.confidence)
                obj = _try_parse_json(item.data_value)
                if obj:
                    params = ", ".join(f"{k}={v}" for k, v in obj.items() if v)
                    other_items.append(f"- [{CATEGORY_LABELS.get(cat, cat)}] {item.data_key}：{params}{mark}")
                else:
                    other_items.append(f"- [{CATEGORY_LABELS.get(cat, cat)}] {item.data_key}：{item.data_value[:150]}{mark}")
        if other_items:
            lines.append(f"\n## 其他已提取数据")
            lines.extend(other_items[:30])

    # 缺失提示
    missing_cats = [c for c in relevant_cats if c not in by_category]
    if missing_cats:
        labels = [CATEGORY_LABELS.get(c, c) for c in missing_cats]
        lines.append(f"\n## 数据缺失提示")
        lines.append(f"以下类别的数据尚未提取：{', '.join(labels)}。请上传相关文件后再生成本章。")

    # 截断过长上下文
    full_text = "\n".join(lines)
    if len(full_text) > 8000:
        full_text = full_text[:8000] + "\n\n（数据过多已截断，请指定具体章节或设备类型。）"

    return {
        "project_name": project.name,
        "structured_context": full_text,
        "raw_data": {
            cat: {item.data_key: item.data_value for item in items}
            for cat, items in by_category.items()
        },
    }


def _build_equipment_tables(items: list[ExtractedData]) -> list[str] | None:
    """
    将 equipment_list 数据构建为 Markdown 表格。
    按 keys 相似度分组，不同设备类型分不同表。
    """
    # 收集 JSON 设备行（附加置信度标记）
    all_rows: list[dict] = []
    for item in items:
        obj = _try_parse_json(item.data_value)
        if obj and len(obj) >= 3:
            key_parts = item.data_key.split(": ", 1)
            if len(key_parts) > 1:
                name = key_parts[1][:60]
                if name and not name[0].isdigit() and len(name) > 2:
                    obj["_设备"] = name
            # 附加置信度（表格渲染时使用）
            obj["_conf"] = item.confidence
            obj["_conf_mark"] = _confidence_mark(item.confidence)
            all_rows.append(obj)

    if len(all_rows) < 2:
        return None

    # 按 key 集合分组
    groups: dict[tuple, list[dict]] = {}
    for row in all_rows:
        meaningful = tuple(sorted(
            k for k in row if not k.startswith("_")
            and k not in ("序号", "编号", "col_6", "col_7", "")
            and row.get(k)
        )[:6])
        if len(meaningful) < 2:
            continue
        groups.setdefault(meaningful, []).append(row)

    sorted_groups = sorted(groups.items(), key=lambda x: -len(x[1]))
    result = []

    for key_set, rows in sorted_groups:
        if len(rows) < 1:
            continue

        display_keys = list(key_set)[:7]
        has_device = any("_设备" in r for r in rows)
        if has_device and "_设备" not in display_keys:
            display_keys = ["_设备"] + display_keys
        display_keys = display_keys[:7]
        if len(display_keys) < 2:
            continue

        # 置信度列（仅当存在低置信度数据时添加）
        has_low = any(r.get("_conf", 1.0) < LOW_CONFIDENCE_THRESHOLD for r in rows)
        header_keys = list(display_keys)
        if has_low:
            header_keys.append("置信")

        result.append("")
        result.append("| " + " | ".join(header_keys) + " |")
        result.append("|" + "|".join(["---"] * len(header_keys)) + "|")

        shown = set()
        for row in rows[:30]:
            key_val = tuple(str(row.get(k, ""))[:20] for k in display_keys)
            if key_val in shown:
                continue
            shown.add(key_val)
            vals = [str(row.get(k, ""))[:60] for k in display_keys]
            if has_low:
                vals.append(row.get("_conf_mark", ""))
            result.append("| " + " | ".join(vals) + " |")

    return result if len(result) > 2 else None


# ── Endpoints ──

@router.post("/extract")
async def ai_extract(request: AIExtractRequest):
    result = await ai_service.extract_data_from_text(request.text)
    return {"status": "ok", "data": result}


@router.post("/write-section")
async def ai_write_section(
    request: AIWriteSectionRequest,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == request.project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    stmt = select(ExtractedData).where(ExtractedData.project_id == request.project_id)
    data_result = await db.execute(stmt)
    extracted_items = data_result.scalars().all()

    # 1. 构建章节专用的结构化上下文
    chapter_ctx = build_chapter_context(project, extracted_items, request.section_name)

    # 2. 查询知识库（动态 Top-K 按章节）
    top_k = CHAPTER_TOP_K.get(request.section_name, 5)
    kb_context = ""
    try:
        enhanced = get_enhanced_kb("general")
        if hasattr(enhanced, 'search_context'):
            kb_context = enhanced.search_context(request.section_name, top_k=top_k)
        else:
            docs = general_kb.search(request.section_name, top_k=top_k)
            kb_context = "\n\n---\n\n".join(
                f"[{d.get('source', '')}]\n{d.get('content', '')}" for d in docs
            )
    except Exception:
        kb_context = "（知识库暂无相关内容）"

    # 3. 运行计算引擎，注入能耗数据
    extracted_dict = {item.data_key: item.data_value for item in extracted_items}
    energy_summary = calc_engine.calculate_total(extracted_dict)
    calc_result = {
        "total_tce": energy_summary.total_tce,
        "total_carbon": energy_summary.total_carbon,
        "electricity_kwh": energy_summary.electricity_kwh,
        "electricity_tce": energy_summary.electricity_tce,
        "natural_gas_m3": energy_summary.natural_gas_m3,
        "natural_gas_tce": energy_summary.natural_gas_tce,
        "diesel_t": energy_summary.diesel_t,
        "diesel_carbon": energy_summary.diesel_carbon,
        "unit_area_energy": energy_summary.unit_area_energy,
    }

    # 4. 组装完整数据给 AI
    project_data = {
        "structured_context": chapter_ctx["structured_context"],
        "知识库参考资料": kb_context[:4000],
        "能源计算结果": calc_result,
    }

    content = await ai_service.write_section(
        request.section_name,
        project_data,
        request.additional_context,
    )

    return {
        "status": "ok",
        "section_name": request.section_name,
        "content": content,
        "kb_sources": len(kb_context.split("---")) if kb_context else 0,
        "calculation_used": True,
    }


@router.post("/classify")
async def ai_classify(request: AIClassifyRequest):
    result = await ai_service.classify_material(
        request.filename, request.content_preview
    )
    return {
        "status": "ok",
        "category": result.category,
        "confidence": result.confidence,
        "reason": result.reason,
    }


@router.post("/enhance")
async def ai_enhance(request: AIEnhanceRequest):
    content = await ai_service.enhance_text(
        request.original_text, request.instruction
    )
    return {"status": "ok", "content": content}


@router.post("/review")
async def ai_review(request: AIReviewRequest):
    content = await ai_service.review_section(
        request.report_content, request.requirements
    )
    return {"status": "ok", "content": content}


@router.post("/sections")
async def save_ai_section(
    request: AISaveSectionRequest,
    db: AsyncSession = Depends(get_db),
):
    from ..models.report import AIGeneration

    record = AIGeneration(
        project_id=request.project_id,
        report_id=None,
        section_name=request.section_name,
        generated_text=request.generated_text,
        model_used=request.model_used or settings.AI_MODEL,
        prompt_used=request.prompt_used,
        tokens_used=None,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return {
        "status": "ok",
        "id": record.id,
        "section_name": record.section_name,
        "message": "章节内容已保存",
    }


@router.get("/sections/{project_id}")
async def get_ai_sections(
    project_id: int,
    db: AsyncSession = Depends(get_db),
):
    from ..models.report import AIGeneration

    result = await db.execute(
        select(AIGeneration)
        .where(
            AIGeneration.project_id == project_id,
            AIGeneration.report_id == None,
        )
        .order_by(AIGeneration.created_at.desc())
    )
    items = result.scalars().all()
    return {
        "sections": [
            {
                "id": item.id,
                "section_name": item.section_name,
                "generated_text": item.generated_text[:500] + "..." if len(item.generated_text) > 500 else item.generated_text,
                "model_used": item.model_used,
                "created_at": item.created_at.isoformat() if item.created_at else None,
            }
            for item in items
        ]
    }


@router.delete("/sections/{section_id}")
async def delete_ai_section(
    section_id: int,
    db: AsyncSession = Depends(get_db),
):
    from ..models.report import AIGeneration

    result = await db.execute(select(AIGeneration).where(AIGeneration.id == section_id))
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="章节不存在")
    await db.delete(item)
    await db.commit()
    return {"message": "章节已删除"}


@router.post("/chat")
async def ai_chat(
    request: AIChatRequest,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == request.project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    stmt = select(ExtractedData).where(ExtractedData.project_id == request.project_id)
    data_result = await db.execute(stmt)
    extracted_items = data_result.scalars().all()

    # 聊天模式：注入全部已提取数据（不限特定章节）
    ctx = build_chapter_context(project, extracted_items, "__all__")

    # KB 上下文（通用知识库）
    kb_text = ""
    try:
        enhanced = get_enhanced_kb("general")
        if hasattr(enhanced, 'search_context'):
            kb_text = enhanced.search_context(request.message, top_k=CHAPTER_TOP_K.get("__all__", 8))
    except Exception:
        pass

    # 项目知识库（项目专属素材）
    project_kb_text = ""
    try:
        project_kb = get_project_kb(request.project_id)
        if hasattr(project_kb, 'search_context'):
            project_kb_text = project_kb.search_context(request.message, top_k=5)
        elif hasattr(project_kb, 'search'):
            docs = project_kb.search(request.message, top_k=5)
            project_kb_text = "\n\n---\n\n".join(
                f"[项目素材: {d.get('source','')}]\n{d.get('content','')}" for d in docs
            )
    except Exception:
        pass

    # JSON 标准数据精确查询
    import logging
    _logger = logging.getLogger("ai_chat")
    json_std_text = ""
    try:
        json_std_text = general_kb.lookup_json(request.message)
        _logger.info(f"JSON lookup result: {len(json_std_text)} chars")
    except Exception as e:
        _logger.warning(f"JSON lookup failed: {e}")

    # 计算引擎：检测查询中的计算需求，自动运行
    calc_result_text = ""
    try:
        import re as _re
        msg = request.message
        calc_keywords = ['折标煤','tce','碳排放','碳排','计算','万kWh','万m3','吨柴油',
                         '综合能耗','单位能耗','用电量','用气量','标准煤','等价值','当量值']
        if any(kw in msg for kw in calc_keywords):
            # Extract numeric parameters
            elec_match = _re.search(r'(\d+\.?\d*)\s*万\s*kWh|(\d+\.?\d*)\s*万kWh|(\d+\.?\d*)\s*万度', msg)
            gas_match = _re.search(r'(\d+\.?\d*)\s*万\s*m3|(\d+\.?\d*)\s*万m3|(\d+\.?\d*)\s*万立方米', msg)
            diesel_match = _re.search(r'(\d+\.?\d*)\s*吨?\s*柴油|柴油\s*(\d+\.?\d*)\s*吨', msg)

            if elec_match:
                val = float([g for g in elec_match.groups() if g][0])
                from ..utils.constants import DEFAULT_ENERGY_COEFFICIENTS
                coeff = DEFAULT_ENERGY_COEFFICIENTS['electricity']['value']
                result_tce = val * coeff
                calc_result_text = (
                    f"## 系统计算结果（代码计算，100%可信，禁止修改）\n"
                    f"- 电力折标煤公式: E_tce = E_kWh × {coeff} tce/万kWh\n"
                    f"- 输入: {val} 万kWh\n"
                    f"- 结果: {result_tce:.2f} tce\n"
                    f"- 系数来源: GB/T 2589-2008 电力当量值折标系数\n"
                )
                # Also check carbon
                if '碳排放' in msg or '碳' in msg:
                    from ..utils.constants import CARBON_EMISSION_FACTORS
                    c_coeff = CARBON_EMISSION_FACTORS['electricity']['value']
                    c_result = val * c_coeff
                    calc_result_text += (
                        f"- 电力碳排放公式: C_elec = E_kWh × {c_coeff} t-CO2/万kWh\n"
                        f"- 碳排放结果: {c_result:.2f} t-CO2\n"
                    )
    except Exception as e:
        _logger.warning(f"Calc engine failed: {e}")

    project_context = {
        "project_name": project.name,
        "project_owner": project.owner,
        "project_location": project.location,
        "structured_data": ctx["structured_context"],
    }

    # 预计算建筑面积聚合（如果有建筑数据，由代码计算，AI不可重算）
    calc_inject = ""
    building_items = [it for it in extracted_items if "建筑面积" in it.data_key or "基底面积" in it.data_value]
    if building_items:
        try:
            import json as _json
            buildings = []
            for it in building_items:
                obj = _json.loads(it.data_value) if isinstance(it.data_value, str) and it.data_value.startswith("{") else None
                if obj and "建筑类型" in obj:
                    buildings.append(obj)
            if buildings:
                # 代码聚合建筑面积（不依赖calculation router）
                by_type = {}
                for b in buildings:
                    bt = b.get("建筑类型", "其他")
                    if bt not in by_type:
                        by_type[bt] = {"count": 0, "total": 0.0, "rongji": 0.0, "buji": 0.0}
                    by_type[bt]["count"] += 1
                    try:
                        by_type[bt]["rongji"] += float(str(b.get("建筑面积/㎡-容积率", "0")).replace(",", "").replace("-", "0"))
                    except: pass
                    try:
                        by_type[bt]["buji"] += float(str(b.get("不计容积率", "0")).replace(",", "").replace("-", "0"))
                    except: pass
                    try:
                        by_type[bt]["total"] += float(str(b.get("总和", "0")).replace(",", "").replace("-", "0"))
                    except: pass

                groups = sorted(by_type.items(), key=lambda x: -x[1]["total"])
                stats = {"groups": [{"建筑类型": k, "建筑数量": v["count"],
                          "总建筑面积(㎡)": round(v["total"], 2),
                          "容积率面积(㎡)": round(v["rongji"], 2),
                          "不计容积率面积(㎡)": round(v["buji"], 2)}
                         for k, v in groups]}
                calc_inject = "\n## 建筑面积代码聚合结果（系统计算，100%可信任）\n"
                calc_inject += "| 建筑类型 | 数量 | 总建筑面积(㎡) | 容积率面积(㎡) | 不计容积率面积(㎡) |\n"
                calc_inject += "|---|---|---|---|---|\n"
                for g in groups:
                    calc_inject += f"| {g[0]} | {g[1]['count']} | {g[1]['total']} | {g[1]['rongji']} | {g[1]['buji']} |\n"
                all_total = round(sum(g[1]['total'] for g in groups), 2)
                all_rongji = round(sum(g[1]['rongji'] for g in groups), 2)
                all_buji = round(sum(g[1]['buji'] for g in groups), 2)
                all_count = sum(g[1]['count'] for g in groups)
                calc_inject += f"\n**汇总**：总建筑面积 {all_total} ㎡"
                calc_inject += f"（容积率 {all_rongji} + 不计容积率 {all_buji}）"
                calc_inject += f"，建筑总数 {all_count} 栋。\n"
                calc_inject += "*以上数值由系统计算引擎聚合，禁止AI重新计算或修改。*\n"

                # 归属关系检测：子项建筑可能已包含在主体内
                sub_items = ["公厕", "垃圾站", "门卫", "配电房", "水泵房", "门卫室"]
                potential_overlaps = []
                for b in buildings:
                    name_parts = b.get("编号", "")
                    btype = b.get("建筑类型", "")
                    for sub in sub_items:
                        if sub in name_parts or sub in btype:
                            potential_overlaps.append(
                                f"- {name_parts}（{btype}）：可能已包含在主体建筑指标内，需人工确认是否独立计算"
                            )
                            break
                if potential_overlaps:
                    calc_inject += "\n### 归属关系提醒\n"
                    calc_inject += "以下子项建筑可能与主体建筑存在包含关系，汇总时需人工确认：\n"
                    calc_inject += "\n".join(potential_overlaps[:8])
                    calc_inject += "\n"

                # 地下空间关联检测
                underground = [b for b in buildings if "地下" in b.get("编号", "")]
                above_ground = [b for b in buildings if "地下" not in b.get("编号", "")]
                if underground and above_ground:
                    calc_inject += "\n### 地下空间关联提示\n"
                    calc_inject += "存在地下空间，需确认与地上建筑的归属关系：\n"
                    for ug in underground[:5]:
                        calc_inject += f"- {ug.get('编号', '?')}（面积 {ug.get('总和', '?')} m²）\n"
                    calc_inject += "⚠ 以上地下空间可能隶属于对应地上单体，请勿遗漏。\n"
        except Exception:
            pass

    # 5. 获取优质回答示例（自训练）
    quality_examples = ""
    try:
        from ..models.ai_feedback import AIFeedback
        tags = _extract_tags(request.message)
        conditions = [AIFeedback.tags.contains(t) for t in tags[:5]]
        if conditions:
            from sqlalchemy import or_
            fb_stmt = (
                select(AIFeedback)
                .where(AIFeedback.is_quality_example == True, or_(*conditions))
                .order_by(AIFeedback.quality_score.desc())
                .limit(3)
            )
        else:
            fb_stmt = (
                select(AIFeedback)
                .where(AIFeedback.is_quality_example == True)
                .order_by(AIFeedback.quality_score.desc(), AIFeedback.created_at.desc())
                .limit(3)
            )
        fb_result = await db.execute(fb_stmt)
        examples = fb_result.scalars().all()
        if examples:
            parts = ["以下是以往获得好评的回答示例，请参考其风格和深度：\n"]
            for i, ex in enumerate(examples, 1):
                parts.append(f"### 示例{i}（质量评分: {ex.quality_score:.1f}）")
                parts.append(f"**问题**: {ex.question[:200]}")
                parts.append(f"**回答**: {ex.answer[:500]}")
                parts.append("")
            quality_examples = "\n".join(parts)
    except Exception:
        pass

    # 合并所有 KB 上下文
    full_kb_context = kb_text[:3000] if kb_text else ""
    if project_kb_text:
        full_kb_context += "\n\n## 项目知识库素材\n" + project_kb_text[:1000]

    # 合并计算结果
    full_calc = calc_inject
    if calc_result_text:
        full_calc = calc_result_text + "\n" + calc_inject if calc_inject else calc_result_text

    content = await ai_service.chat(
        request.message,
        {
            "project_context": project_context,
            "kb_context": full_kb_context,
            "计算结果": full_calc,
            "quality_examples": quality_examples,
            "json_standards": json_std_text,
        },
        request.conversation_history,
    )
    return {
        "status": "ok",
        "message": content,
        "_debug": {
            "json_std_len": len(json_std_text),
            "kb_len": len(full_kb_context),
            "project_kb_len": len(project_kb_text),
            "calc_result_len": len(calc_result_text),
        }
    }


@router.post("/chat/stream")
async def ai_chat_stream(
    request: AIChatRequest,
    db: AsyncSession = Depends(get_db),
):
    """Streaming version — same 5-source context, but tokens flow as they generate."""
    result = await db.execute(select(Project).where(Project.id == request.project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    stmt = select(ExtractedData).where(ExtractedData.project_id == request.project_id)
    data_result = await db.execute(stmt)
    extracted_items = data_result.scalars().all()

    # Build context (same as non-streaming)
    ctx = build_chapter_context(project, extracted_items, "__all__")
    project_context = {
        "project_name": project.name,
        "project_owner": project.owner or "",
        "project_location": project.location or "",
        "structured_data": ctx["structured_context"],
    }
    context_str = json_module.dumps(project_context, ensure_ascii=False, indent=2)

    # KB context
    kb_text = ""
    try:
        enhanced = get_enhanced_kb("general")
        if hasattr(enhanced, 'search_context'):
            kb_text = enhanced.search_context(request.message, top_k=CHAPTER_TOP_K.get("__all__", 8))
    except Exception:
        pass

    # JSON standards
    json_std_text = general_kb.lookup_json(request.message) if hasattr(general_kb, 'lookup_json') else ""

    # Build full prompt
    full_kb_context = kb_text[:3000] if kb_text else ""
    if json_std_text:
        full_kb_context += "\n\n" + json_std_text

    history_str = ""
    if request.conversation_history:
        for msg in request.conversation_history[-10:]:
            history_str += f"{msg.get('role','user')}: {msg.get('content','')}\n"

    prompt_template = ai_service._load_prompt("chat_assistant.txt")
    user_prompt = (
        prompt_template
        .replace("{json_standards}", json_std_text)
        .replace("{quality_examples}", "")
        .replace("{project_context}", context_str)
        .replace("{kb_context}", full_kb_context)
        .replace("{calculation_result}", "")
        .replace("{conversation_history}", history_str)
        .replace("{user_message}", request.message)
    )
    system_prompt = (
        "你是一位资深的节能报告撰写专家。\n"
        "项目数据>知识库>JSON标准数据>预训练知识。"
        "JSON标准数据中的数值是GB国标精确值，必须引用。\n"
        "铁律: SCB18=1级能效 SCB14=2级能效 SCB13=3级能效。\n"
        "变压器能效对标必须用固定表格格式。所有数值从JSON提取F级120℃数据，不得编造。"
    )

    async def event_stream():
        yield f"data: {json_module.dumps({'type': 'status', 'msg': '正在查阅项目资料...'}, ensure_ascii=False)}\n\n"
        await asyncio.sleep(0.1)
        yield f"data: {json_module.dumps({'type': 'status', 'msg': '正在检索知识库...'}, ensure_ascii=False)}\n\n"
        await asyncio.sleep(0.1)
        if json_std_text:
            yield f"data: {json_module.dumps({'type': 'status', 'msg': '查到国标精确数据，正在整理...'}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.1)
        yield f"data: {json_module.dumps({'type': 'status', 'msg': 'AI正在撰写回答...'}, ensure_ascii=False)}\n\n"

        full_response = ""
        async for token in ai_service._call_llm_stream(system_prompt, user_prompt, temperature=0.6):
            if token.startswith("[AI 调用失败"):
                yield f"data: {json_module.dumps({'type': 'error', 'msg': token}, ensure_ascii=False)}\n\n"
                break
            full_response += token
            yield f"data: {json_module.dumps({'type': 'token', 'content': token}, ensure_ascii=False)}\n\n"

        yield f"data: {json_module.dumps({'type': 'done', 'full': full_response}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


class ExportExcelRequest(BaseModel):
    content: str = Field(..., min_length=1, description="包含Markdown表格的文本")


@router.post("/export-excel")
async def export_excel(request: ExportExcelRequest):
    """将AI生成的Markdown表格导出为Excel文件。"""
    import re
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, Border, Side, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "报告数据"

    # Parse markdown tables
    lines = request.content.split('\n')
    row_idx = 1
    header_font = Font(bold=True, size=11)
    header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )

    in_table = False
    for line in lines:
        stripped = line.strip()
        # Detect table start and title
        if stripped.startswith('###') or (stripped.startswith('表') and '能效' in stripped):
            if row_idx > 1:
                row_idx += 1  # blank row between tables
            ws.cell(row=row_idx, column=1, value=stripped.lstrip('# ')).font = Font(bold=True, size=13)
            row_idx += 1
            continue

        if stripped.startswith('|') and stripped.endswith('|'):
            if not in_table:
                in_table = True
            # Skip separator rows like |---|---|
            if re.match(r'^\|[\s\-:|]+\|$', stripped):
                continue
            cells = [c.strip() for c in stripped.split('|')[1:-1]]
            if not any(c for c in cells):
                continue
            for ci, val in enumerate(cells):
                cell = ws.cell(row=row_idx, column=ci + 1, value=val)
                cell.border = thin_border
                cell.alignment = Alignment(horizontal='center')
                if row_idx == 1 or (in_table and row_idx > 1 and ws.cell(row=row_idx-1, column=1).font.bold):
                    pass  # header styling handled below
            # Style header row
            if in_table and row_idx > 1:
                prev_cell = ws.cell(row=row_idx-1, column=1)
                if prev_cell.font and prev_cell.font.bold:
                    for ci in range(len(cells)):
                        c = ws.cell(row=row_idx, column=ci+1)
                        c.font = header_font
                        c.fill = header_fill
            row_idx += 1
        elif in_table and not stripped:
            in_table = False
            row_idx += 1

    # Auto-width columns
    for col in ws.columns:
        max_len = max((len(str(c.value or '')) for c in col), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 30)

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=report_table.xlsx"}
    )


class KBIndexRequest(BaseModel):
    project_id: int
    content: str = Field(..., min_length=10, description="要入库的文本内容")
    source_name: str = Field(default="AI助手建议入库", description="来源标识")
    kb_type: str = Field(default="project", description="入库位置: project / general / both")


@router.post("/index-to-kb")
async def index_to_kb(
    request: KBIndexRequest,
    db: AsyncSession = Depends(get_db),
):
    """将AI助手建议的内容索引到知识库。支持项目库、通用库、或两者同时。"""
    indexed = []
    errors = []

    kb_types = []
    if request.kb_type in ("project", "both"):
        kb_types.append("project")
    if request.kb_type in ("general", "both"):
        kb_types.append("general")

    for kbt in kb_types:
        try:
            if kbt == "general":
                general_kb.index_text(
                    text=request.content,
                    source_name=f"{request.source_name} (project_id={request.project_id})",
                )
                indexed.append("general")
            else:
                project_kb = get_project_kb(request.project_id)
                project_kb.index_text(
                    text=request.content,
                    source_name=request.source_name,
                )
                indexed.append("project")
        except Exception as e:
            errors.append(f"{kbt}: {str(e)}")

    return {
        "status": "ok" if indexed else "error",
        "indexed": indexed,
        "errors": errors,
        "message": f"已入库到: {', '.join(indexed)}" if indexed else f"入库失败: {', '.join(errors)}",
    }


@router.post("/upload-chat-file")
async def upload_chat_file(
    project_id: int,
    file: UploadFile = FastAPIFile(...),
    db: AsyncSession = Depends(get_db),
):
    """Upload a file within the AI chat session, extract with max confidence,
    and replace any conflicting old data in the database.

    This is for report writers who bring their own prepared data files.
    """
    # 1. Validate project
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    # 2. Save file
    file_service = FileService()
    material = await file_service.save_file(
        db=db,
        project_id=project_id,
        file=file,
        subcategory="AI会话上传",
    )

    # 3. Extract with max confidence + replace old data
    extractor = DataExtractor(ai_service=ai_service)
    extracted = await extractor.extract_from_file(
        db=db,
        material=material,
        use_ai=True,
        confidence_override=1.0,
        replace_existing=True,
    )

    # 4. Build summary
    replaced = getattr(extracted[0], '_replaced_count', 0) if extracted else 0
    by_category = {}
    for item in extracted:
        cat = item.category
        if cat not in by_category:
            by_category[cat] = 0
        by_category[cat] += 1

    return {
        "status": "ok",
        "file_name": file.filename,
        "file_type": material.file_type,
        "extracted_count": len(extracted),
        "replaced_count": replaced,
        "by_category": by_category,
        "confidence": 1.0,
        "message": (
            f"已从「{file.filename}」提取 {len(extracted)} 条数据（置信度 100%）。"
            + (f"替换了 {replaced} 条旧数据。" if replaced else "无冲突数据。")
        ),
        "sample": [
            {"category": r.category, "key": r.data_key, "value": r.data_value[:80]}
            for r in extracted[:10]
        ],
    }


# ═══════════════════════════════════════════════════════════
# AI Feedback & Self-Training
# ═══════════════════════════════════════════════════════════


class AIFeedbackRequest(BaseModel):
    project_id: int
    question: str = ""
    answer: str = ""
    rating: int = Field(default=1, ge=-1, le=1, description="1=点赞, -1=踩, 0=中性")
    section_name: str = ""
    category: str = ""


@router.post("/feedback")
async def record_feedback(
    request: AIFeedbackRequest,
    db: AsyncSession = Depends(get_db),
):
    """Record user thumbs-up/down on an AI response. Positive ratings feed the
    self-training pipeline — high-quality Q&A pairs are reused as few-shot examples."""
    from ..models.ai_feedback import AIFeedback
    # Auto-tag based on content keywords
    tags = _extract_tags(request.question + " " + request.answer)

    feedback = AIFeedback(
        project_id=request.project_id,
        section_name=request.section_name,
        category=request.category,
        question=request.question,
        answer=request.answer,
        rating=request.rating,
        quality_score=_compute_quality(request.rating),
        is_quality_example=(request.rating == 1),
        tags=",".join(tags),
    )
    db.add(feedback)
    await db.commit()
    await db.refresh(feedback)

    # Count stats
    from sqlalchemy import func as sqla_func
    pos_result = await db.execute(
        select(sqla_func.count(AIFeedback.id)).where(AIFeedback.rating == 1)
    )
    total_result = await db.execute(
        select(sqla_func.count(AIFeedback.id))
    )
    pos_count = pos_result.scalar() or 0
    total_count = total_result.scalar() or 0

    return {
        "status": "ok",
        "feedback_id": feedback.id,
        "rating": request.rating,
        "is_quality_example": feedback.is_quality_example,
        "tags": tags,
        "stats": {
            "total_ratings": total_count,
            "positive_pct": round(pos_count / total_count * 100, 1) if total_count > 0 else 0,
        },
    }


@router.get("/quality-examples")
async def get_quality_examples(
    topic: str = "",
    limit: int = 5,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve top-rated Q&A examples for few-shot injection.
    If topic is provided, filter by tag/topic similarity.
    """
    from ..models.ai_feedback import AIFeedback
    stmt = select(AIFeedback).where(
        AIFeedback.is_quality_example == True,
        AIFeedback.rating == 1,
    )
    if topic:
        tags = _extract_tags(topic)
        # Fuzzy match: any tag overlap
        conditions = [AIFeedback.tags.contains(t) for t in tags[:5]]
        if conditions:
            from sqlalchemy import or_
            stmt = stmt.where(or_(*conditions))

    stmt = stmt.order_by(
        AIFeedback.quality_score.desc(),
        AIFeedback.created_at.desc(),
    ).limit(limit)

    result = await db.execute(stmt)
    items = result.scalars().all()

    return {
        "count": len(items),
        "examples": [
            {
                "id": item.id,
                "question": item.question[:200],
                "answer": item.answer[:500],
                "quality_score": item.quality_score,
                "tags": item.tags,
            }
            for item in items
        ],
    }


def _extract_tags(text: str) -> list[str]:
    """Extract domain-relevant tags from text for later retrieval matching."""
    tag_keywords = [
        "项目概况", "分析评价", "建设方案", "能源消费", "碳排放",
        "节能措施", "影响分析", "结论", "附录",
        "能效", "COP", "传热系数", "窗墙比", "体形系数", "遮阳",
        "变压器", "冷水机组", "空调", "水泵", "风机", "照明",
        "电力", "天然气", "柴油", "新鲜水", "综合能耗",
        "对标", "标准", "限值", "审查",
        "LPD", "SHGC", "tce", "碳排放因子",
    ]
    found = []
    text_lower = text.lower()
    for kw in tag_keywords:
        if kw.lower() in text_lower:
            found.append(kw)
    return found[:10]


def _compute_quality(rating: int) -> float:
    """Convert rating to quality score for ranking."""
    if rating == 1:
        return 1.0
    elif rating == -1:
        return 0.0
    return 0.5


# ═══════════════════════════════════════════════════════════
# Prompt Tuning — feedback-driven system prompt optimization
# ═══════════════════════════════════════════════════════════

# Prompt dimensions that can be tuned based on feedback
PROMPT_DIMENSIONS = {
    "对标分析深度": {
        "keywords": ["对标", "标准", "限值", "国标", "GB"],
        "strengthen": "每段分析必须引用至少一个具体标准编号和限值，对比后再下结论。",
        "default_weight": 0.5,
    },
    "数据具体性": {
        "keywords": ["数据", "数值", "具体", "数字", "参数"],
        "strengthen": "禁止使用'较好''基本满足''较为合理'等模糊表述，必须给出具体数值。",
        "default_weight": 0.5,
    },
    "可操作建议": {
        "keywords": ["建议", "改进", "措施", "方案", "下一步"],
        "strengthen": "每个评价结论后必须给出1-2条可操作的具体建议（含技术方案或参数目标值）。",
        "default_weight": 0.3,
    },
    "结构完整性": {
        "keywords": ["三段式", "结构", "数据陈述", "对标分析", "评价结论"],
        "strengthen": "严格按「数据陈述→对标分析→评价结论」三段式组织，缺一不可。",
        "default_weight": 0.4,
    },
}


@router.get("/prompt-tuning")
async def get_prompt_tuning(
    db: AsyncSession = Depends(get_db),
):
    """Analyze feedback patterns and suggest system prompt adjustments.
    Returns a weighted tuning profile based on liked vs disliked response patterns.
    """
    from ..models.ai_feedback import AIFeedback
    from sqlalchemy import func as sqla_func

    # Total stats
    total_result = await db.execute(select(sqla_func.count(AIFeedback.id)))
    total = total_result.scalar() or 0

    pos_result = await db.execute(
        select(sqla_func.count(AIFeedback.id)).where(AIFeedback.rating == 1)
    )
    neg_result = await db.execute(
        select(sqla_func.count(AIFeedback.id)).where(AIFeedback.rating == -1)
    )
    pos = pos_result.scalar() or 0
    neg = neg_result.scalar() or 0

    if total < 5:
        return {
            "status": "insufficient_data",
            "message": f"仅有 {total} 条反馈，需要至少 5 条才能进行调优分析",
            "total": total,
        }

    # Analyze which dimensions need strengthening
    tuning_profile = {}
    for dim_name, dim_config in PROMPT_DIMENSIONS.items():
        # Count keyword hits in negative feedback
        neg_kw_count = 0
        pos_kw_count = 0

        neg_result2 = await db.execute(
            select(AIFeedback).where(AIFeedback.rating == -1)
        )
        for fb in neg_result2.scalars().all():
            for kw in dim_config["keywords"]:
                if kw in fb.question or kw in fb.answer:
                    neg_kw_count += 1
                    break

        pos_result2 = await db.execute(
            select(AIFeedback).where(AIFeedback.rating == 1)
        )
        for fb in pos_result2.scalars().all():
            for kw in dim_config["keywords"]:
                if kw in fb.question or kw in fb.answer:
                    pos_kw_count += 1
                    break

        # Compute: if negative feedback often mentions this dimension,
        # increase its weight in the system prompt
        neg_ratio = neg_kw_count / max(neg, 1)
        pos_ratio = pos_kw_count / max(pos, 1)

        # Tuning signal: high neg_ratio means this dimension needs attention
        adjusted_weight = dim_config["default_weight"] + neg_ratio - pos_ratio * 0.5
        adjusted_weight = max(0.1, min(1.0, adjusted_weight))  # clamp

        tuning_profile[dim_name] = {
            "default_weight": dim_config["default_weight"],
            "adjusted_weight": round(adjusted_weight, 2),
            "neg_mentions": neg_kw_count,
            "pos_mentions": pos_kw_count,
            "should_strengthen": adjusted_weight > dim_config["default_weight"] + 0.1,
            "instruction": dim_config["strengthen"] if adjusted_weight > dim_config["default_weight"] + 0.1 else None,
        }

    # Build optimized prompt injection
    strengthen_dims = [
        (name, info)
        for name, info in tuning_profile.items()
        if info["should_strengthen"]
    ]
    prompt_injection = ""
    if strengthen_dims:
        prompt_injection = "## 反馈驱动的重点优化方向\n"
        prompt_injection += "根据用户反馈数据分析，以下方面需要特别加强：\n\n"
        for name, info in strengthen_dims:
            prompt_injection += f"- **{name}**: {info['instruction']}\n"

    return {
        "status": "ok",
        "total_feedback": total,
        "positive_pct": round(pos / total * 100, 1) if total > 0 else 0,
        "negative_pct": round(neg / total * 100, 1) if total > 0 else 0,
        "tuning_profile": tuning_profile,
        "prompt_injection": prompt_injection or "当前各维度评分均衡，无需特别调优",
        "quality_example_count": pos,
    }
