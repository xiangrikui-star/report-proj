# 节能报告智能化系统 — 系统架构

## 一、系统定位与业务目标

帮助节能报告撰写人员完成交互式撰写：
1. **文章输出便捷化** — AI 辅助撰写，内容依托 5+1 个数据源
2. **数据制作便捷化** — 能耗计算/碳排放由代码完成，标准数值由JSON精确查询

**工作模式**：AI 助手交互式辅助，人控流程，多源数据驱动。

---

## 二、技术栈

| 层 | 技术 |
|----|------|
| 前端 | Vue 3 + Element Plus + Pinia + Vue Router (Vite, proxy→backend) |
| 后端 | FastAPI + SQLAlchemy 2.0 异步 |
| 数据库 | SQLite (标准数据+项目数据) + ChromaDB (双向量库) |
| AI | DeepSeek API (deepseek-v4-pro) |
| 向量模型 | BAAI/bge-small-zh-v1.5 (FastEmbed) |
| 混合检索 | BM25 + Vector → RRF 融合 + 关键词重排序 |
| 文档生成 | python-docx + openpyxl |
| 标准存储 | SQLite standard_data 表 (JSON → 内存缓存) |

---

## 三、AI 助手数据架构（5+1 源）

```
POST /api/v1/ai/chat (或 /chat/stream)
  │
  ├─[1] 项目数据库 (SQLite)           → project_context (最高优先级)
  ├─[2] 通用知识库 (ChromaDB Hybrid)  → kb_context
  ├─[3] 项目知识库 (ChromaDB)         → project_kb_text
  ├─[4] JSON标准数据 (SQLite→内存)    → json_std_text (100%精确)
  ├─[5] 优质回答示例 (AIFeedback)     → quality_examples
  └─[6] 计算引擎 (代码)               → calc_result_text (代码权威)
```

### 数据优先级（铁律）

| 优先级 | 数据源 | 存储 | 何时使用 |
|--------|--------|------|---------|
| **1** | 项目数据库 | SQLite | 始终优先，报告唯一合法数据源 |
| **2** | 知识库 (KB) | ChromaDB | 通用法规、标准文本、概念解释 |
| **3** | JSON 标准数据 | SQLite standard_data | KB查完概念后主动提取精确数值 |
| **4** | 计算引擎 | 代码 | 折标煤/碳排放/公式计算 |
| **5** | 预训练知识 | — | 仅理解概念，绝不作数据来源 |

### 检索触发规则

- 查询含 `kVA/SCB/变压器能效` → 自动 JSON 精确查询 + KB 概念检索
- 查询含 `折标煤/tce/碳排放/万kWh` → 自动计算引擎
- 项目数据与标准冲突 → 以项目数据为准

---

## 四、JSON + Vector 分离存储

### 存储位置

| 数据类型 | 存储 | 查询方式 |
|----------|------|---------|
| 数值/表格 (JSON) | SQLite `standard_data` 表 | 精确 key 查找 O(1) |
| 概念/规则 (Vector) | ChromaDB `general_energy` | Hybrid (BM25+Vector) |

### 数据流

```
index_text() → _preprocess_text()
  ├─ 剥离 ```json 块 → _json_cache[source] + SQLite standard_data
  └─ 保留 ## 事实清单 → ChromaDB 向量索引

服务重启 → _load_json_cache() → SELECT standard_data → 恢复内存
```

### lookup_json 容量提取

支持格式：`2000kVA`、`SCB18-2500`、`容量2500`、`额定3150kVA`

### JSON 标准文件示例

```markdown
# 标题
## 事实清单（→ Vector）
- 类型前缀 事实1
- 类型前缀 事实2

## JSON数据表（→ SQLite + 内存）
```json
{"standard_id":"GB 20052-2024","容量表":{"2000kVA":{...}}}
```
```

---

## 五、系统提示词铁律

### 变压器型号与能效等级
```
SCB18 = 1级能效 | SCB14 = 2级能效 | SCB13 = 3级能效
```

### 变压器输出格式（两个表）

**表1 — 配置表**：
`| 序号 | 位置 | 型号规格 | 数量 | 额定容量(kVA) | 空载损耗（W） | 负载损耗120℃（W） |`

**表2 — 能效对标表**：
`| 型号 | 能效等级 | 空载损耗(W) | 负载损耗(W) | 对标结果 |`
表格后写三段式文段（数据陈述→对标分析→评价结论）

### 数值规则
- 所有数值从 JSON 标准数据 F级120℃ 提取
- 设备值 = 对应能效等级的限值
- 型号只在首行写，同行留空，容量间空行

---

## 六、自训练系统

```
用户点赞/踩 → AIFeedback 表 →
  1. Few-Shot 注入: 按标签检索 Top-3 点赞回答
  2. Prompt 调优: GET /api/v1/ai/prompt-tuning
  3. 质量评分: quality_score 排序
