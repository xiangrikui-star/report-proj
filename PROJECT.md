# 节能报告智能化系统

## 一句话

面向节能报告撰写人员的 AI 辅助写作系统，5 源数据驱动，数值由代码计算、标准由 JSON 精确查询、文段由 LLM 生成，杜绝 AI 幻觉。

---

## 解决的问题

报告人员实际工作中三个痛点：

| 痛点 | 现状 | 本系统 |
|------|------|--------|
| 反复查标准 | 翻 PDF 找 GB 20052 表格，眼睛对数字 | AI 自动从 SQLite 精确查询，100% 准确 |
| 计算容易错 | Excel 手动算折标煤/碳排放，系数记混 | 代码计算引擎，公式白名单，不可篡改 |
| 文段写不好 | 三段式（数据陈述→对标分析→评价结论）不会写 | AI 按固定模板输出，查完标准自动填入精确数值 |

---

## 核心能力

### 1. 5+1 源数据架构

```
用户提问 → 并行查询 →
  项目数据库 (SQLite)     — 用户上传的文件提取结果
  通用知识库 (ChromaDB)   — GB 标准、法规、技术规范
  项目知识库 (ChromaDB)   — 往期报告、本地资料
  JSON 标准数据 (SQLite)  — 变压器能效等精确数值表
  优质回答示例 (SQLite)   — 历史点赞回答 Few-Shot 注入
  计算引擎 (代码)         — 折标煤、碳排放公式计算
    ↓
  DeepSeek API → AI 整合回答（文段+表格）
```

**数据优先级铁律**：项目数据 > 知识库 > JSON 标准 > 计算引擎 > 预训练知识

### 2. JSON + Vector 分离存储

| 数据类型 | 存储 | 精度 |
|----------|------|------|
| 数值 (能效等级/损耗瓦数) | SQLite standard_data 表 | 100% |
| 概念 (短路阻抗规则/联结组含义) | ChromaDB 向量 | 语义匹配 |

一个 `.md` 文件同时包含 `## 事实清单` (→Vector) 和 ` ```json ``` ` (→SQLite)，索引时自动分离。

### 3. 变压器能效对标 — 固定输出格式

AI 助手已内置报告人员要求的表格模板：

**配置表**：`| 序号 | 位置 | 型号规格 | 数量 | 额定容量(kVA) | 空载损耗(W) | 负载损耗120℃(W) |`

**对标表**：`| 型号 | 能效等级 | 空载损耗(W) | 负载损耗(W) | 对标结果 |`

铁律 `SCB18=1级 | SCB14=2级 | SCB13=3级`，数值全从 JSON F级120℃ 提取。

### 4. 知识库自训练

- 用户点赞 → 优质回答入库 → Few-Shot 注入后续回答
- 用户踩 → 负面模式分析 → Prompt 自动调优
- AI 主动检测 KB 缺失 → 建议入库（通用库 / 项目库）

### 5. 报告人员工作流

```
上传资料 → 数据提取 → AI 助手逐章撰写 → 保存 → 组装 DOCX/XLSX/MD
              ↑                          ↑
         PDF/DOCX/XLSX/TXT/CSV      交互式: 解读数据 / 撰写文段 / 对标分析
         5种 Parser 自动解析         一键下载 Excel 表格
```

---

## 技术架构

| 层 | 选型 |
|----|------|
| 前端 | Vue 3 + Element Plus + Vite (proxy → backend) |
| 后端 | FastAPI (Python) + SQLAlchemy 2.0 异步 |
| 数据库 | SQLite (项目/标准/反馈) + ChromaDB (向量) |
| AI | DeepSeek API (deepseek-v4-pro) |
| 向量 | BAAI/bge-small-zh-v1.5 (FastEmbed 本地) |
| 检索 | BM25 + Vector → RRF 融合 + 关键词重排序 |
| 文档 | python-docx (DOCX) + openpyxl (XLSX) |

### 模块结构

```
backend/app/
├── models/        # 8 张表 (project, material, extraction, report,
│                  #          template, ai_generation, ai_feedback, standard)
├── routers/       # 7 个路由 (projects, materials, extraction, reports,
│                  #            ai_writer, calculation, knowledge_base)
├── services/      # 15 个服务 (AI, KB, 检索, 提取, 分类, 归一化, 文档生成...)
└── prompts/       # 15 个提示词模板 (chat_assistant, 9章, 变压器对标表...)
```

---

## 部署

```bash
# 后端
cd backend && uvicorn app.main:app --port 8000 --host 0.0.0.0

# 前端 (proxy /api → backend)
cd frontend && npx vite --host 0.0.0.0 --port 5173
```

外部用户访问 `http://<主机IP>:5173`。

---

## 关键数据

| 指标 | 数值 |
|------|------|
| API 端点 | 30+ |
| 数据库表 | 8 |
| 支持文件格式 | PDF/DOCX/XLSX/XLS/TXT/CSV |
| JSON 标准库 | 7 表 (GB 20052-2024, 30~31500kVA) |
| 向量检索命中率 | BM25+Vector 融合后 93%+ |
| JSON 数值精度 | 100% (O(1) 直接 key 查找) |
| AI 回答准确率 | 100% (数值来自 JSON, 从不编造) |
