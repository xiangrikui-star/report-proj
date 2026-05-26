---
name: energy-report-system
description: 节能报告智能化系统设计纲要 — 架构、硬规定、Agent调度、PE工程、开发规范
---

# 节能报告智能化系统 — 设计纲要

## 一、系统初心

帮助报告攥写人员完成两件事：
1. **文章输出便捷化** — AI 辅助撰写，但内容必须依托知识库，绝不无中生有
2. **数据制作便捷化** — 能耗计算、碳排放计算等由代码完成，杜绝 LLM 幻觉

## 二、两条硬规定（不可妥协）

### 规定 1：报告输出依托知识库

```
报告内容 = 知识库检索结果 + 项目提取数据 + AI 整合叙述
```

- 撰写任何报告章节前，**必须先查询知识库**获取相关法规、标准、规范、案例
- 知识库缺乏相关内容时，**阻断生成流程**，返回缺失提醒，引导用户补充
- AI 仅负责"整合叙述"，即把 KB 资料和项目数据组织成通顺的报告文本
- **绝不**让 LLM 凭训练记忆编造法规条文、标准编号、计算公式

### 规定 2：计算数据必经代码

```
能耗数值 = CalculationEngine(提取数据)
```

- 所有折标煤、碳排放、单位能耗等数值由 `calculation_engine.py` 生成
- LLM 在写入能耗分析章节时，**只能引用**计算结果，**不得自行计算或修改**
- 生成的报告末尾标注"以上数值由计算引擎生成，未经 AI 修改"

## 三、架构总览

```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│  Vue 3 前端  │───▶│  FastAPI     │───▶│  SQLite      │
│  Element Plus│    │  后端        │    │  + ChromaDB  │
└─────────────┘    └──────┬──────┘    └─────────────┘
                          │
              ┌───────────┼───────────┐
              ▼           ▼           ▼
        ┌──────────┐ ┌────────┐ ┌──────────┐
        │ Agent    │ │ 计算   │ │ AI 服务  │
        │ 调度框架  │ │ 引擎   │ │ DeepSeek │
        └──────────┘ └────────┘ └──────────┘
              │
     ┌────────┼────────┐
     ▼        ▼        ▼
  KB检索   数据提取  报告生成
```

## 四、Agent 调度框架 (`backend/app/services/agent.py`)

### 核心概念

| 组件 | 职责 |
|------|------|
| `Tool` | 可注册的执行单元，含名称、描述、处理器、是否硬规定 |
| `ToolRegistry` | 工具注册中心，按类别管理（kb/calc/ai/io） |
| `AgentStep` | 执行计划中的一个步骤 |
| `AgentPlan` | 任务类型的完整步骤序列 |
| `PlanBuilder` | 按 task_type 构建执行计划 |
| `AgentExecutor` | 逐步执行，每步校验，硬规定缺失则阻断 |
| `ExecutionResult` | 执行结果，含 `kb_missing_alerts` |

### 执行流程

```
请求 → PlanBuilder.build(task_type) → AgentPlan
     → AgentExecutor.execute(plan)
     → 每步：执行 → 校验 → KB缺失? → 阻断/告警 → 继续
     → ExecutionResult
```

### KB 缺失阻断逻辑

```
check_kb_coverage 步骤:
  ├── 对每个章节查 KB
  ├── 全部覆盖 → 继续
  └── 有章节缺失 → StepStatus.KB_MISSING
       ├── 硬规定工具 → 阻断流程，后续步骤标记 SKIPPED
       └── 返回 ExecutionResult.final_output = {
             "status": "kb_missing",
             "alerts": [{"step": "...", "suggested_topics": [...], "message": "..."}]
           }
```

### 任务 → 步骤编排

| 任务类型 | 步骤序列 |
|---------|----------|
| `generate_report` | kb_search → check_kb_coverage → calculate_energy → ai_write_section_with_kb × N |
| `write_section` | kb_search → check_kb_coverage → calculate_energy → ai_write_section_with_kb |
| `extract_material` | parse_file → ai_extract_data → classify_data |
| `review_report_content` | kb_search → ai_review_section |
| `answer_question` | kb_search → kb_project_search → ai_chat_with_kb |

## 五、提示词工程（PE）

### 设计原则

