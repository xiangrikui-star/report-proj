from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models.material import MaterialFile
from ..models.extraction import ExtractedData
from ..schemas.extraction import ExtractedDataResponse, ExtractionRequest
from ..services.data_extractor import DataExtractor
from ..services.ai_service import AIService

router = APIRouter(prefix="/api/v1/projects", tags=["extraction"])
ai_service = AIService()
extractor = DataExtractor(ai_service=ai_service)


@router.post("/{project_id}/extract")
async def trigger_extraction(
    project_id: int,
    request: ExtractionRequest = ExtractionRequest(),
    background_tasks: BackgroundTasks = None,
    db: AsyncSession = Depends(get_db),
):
    if request.material_ids:
        stmt = select(MaterialFile).where(
            MaterialFile.project_id == project_id,
            MaterialFile.id.in_(request.material_ids),
        )
    else:
        stmt = select(MaterialFile).where(
            MaterialFile.project_id == project_id,
            MaterialFile.extraction_status == "pending",
        )

    result = await db.execute(stmt)
    materials = result.scalars().all()

    if not materials:
        return {"message": "没有需要提取的资料文件", "count": 0}

    async def run_extraction():
        async for session in get_db():
            async with session as s:
                for material in materials:
                    s_material = await s.get(MaterialFile, material.id)
                    if s_material:
                        try:
                            await extractor.extract_from_file(s, s_material, use_ai=request.use_ai)
                        except Exception:
                            s_material.extraction_status = "failed"
                            await s.commit()
                break

    import asyncio
    asyncio.create_task(run_extraction())

    return {"message": f"已开始提取 {len(materials)} 个文件", "count": len(materials)}


@router.get("/{project_id}/extracted-data", response_model=list[ExtractedDataResponse])
async def get_extracted_data(
    project_id: int,
    category: str = None,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ExtractedData).where(ExtractedData.project_id == project_id)
    if category:
        stmt = stmt.where(ExtractedData.category == category)
    stmt = stmt.order_by(ExtractedData.category, ExtractedData.data_key)

    result = await db.execute(stmt)
    items = result.scalars().all()
    return [
        ExtractedDataResponse(
            id=item.id,
            project_id=item.project_id,
            material_id=item.material_id,
            category=item.category,
            data_key=item.data_key,
            data_value=item.data_value,
            data_unit=item.data_unit,
            source_text=item.source_text,
            confidence=item.confidence,
            is_ai_generated=item.is_ai_generated,
            user_edited=item.user_edited,
            created_at=item.created_at,
        )
        for item in items
    ]


@router.put("/{project_id}/extracted-data/{eid}")
async def update_extracted_data(
    project_id: int,
    eid: int,
    data_value: str = None,
    data_unit: str = None,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ExtractedData).where(ExtractedData.id == eid))
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="数据不存在")

    if data_value is not None:
        item.data_value = data_value
        item.user_edited = True
    if data_unit is not None:
        item.data_unit = data_unit
        item.user_edited = True

    await db.commit()
    return {"message": "数据已更新"}