```

---

## 七、KB Enrichment & 会话上传

| 端点 | 说明 |
|------|------|
| `POST /api/v1/ai/index-to-kb` | AI主动建议入库 |
| `POST /api/v1/ai/upload-chat-file` | 会话内文件上传(confidence=1.0) |
| `POST /api/v1/ai/export-excel` | Markdown表格导出Excel |

---

## 八、关键 API

| 端点 | 说明 |
|------|------|
| `POST /api/v1/ai/chat` | 5+1源AI核心 |
| `POST /api/v1/ai/chat/stream` | 流式SSE版本 |
| `POST /api/v1/ai/write-section` | 章节撰写 |
| `POST /api/v1/ai/feedback` | 反馈收集 |
| `POST /api/v1/ai/export-excel` | 表格导出Excel |
| `GET /api/v1/ai/quality-examples` | 优质示例 |
| `GET /api/v1/ai/prompt-tuning` | Prompt调优 |
| `POST /api/v1/ai/index-to-kb` | KB主动入库 |
| `POST /api/v1/ai/upload-chat-file` | 会话文件上传 |
| `GET /api/v1/calc/formulas` | 公式白名单 |
| `GET /api/v1/kb/general/stats` | KB统计 |

---

## 九、项目目录结构（关键文件）

```
backend/
├── app/
│   ├── models/standard.py              # 标准数据SQLite表
│   ├── routers/ai_writer.py            # 5+1源AI核心 + 流式 + Excel导出
│   ├── services/
│   │   ├── ai_service.py               # DeepSeek + 流式 + 系统提示词铁律
│   │   ├── knowledge_base.py           # Hybrid检索 + JSON缓存 + SQLite
│   │   └── rag_enhanced.py             # BM25 + RRF
├── prompts/
│   ├── chat_assistant.txt              # 5源提示词模板
│   ├── transformer_benchmark_table.md  # 变压器对标表格式规范
│   ├── kb_file_format_spec.md          # JSON+Vector文件规范
│   └── chapters/                       # ch1~ch9
├── data/
│   ├── energy_report.db                # SQLite (含standard_data表)
│   └── general_kb/                     # ChromaDB
├── frontend/
│   ├── vite.config.js                  # proxy /api → backend
│   └── src/
│       ├── api/index.js                # API + 流式fetch + Excel下载
│       └── views/AIAssistant.vue       # 固定底部输入框8行 + 下载按钮
```

---

## 十、启动

```bash
# 后端 (0.0.0.0:8000)
cd backend && python -m uvicorn app.main:app --port 8000 --host 0.0.0.0

# 前端 (0.0.0.0:5173, proxy /api → backend)
cd frontend && npx vite --host 0.0.0.0 --port 5173
```

外部用户只需访问 `http://<主机IP>:5173`，API 通过 Vite proxy 转发到后端。

### 环境变量 (backend/.env)
```
AI_BASE_URL=https://api.deepseek.com/v1
AI_API_KEY=sk-xxx
AI_MODEL=deepseek-v4-pro
DATABASE_URL=sqlite+aiosqlite:///./data/energy_report.db
DATA_DIR=./data
```

---

## 十一、系统边界

- 不处理图片/视频/音频
- 不做LLM直出完整报告
- 不做一键自动生成9章

---

## 附录：核心文件速查

| 文件 | 用途 | 重要度 |
|------|------|--------|
| `routers/ai_writer.py` | 5+1源AI + 流式 + 计算引擎 + Excel | **核心** |
| `services/ai_service.py` | DeepSeek + 流式 + 铁律提示词 | **核心** |
| `services/knowledge_base.py` | Hybrid检索 + JSON缓存(SQLite) | **核心** |
| `services/rag_enhanced.py` | BM25 + RRF + CRAG | **核心** |
| `models/standard.py` | 标准数据SQLite表 | **核心** |
| `prompts/transformer_benchmark_table.md` | 变压器对标表格式规范 | **重要** |
| `prompts/kb_file_format_spec.md` | JSON+Vector规范 | **重要** |
| `prompts/chat_assistant.txt` | 5源提示词 | **核心** |
| `frontend/vite.config.js` | proxy配置 | **重要** |
| `frontend/views/AIAssistant.vue` | AI助手前端(固定底部+下载) | **重要** |
| `utils/constants.py` | 公式白名单+分类词 | **核心** |