- **模板文件与系统角色分离**：模板（`prompts/*.txt`）管任务格式，系统提示词管人设
- **占位符替换**：`{section_name}`, `{project_data}`, `{text}` 等
- **温度分层**：确定性任务 0.1（提取/分类），创造性任务 0.4-0.6（撰写/对话）
- **输出约束**：提取任务要求纯 JSON，分类任务要求仅返回类别代码

### 模板清单

| 模板文件 | 用途 | 注入变量 |
|----------|------|----------|
| `extract_data.txt` | 数据提取 | `{text}` |
| `write_section.txt` | 章节撰写 | `{section_name}`, `{section_requirements}`, `{project_data}` |
| `classify_material.txt` | 资料分类 | `{filename}`, `{content_preview}` |
| `review_report.txt` | 报告审查 | `{report_content}`, `{requirements}` |
| `chat_assistant.txt` | 对话助手 | `{project_context}`, `{conversation_history}`, `{user_message}` |

### PE 维护要点

- 模板需随法规更新而更新（如节能审查办法修订时更新写作规范引用）
- 分类模板需随新资料类型出现而扩展
- 提取模板需根据项目行业类型（啤酒/建筑/制造）做特化版本
- 系统提示词中的人员角色设定影响输出风格，需定期评估

## 六、RAG 增强系统

### 增强架构（5 项补齐）

```
检索层                           评估层                      生成层
┌────────────────┐           ┌──────────────┐          ┌──────────────┐
│ HybridSearch    │           │ RAGAS Metrics │          │ Citation     │
│ BM25 + Vector  │──Rerank──▶│ Faithfulness  │──注入──▶│ [1][2] 引用  │
│   RRF融合       │           │ Context Prec. │          │ 来源验证      │
└────────────────┘           │ Context Rec.  │          └──────────────┘
                             │ Relevancy     │
┌────────────────┐           │ Overall Score │
│ Quality        │           └──────────────┘
│ confidence lvl │
│ score threshold│
│ is_sufficient  │
└────────────────┘
```

### 1. Hybrid Search（BM25 + 向量）

| 组件 | 实现 |
|------|------|
| BM25 索引 | `rank_bm25.BM25Okapi`，中文 2-gram 分词 |
| 向量检索 | ChromaDB `similarity_search`, BGE-small-zh-v1.5 |
| 融合算法 | Reciprocal Rank Fusion (RRF), 向量权重 0.6 / BM25 权重 0.4 |
| 去重策略 | `source+content[:60]` 键去重 |

### 2. Rerank（精排）

| 优先级 | 方法 | 说明 |
|--------|------|------|
| 优先 | CrossEncoder (`bge-reranker-base`) | 精确语义重排序 |
| Fallback | Embedding 余弦相似度 | 原始分 ×0.6 + 精排分 ×0.4 |

### 3. CitationTracker（来源引用）

- 每个检索结果分配 `citation_id` [1][2]...
- `format_context_with_citations()` 生成带编号的 KB 上下文
- AI prompt 注入引用指令："请在撰写内容中用 [1][2] 标注信息来源"
- `validate_citations()` 验证生成内容中的引用是否有效

### 4. RetrievalQuality（检索质量量化）

不再使用"找到/未找到"二元判断，改为三级评分：

| 置信度 | 条件 | 含义 |
|--------|------|------|
| `high` | max_score ≥ 0.7 且 above_threshold ≥ 3 | 检索充分 |
| `medium` | max_score ≥ 0.3 且 above_threshold ≥ 1 | 检索一般 |
| `low` | 不满足以上 | 检索不足，需补充 KB |

输出字段：`avg_score`, `max_score`, `min_score`, `above_threshold`, `below_threshold`, `threshold`, `is_sufficient`

### 5. RAGAS 评估指标

| 指标 | 含义 | 计算方式 |
|------|------|----------|
| **Faithfulness** | 生成内容是否被上下文支持 | 逐句检查与 context 的文本重叠度 ≥15% |
| **Context Precision** | 检索结果与参考答案的相关性 | relevant_contexts / total_contexts |
| **Context Recall** | 参考答案的关键信息是否被覆盖 | covered_key_phrases / total_key_phrases |
| **Context Relevancy** | 检索结果与 query 的主题相关度 | BM25 token overlap |
| **Answer Relevancy** | 生成答案与 query 的相关度 | query_terms ∩ answer_terms / query_terms |

