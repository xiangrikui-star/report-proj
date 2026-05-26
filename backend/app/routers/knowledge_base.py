"""
知识库 API — 通用知识库 + 项目素材库
"""
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from ..config import settings
from ..services.knowledge_base import general_kb, get_project_kb
from ..services.ai_service import AIService

router = APIRouter(prefix="/api/v1/kb", tags=["knowledge_base"])
ai_service = AIService()


# ── schemas ──

class SearchRequest(BaseModel):
    query: str
    top_k: int = 8

class IndexTextRequest(BaseModel):
    text: str
    source_name: str = "manual"

class AskRequest(BaseModel):
    question: str
    top_k: int = 5
    kb_type: str = "general"  # "general" | "project_{id}"


# ── General KB ──

@router.get("/general/stats")
async def general_stats():
    return general_kb.get_stats()

@router.post("/general/search")
async def general_search(req: SearchRequest):
    results = general_kb.search(req.query, req.top_k)
    return {"query": req.query, "results": results, "count": len(results)}

@router.post("/general/index-file")
async def general_index_path(path: str = ""):
    if not path or not Path(path).exists():
        return {"error": "路径不存在"}
    result = general_kb.index_directory(Path(path))
    return result

@router.post("/general/index-text")
async def general_index_text(req: IndexTextRequest):
    chunks = general_kb.index_text(req.text, req.source_name)
    return {"chunks": chunks, "source": req.source_name}

@router.post("/general/ask")
async def general_ask(req: AskRequest):
    context = general_kb.search_context(req.question, req.top_k)
    if not context.strip():
        return {"question": req.question, "answer": "通用知识库暂无内容，请先录入。", "sources": []}
    prompt = f"根据以下知识库资料回答问题：\n\n{context}\n\n问题：{req.question}"
    answer = await ai_service._call_llm("你是节能报告专家。仅根据提供的资料回答。", prompt, temperature=0.3)
    sources = list(set(r["source"] for r in general_kb.search(req.question, req.top_k)))
    return {"question": req.question, "answer": answer, "sources": sources}

@router.post("/general/rebuild")
async def general_rebuild():
    general_kb.delete()
    return {"message": "通用知识库已清空"}


# ── Project KB ──

@router.get("/project/{project_id}/stats")
async def project_stats(project_id: int):
    kb = get_project_kb(project_id)
    return kb.get_stats()

@router.post("/project/{project_id}/search")
async def project_search(project_id: int, req: SearchRequest):
    kb = get_project_kb(project_id)
    results = kb.search(req.query, req.top_k)
    return {"query": req.query, "results": results, "count": len(results)}

@router.post("/project/{project_id}/index")
async def project_index(project_id: int):
    project_dir = settings.data_path / "projects" / str(project_id) / "资料"
    if not project_dir.exists():
        return {"error": "项目资料目录不存在", "total_files": 0}
    kb = get_project_kb(project_id)
    result = kb.index_directory(project_dir)
    return {"message": f"已索引项目 {project_id} 的资料", **result}

@router.post("/project/{project_id}/ask")
async def project_ask(project_id: int, req: AskRequest):
    kb = get_project_kb(project_id)
    context = kb.search_context(req.question, req.top_k)
    if not context.strip():
        return {"question": req.question, "answer": "该项目素材库暂无内容，请先上传资料并建立索引。", "sources": []}
    prompt = f"根据以下项目资料回答问题：\n\n{context}\n\n问题：{req.question}"
    answer = await ai_service._call_llm("你是节能项目专家。请准确引用项目资料回答。", prompt, temperature=0.3)
    sources = list(set(r["source"] for r in kb.search(req.question, req.top_k)))
    return {"question": req.question, "answer": answer, "sources": sources}

@router.post("/project/{project_id}/rebuild")
async def project_rebuild(project_id: int):
    kb = get_project_kb(project_id)
    kb.delete()
    return {"message": f"项目 {project_id} 素材库已清空，请重新索引"}
