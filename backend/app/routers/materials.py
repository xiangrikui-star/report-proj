import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..models.material import MaterialFile
from ..models.extraction import ExtractedData
from ..models.project import Project
from ..schemas.material import MaterialResponse, MaterialUploadResult
from ..services.file_service import FileService

router = APIRouter(prefix="/api/v1/projects", tags=["materials"])
file_service = FileService()


@router.get("/{project_id}/materials", response_model=list[MaterialResponse])
async def list_materials(project_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(MaterialFile)
        .where(MaterialFile.project_id == project_id)
        .order_by(MaterialFile.subcategory, MaterialFile.original_name)
    )
    materials = result.scalars().all()
    return [
        MaterialResponse(
            id=m.id,
            project_id=m.project_id,
            original_name=m.original_name,
            stored_path=m.stored_path,
            file_type=m.file_type,
            file_size=m.file_size,
            subcategory=m.subcategory,
            source_dir=m.source_dir,
            extraction_status=m.extraction_status,
            page_count=m.page_count,
            extracted_at=m.extracted_at,
            created_at=m.created_at,
        )
        for m in materials
    ]


@router.post("/{project_id}/materials/upload", response_model=MaterialUploadResult)
async def upload_materials(
    project_id: int,
    files: list[UploadFile] = File(...),
    subcategory: str = Form(default=""),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    success = []
    failed = []

    for file in files:
        try:
            material = await file_service.save_file(
                db, project_id, file, subcategory
            )
            success.append(
                MaterialResponse(
                    id=material.id,
                    project_id=material.project_id,
                    original_name=material.original_name,
                    stored_path=material.stored_path,
                    file_type=material.file_type,
                    file_size=material.file_size,
                    subcategory=material.subcategory,
                    source_dir=material.source_dir,
                    extraction_status=material.extraction_status,
                    page_count=material.page_count,
                    extracted_at=material.extracted_at,
                    created_at=material.created_at,
                )
            )
        except Exception as e:
            failed.append({"filename": file.filename, "error": str(e)})

    return MaterialUploadResult(success=success, failed=failed)


@router.delete("/{project_id}/materials/{material_id}")
async def delete_material(
    project_id: int, material_id: int, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(MaterialFile).where(
            MaterialFile.id == material_id, MaterialFile.project_id == project_id
        )
    )
    material = result.scalar_one_or_none()
    if not material:
        raise HTTPException(status_code=404, detail="文件不存在")

    # 删除关联的提取数据
    from sqlalchemy import delete as sql_delete
    del_result = await db.execute(
        sql_delete(ExtractedData).where(ExtractedData.material_id == material_id)
    )
    deleted_count = del_result.rowcount

    # 删除物理文件
    file_path = Path(material.stored_path)
    if file_path.exists():
        file_path.unlink()

    await db.delete(material)
    await db.commit()
    return {"message": f"文件已删除，同时清除 {deleted_count} 条提取数据"}