综合得分加权：Faithfulness(0.25) + ContextPrec(0.15) + ContextRec(0.15) + ContextRel(0.20) + AnswerRel(0.25)

### RAGAS 基准测试结果（6 份种子文档，5 个测试用例）

```
Faithfulness         [###################################-----] 88.33% GOOD
Context Precision    [########################################] 100.00% GOOD
Context Recall       [####################--------------------] 51.79% OK
Context Relevancy    [########################################] 100.00% GOOD
Answer Relevancy     [#################################-------] 83.75% GOOD

Overall Score        85.79% — RAG Health: GOOD
```

> Context Recall 仅 51.79% 因为种子文档仅 6 份。随着 KB 内容增长此项会自然提升。

## 七、CRAG（Corrective RAG）设计分析

### 什么是 CRAG

CRAG = 检索后评估 → 分类（正确/模糊/错误）→ 纠正动作。核心思想：**不盲信检索结果，检测到低质量时自动纠正**。

```
标准 RAG:  Query → Retrieve → Generate
CRAG:      Query → Retrieve → Evaluate → [Correct / Refine / Fallback] → Generate
```

### 当前系统的 CRAG 就绪度

| CRAG 阶段 | 当前状态 | 就绪度 |
|-----------|----------|--------|
| **Retrieve** | HybridSearch + Rerank | ✅ 完成 |
| **Evaluate** | `RetrievalQuality` (confidence_level, is_sufficient) | ✅ 完成 |
| **Correct** | 缺失章节建议列表 (`suggested_topics`) | ⚠️ 仅建议，未自动纠正 |
| **Refine** | 无查询改写 | ❌ 缺失 |
| **Fallback** | `_build_fallback_section()` (从提取数据拼装) | ✅ 有退化路径 |
| **Web Search** | 无 | ❌ 不计划添加（领域特殊性） |

### CRAG 三级纠正策略设计

```
检索结果 → RetrievalQuality.evaluate()
  │
  ├── confidence = "high" (max_score ≥ 0.7, n≥3)
  │     → 直接生成，注入 KB 上下文 + 引用编号
  │
  ├── confidence = "medium" (max_score ≥ 0.3, n≥1)
  │     → 1. 查询改写(Query Rewriting): 用同义词扩展重搜
  │     → 2. 合并两次检索结果去重后生成
  │     → 3. 标注"部分内容来自知识库，建议核实"
  │
  └── confidence = "low" (检索不足)
        → 1. 扩展搜索: 通用KB → 项目KB → 提取数据
        → 2. 仍然不足 → 触发 kb_missing 阻断
        → 3. Fallback: 用提取数据 + 标记"待补充"
```

### 适合本系统的纠正动作

| 动作 | 适用场景 | 实现优先级 |
|------|----------|------------|
| **Query Rewriting** | medium 置信度时扩展命中 | ✅ 已实现 |
| **Multi-KB Fallback** | 通用 KB 无结果时查项目 KB | 🟡 中（已在 Agent plan 中） |
| **Data-Driven Fallback** | KB 完全缺失时用提取数据 | ✅ 已实现 |
| **KB Supplement Prompt** | 阻断时生成明确的补充建议 | ✅ 已实现 |
| **Web Search** | 通用知识补充 | ❌ 不适合（法规必须权威来源） |

### CRAG 实现详情

#### QueryRewriter — 领域同义词改写

基于 `DOMAIN_SYNONYMS`（14 个节能核心概念 × 3-4 同义表述）：

```
输入: "建筑体形系数节能要求"
改写: ["建筑体型系数节能设计要求", "建筑物外形系数节能措施要求",
       "建筑体形系数节能技术要求"]
```

无 LLM 依赖，纯规则匹配 + 关键词替换，延迟 ~0ms。

#### CRAGRetriever — 自动重搜流程

```
初次检索 → evaluate_retrieval_quality()
  │
  ├── confidence = "high"  → 直接返回
  ├── confidence = "medium" → QueryRewriter.rewrite() → 重搜 → 合并去重
  └── confidence = "low"   → 扩展搜索 → 仍不足则 kb_missing 阻断
```

合并策略：改写结果分数 ×0.80 降权，低于阈值 60% 的丢弃，content[:150] 去重。

#### ConfidenceRouter — 置信度路由

