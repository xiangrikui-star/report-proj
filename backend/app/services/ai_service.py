import json
import re
from pathlib import Path
from dataclasses import dataclass, field

from openai import AsyncOpenAI

from ..config import settings
from ..utils.constants import EXTRACTION_CATEGORIES, REPORT_SECTIONS


@dataclass
class AIConfig:
    base_url: str = ""
    api_key: str = ""
    model: str = ""


@dataclass
class MaterialClassification:
    category: str = "other"
    confidence: float = 0.0
    reason: str = ""


class AIService:
    def __init__(self, config: AIConfig = None):
        cfg = config or AIConfig(
            base_url=settings.AI_BASE_URL,
            api_key=settings.AI_API_KEY,
            model=settings.AI_MODEL,
        )
        self.client = AsyncOpenAI(base_url=cfg.base_url, api_key=cfg.api_key)
        self.model = cfg.model
        self.prompts_dir = Path(__file__).parent.parent.parent / "prompts"

    def _load_prompt(self, name: str) -> str:
        path = self.prompts_dir / name
        if path.exists():
            return path.read_text(encoding="utf-8")
        return ""

    async def _call_llm(self, system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
        try:
            resp = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=4096,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:
            return f"[AI 调用失败: {str(e)}]"

    async def _call_llm_stream(self, system_prompt: str, user_prompt: str, temperature: float = 0.6):
        """Stream LLM response token by token via async generator."""
        try:
            stream = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=4096,
                stream=True,
            )
            async for chunk in stream:
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content
        except Exception as e:
            yield f"[AI 调用失败: {str(e)}]"

    # JSON Schema for extracted data validation
    EXTRACTION_SCHEMA_FIELDS = {
        "项目名称", "建设单位", "统一社会信用代码", "建设地点",
        "建设性质", "行业类型", "建筑面积", "用地面积", "建筑类型",
        "层数", "建筑高度", "体形系数", "窗墙比", "传热系数", "节能率",
        "年用电量", "年用气量", "年柴油用量", "年用水量",
        "主要设备及参数", "节能措施",
    }

    async def extract_data_from_text(self, text: str) -> dict:
        if not text.strip():
            return {}

        # For long text, use chunked extraction
        if len(text) > 6000:
            return await self._extract_data_chunked(text)

        return await self._extract_data_single(text[:6000])

    async def extract_data_with_tables(
        self, text: str, table_json_list: list[dict] = None
    ) -> dict:
        """Extract data from text with structured table data as additional context."""
        if not text.strip() and not table_json_list:
            return {}

        prompt_template = self._load_prompt("extract_data.txt")
        if not prompt_template:
            return {}

        # Build context: text + structured tables
        context_parts = []
        if text.strip():
            context_parts.append(f"## 文本内容\n{text[:4000]}")
        if table_json_list:
            import json as _json
            for ti, tbl in enumerate(table_json_list):
                tbl_str = _json.dumps(tbl, ensure_ascii=False, indent=2)
                context_parts.append(f"## 结构化表格{ti + 1}\n{tbl_str}")

        user_prompt = prompt_template.replace("{text}", "\n\n".join(context_parts))
        system_prompt = (
            "你是一名专业的节能报告数据提取专家。"
            "优先从结构化表格中提取精确数值，文本内容作为补充。"
            "请严格按照JSON格式输出结果。"
        )
        result = await self._call_llm(system_prompt, user_prompt, temperature=0.1)
        return self._parse_json_response(result)

    async def _extract_data_single(self, text: str) -> dict:
        """Single-pass extraction for text <= 6000 chars."""
        prompt_template = self._load_prompt("extract_data.txt")
        if not prompt_template:
            return {}
        user_prompt = prompt_template.replace("{text}", text)
        system_prompt = "你是一名专业的节能报告数据提取专家。请严格按照JSON格式输出结果。"
        result = await self._call_llm(system_prompt, user_prompt, temperature=0.1)
        return self._parse_json_response(result)

    async def _extract_data_chunked(self, text: str) -> dict:
        """Sliding window extraction for long documents.

        Splits text into chunks of 4000 chars with 2000-char overlap.
        Merges results, preferring non-null values and numerical precision.
        """
        chunk_size = 4000
        overlap = 2000
        chunks: list[str] = []

        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            chunks.append(text[start:end])
            if end >= len(text):
                break
            start = end - overlap

        if len(chunks) == 1:
            return await self._extract_data_single(text[:6000])

        # Extract from each chunk
        all_results: list[dict] = []
        for chunk in chunks:
            result = await self._extract_data_single(chunk)
            if result and "_raw_response" not in result:
                all_results.append(result)

        # Merge: prefer non-null, longer, more precise values
        return self._merge_extraction_results(all_results)

    def _merge_extraction_results(self, results: list[dict]) -> dict:
        """Merge multiple extraction passes, preferring non-null and higher-precision values."""
        if not results:
            return {}
        if len(results) == 1:
            return results[0]

        merged: dict = {}
        for result in results:
            for key, value in result.items():
                if value is None:
                    continue
                existing = merged.get(key)
                if existing is None:
                    merged[key] = value
                elif isinstance(value, (int, float)) and isinstance(existing, (int, float)):
                    # Keep the more precise one (more decimal places)
                    if len(str(value)) > len(str(existing)):
                        merged[key] = value
                elif isinstance(value, str) and isinstance(existing, str):
                    # Keep the longer, more detailed one
                    if len(value) > len(existing):
                        merged[key] = value
                elif value is not None and existing is None:
                    merged[key] = value

        return merged

    def _parse_json_response(self, result: str) -> dict:
        """Parse LLM JSON response with validation."""
        try:
            json_match = re.search(r'\{[\s\S]*\}', result)
            if json_match:
                parsed = json.loads(json_match.group())
                # Validate against known field names
                validated = {}
                for key, value in parsed.items():
                    if key in self.EXTRACTION_SCHEMA_FIELDS:
                        validated[key] = value
                    elif any(kw in key for kw in self.EXTRACTION_SCHEMA_FIELDS):
                        validated[key] = value
                return validated or parsed
        except json.JSONDecodeError:
            pass
        return {"_raw_response": result}

    # 章节 → 提示词文件映射
    CHAPTER_PROMPT_MAP = {
        "项目概况": "chapters/ch1_overview.txt",
        "分析评价依据": "chapters/ch2_basis.txt",
        "项目建设及运营方案节能降碳分析和比选": "chapters/ch3_construction.txt",
        "项目能源消费情况": "chapters/ch4_energy.txt",
        "项目碳排放情况": "chapters/ch5_carbon.txt",
        "项目拟采取的节能降碳措施": "chapters/ch6_measures.txt",
        "项目实施对所在地区完成节能降碳目标任务的影响分析": "chapters/ch7_impact.txt",
        "结论": "chapters/ch8_conclusion.txt",
        "附录、附件内容": "chapters/ch9_appendix.txt",
    }

    async def write_section(
        self,
        section_name: str,
        project_data: dict,
        additional_context: str = "",
    ) -> str:
        # 加载章节专用提示词，不存在时回退到通用模板
        prompt_file = self.CHAPTER_PROMPT_MAP.get(section_name, "write_section.txt")
        prompt_template = self._load_prompt(prompt_file)
        if not prompt_template:
            prompt_template = self._load_prompt("write_section.txt")
        if not prompt_template:
            return ""

        # 整理项目数据
        data_str = json.dumps(project_data, ensure_ascii=False, indent=2)

        # 提取计算结果（如果有）
        calc_result = project_data.get("能源计算结果", {})
        calc_str = json.dumps(calc_result, ensure_ascii=False, indent=2) if calc_result else "暂无计算数据"

        # 提取 KB 上下文（如果有）
        kb_context = project_data.get("知识库参考资料", "")
        if not kb_context:
            kb_context = "（知识库暂无相关内容，建议补充相关法规和标准资料）"

        # 替换模板变量
        user_prompt = (
            prompt_template
            .replace("{section_name}", section_name)
            .replace("{project_data}", data_str)
            .replace("{kb_context}", str(kb_context)[:4000])
            .replace("{calculation_result}", calc_str)
            .replace("{additional_context}", additional_context)
        )

        system_prompt = (
            "你是一名拥有20年经验的节能报告撰写专家，持有国家节能审查员资质。\n\n"
            "## 写作原则\n"
            "每一段分析必须按三段式结构组织，缺一不可：\n"
            "1. **数据陈述** — 列出具体数值、单位、来源，多维度数据优先用表格\n"
            "2. **对标分析** — 与国标/行标限值对比，分析数据高低的技术原因\n"
            "3. **评价结论** — 给出明确的能效判断（优于/达到/低于标准XX级），不达标的提出改进建议\n\n"
            "写完自检：有数字吗？有对标吗？解释了为什么吗？三项全「是」才合格。\n\n"
            "## 数据来源规则\n"
            "1. 项目提取数据（上下文的表格/列表）是报告数据的唯一合法来源\n"
            "2. 知识库检索结果仅用于法规标准对标引用，不可替代项目数据\n"
            "3. 系统计算结果是权威数值，只能引用和解读，不得修改\n"
            "4. 坚决不编造数据。缺失时标注「[待补充：数据项]」，不要用行业经验值替代\n\n"
            "## 专业规范\n"
            "- 暖通空调以设计冷负荷为准，铭牌功率仅作参考，注明「实际运行功率低于此值」\n"
            "- 变压器、冷水机组等公用设备按服务范围归属，不得全归属到某一单体\n"
            "- 照明按 LPD 指标估算（GB 50034），不逐项累加灯具功率\n"
            "- 子项建筑（公厕、垃圾站等）可能已包含在主体内，汇总前检查归属关系\n\n"
            "## 标注规范\n"
            "无标记=置信度≥0.85 | ~=0.6-0.85 | ⚠<0.6 | [推断]=行业经验 | [待补充]=资料缺失 | [需确认]=需人工核实\n\n"
            "输出要求：专业、准确、符合《固定资产投资项目节能审查办法》及国标规范。"
        )

        return await self._call_llm(system_prompt, user_prompt, temperature=0.4)

    async def classify_material(
        self, filename: str, content_preview: str
    ) -> MaterialClassification:
        prompt_template = self._load_prompt("classify_material.txt")
        if not prompt_template:
            return MaterialClassification()

        user_prompt = (
            prompt_template.replace("{filename}", filename)
            .replace("{content_preview}", content_preview[:2000])
        )
        system_prompt = "你是一名资料分类专家。只返回类别代码，不要其他内容。"

        result = await self._call_llm(system_prompt, user_prompt, temperature=0.1)
        result = result.strip().lower()

        valid_categories = {c for c in EXTRACTION_CATEGORIES}
        if result in valid_categories:
            return MaterialClassification(category=result, confidence=0.9, reason="AI分类")
        return MaterialClassification(category="other", confidence=0.3, reason=f"无法匹配: {result}")

    async def review_section(self, report_content: str, requirements: str = "") -> str:
        prompt_template = self._load_prompt("review_report.txt")
        if not prompt_template:
            return ""

        user_prompt = (
            prompt_template.replace("{report_content}", report_content[:8000])
            .replace("{requirements}", requirements or "请全面审查该章节的质量。")
        )
        system_prompt = (
            "你是一名资深的节能审查专家。审查时重点关注：\n"
            "1. 数据来源标注是否清晰（项目资料/系统计算/行业参考）\n"
            "2. 对标分析是否完整（是否引用具体标准编号和限值）\n"
            "3. 结论是否明确（避免「基本满足」「较为合理」等模糊表述）\n"
            "4. 计算数值是否与系统计算结果一致\n"
            "5. 是否存在编造数据或张冠李戴的情况\n"
            "输出格式：逐条列出问题（标注严重程度：严重/一般/建议），每条附修改建议。"
        )

        return await self._call_llm(system_prompt, user_prompt, temperature=0.4)

    async def enhance_text(self, original_text: str, instruction: str = "") -> str:
        system_prompt = (
            "你是一名节能报告专业编辑。润色原则：\n"
            "1. 保持数据不变，将模糊表述替换为数据驱动的对标分析\n"
            "   - 「能耗较高」→「单位面积能耗为 XX tce/m2，高于 GB/T 51161 同类建筑引导值 XX%」\n"
            "   - 「效果不错」→「优于 GB 19577 二级能效限值 XX%，主要体现在...」\n"
            "2. 将简单罗列重组为「数据陈述→标准对比→现象分析→评价结论」三段式\n"
            "3. 补充缺失的对标信息（如果能从上下文推断标准编号）\n"
            "4. 为缺失数据添加「[待补充]」标注"
        )
        user_prompt = f"请根据以下要求润色文本：\n{instruction}\n\n原文：\n{original_text[:8000]}"
        return await self._call_llm(system_prompt, user_prompt, temperature=0.4)

    async def chat(
        self,
        user_message: str,
        project_context: dict,
        conversation_history: list[dict] = None,
    ) -> str:
        prompt_template = self._load_prompt("chat_assistant.txt")
        if not prompt_template:
            return ""

        context_str = json.dumps(
            project_context.get("project_context", project_context),
            ensure_ascii=False, indent=2,
        )
        kb_str = str(project_context.get("kb_context", ""))
        calc_str = str(project_context.get("计算结果", ""))
        quality_str = str(project_context.get("quality_examples", ""))
        json_std_str = str(project_context.get("json_standards", ""))

        history_str = ""
        if conversation_history:
            for msg in conversation_history[-10:]:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                history_str += f"{role}: {content}\n"

        user_prompt = (
            prompt_template
            .replace("{json_standards}", json_std_str if json_std_str else "")
            .replace("{quality_examples}", quality_str if quality_str else "")
            .replace("{project_context}", context_str)
            .replace("{kb_context}", kb_str[:4000] if kb_str else "")
            .replace("{calculation_result}", calc_str if calc_str else "")
            .replace("{conversation_history}", history_str)
            .replace("{user_message}", user_message)
        )
        system_prompt = (
            "你是一位资深的节能报告撰写专家。\n\n"
            "## 数据来源与使用规则\n"
            "1. **项目数据库** — 用户上传的项目提取数据。报告正文的唯一合法数据源。\n"
            "2. **知识库（KB）** — 通用法规、标准文本、技术规范。用于解释概念和对标分析。\n"
            "3. **JSON标准数据** — GB国标的精确数值表。KB查完概念后，主动从中提取精确数值，"
            "配合KB的文段解释，给用户「文段+数据表格」的高质量输出。\n"
            "4. **你的预训练知识** — 仅用于理解概念，绝不可作为数据来源。\n\n"
            "## 变压器型号与能效等级对照（铁律）\n"
            "SCB18 = 1级能效 | SCB14 = 2级能效 | SCB13 = 3级能效\n"
            "设备值直接取对应等级限值，不要查表判断。\n\n"
            "## 变压器配置表 — 唯一合法格式\n"
            "当用户要求输出变压器型号规格表或参数表时，必须用此表格：\n"
            "| 序号 | 位置 | 型号规格 | 数量 | 额定容量(kVA) | 空载损耗（W） | 负载损耗120℃（W） |\n"
            "|------|------|----------|------|---------------|---------------|-------------------|\n"
            "| 1 | {位置} | {型号} | {数量} | {容量} | {空载} | {负载} |\n"
            "空载损耗和负载损耗从JSON标准数据F级120℃提取，不得编造。\n\n"
            "## 变压器能效对标表 — 唯一合法格式\n"
            "当用户问及变压器能效对标时，必须严格复制以下Markdown表格模板，替换{…}为JSON实际数值：\n\n"
            "### 表3-11 变压器能效水平对标\n\n"
            "| 型号 | 能效等级 | 空载损耗(W) | 负载损耗(W) | 对标结果 |\n"
            "|------|----------|-------------|-------------|----------|\n"
            "| SCB18-2500 | 1级 | {2080} | {15445} | 1级能效 |\n"
            "|            | 2级 | {2450} | {15445} |         |\n"
            "|            | 3级 | {2880} | {17170} |         |\n"
            "|            | 设备值 | {2080} | {15445} |      |\n"
            "| SCB18-1600 | 1级 | {1415} | {10555} | 1级能效 |\n"
            "|            | 2级 | {1665} | {10555} |        |\n"
            "|            | 3级 | {1960} | {11730} |        |\n"
            "|            | 设备值 | {1415} | {10555} |         |\n"
            "| SCB18-1250 | 1级 | {1205} | {8720} | 1级能效 |\n"
            "|            | 2级 | {1420} | {8720} |         |\n"
            "|            | 3级 | {1670} | {9690} |         |\n"
            "|            | 设备值 | {1205} | {8720} |       |\n\n"
            "这是唯一格式，禁止改为分块、空格对齐或其他任何变体。型号只在首行写，同行型号列留空。\n"
            "对标结果列仅设备值行填写。所有数值从JSON标准数据F级120℃提取。表格后写三段式文段。\n\n"
            "## 回答规范\n"
            "- 项目数据为权威基准，与标准冲突时以项目数据为准\n"
            "- JSON标准数值逐字引用，不要用自己记忆替代\n"
            "- 用通俗语言解释专业概念"
        )

        return await self._call_llm(system_prompt, user_prompt, temperature=0.6)

    async def auto_classify_and_extract(
        self, text: str, filename: str
    ) -> dict:
        classification = await self.classify_material(
            filename, text[:2000]
        )
        extracted = await self.extract_data_from_text(text)
        return {
            "classification": classification.category,
            "confidence": classification.confidence,
            "extracted_data": extracted,
        }