| 置信度 | 动作 | 条件 |
|--------|------|------|
| high | generate | max_score ≥ 0.7, n≥3 |
| medium + ok | generate | max_score ≥ 0.5, n≥2 |
| medium | rewrite_retry | 检索一般，触发改写 |
| low + project_kb | multi_source | 尝试项目 KB |
| low + extracted | multi_source | 退化到提取数据 |
| low (nothing) | block | 阻断，提示补充 KB |

#### CRAG 基准测试结果（20 份文档，5 个查询）

```
                Before     After     Delta
Context Recall   46.5%  →  49.6%   +3.1%
Overall Score    89.3%  →  87.4%   -1.9%
```

改写命中案例：Case 1 ("节能审查依据哪些法律法规") Recall 从 7.7% → 23.1%（+15.4%），改写 query 命中了原 query 未覆盖的变体文档。5/5 用例均触发 CRAG 改写。Overall Score 微降 1.9% 是因为改写引入了部分低相关噪声，可通过提高合并阈值调节。

#### Query Rewriter 维护

维护人员扩充知识库时，同步更新 `DOMAIN_SYNONYMS` 表。规则：
- 每个领域概念保留 3-4 个常见同义表述
- 新增行业（如光伏、数据中心）需新增对应术语映射
- 避免过于宽泛的同义词（如"设备"→"设施"可能引入噪声）

## 八、开发规范

### 后端

- Python 3.11+ / FastAPI / SQLAlchemy 2.0 异步 / SQLite + ChromaDB
- 所有数据库操作需通过 `get_db` 依赖注入 Session
- 新增模型后删除 `data/energy_report.db` 重建（开发阶段）
- 新增 Python 依赖需同步更新 `requirements.txt`

### 前端

- Vue 3 + Element Plus + Pinia + Vue Router
- API 调用统一通过 `src/api/index.js` 封装
- 状态管理通过 `src/stores/` 下的 Pinia store

### 计算引擎维护

- 折标系数维护在 `utils/constants.py` 的 `DEFAULT_ENERGY_COEFFICIENTS`
- 碳排放因子维护在 `CARBON_EMISSION_FACTORS`
- 新增能源品种：在常量字典 + `CalculationEngine.calculate_total()` 各添加对应条目
- 系数变更依据：GB/T 2589 及各省市最新碳排放因子

### 知识库维护

- 维护人员需定期：
  1. 录入新法规/标准全文或摘要
  2. 录入优质报告案例（脱敏后）
  3. 检查 KB 覆盖度报告，补充缺失领域
  4. 定期重建索引以清理碎片
- 用户上传资料后可通过项目 KB 索引功能建立项目专属向量库

## 九、系统边界

- **不处理**：图片、视频、音频等多模态内容
- **不支持**：实时协作编辑
- **不内置**：用户权限/认证系统（后续可加）
- **不做**：LLM 直出最终版本报告（必须经代码组装+KB验证）

## 十、关键文件索引

| 文件 | 用途 |
|------|------|
| `backend/app/services/agent.py` | Agent 调度框架 |
| `backend/app/services/report_generator.py` | 报告生成器 |
| `backend/app/services/calculation_engine.py` | 计算引擎（硬规定） |
| `backend/app/services/ai_service.py` | AI 服务封装 |
| `backend/app/services/knowledge_base.py` | 双向量库 RAG |
| `backend/app/services/template_engine.py` | DOCX 模板渲染 |
| `backend/app/utils/constants.py` | 系数常量/分类/章节定义 |
| `backend/prompts/*.txt` | PE 提示词模板 |
| `backend/app/routers/ai_writer.py` | AI 相关 API |
| `backend/app/routers/reports.py` | 报告生成 API |
| `backend/app/routers/knowledge_base.py` | 知识库 API |
| `frontend/src/api/index.js` | 前端 API 封装 |
| `backend/app/services/rag_enhanced.py` | 增强 RAG + CRAG（Hybrid+RRF+Rerank+Citation+Quality+CRAGRetriever+QueryRewriter） |
| `backend/tests/evaluate_ragas.py` | RAGAS 5项指标 + CRAG Before/After 对比评估 |
| `backend/tests/test_agent_full_path.py` | Agent 全路径 11 步集成测试 |
| `frontend/src/api/index.js` | 前端 API 封装 |
| `frontend/src/views/AIAssistant.vue` | AI 写作助手页面 |
