from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models.project import Project
from ..models.material import MaterialFile
from ..schemas.project import ProjectCreate, ProjectUpdate, ProjectResponse, ProjectList

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


@router.get("", response_model=ProjectList)
async def list_projects(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Project).order_by(Project.updated_at.desc()))
    projects = result.scalars().all()

    items = []
    for p in projects:
        count_result = await db.execute(
            select(func.count(MaterialFile.id)).where(MaterialFile.project_id == p.id)
        )
        material_count = count_result.scalar() or 0
        items.append(
            ProjectResponse(
                id=p.id,
                name=p.name,
                owner=p.owner,
                owner_code=p.owner_code,
                location=p.location,
                project_type=p.project_type,
                industry_type=p.industry_type,
                building_area=p.building_area,
                site_area=p.site_area,
                status=p.status,
                material_count=material_count,
                created_at=p.created_at,
                updated_at=p.updated_at,
            )
        )

    return ProjectList(items=items, total=len(items))


@router.post("", response_model=ProjectResponse)
async def create_project(data: ProjectCreate, db: AsyncSession = Depends(get_db)):
    project = Project(**data.model_dump())
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return ProjectResponse(
        id=project.id,
        name=project.name,
        owner=project.owner,
        owner_code=project.owner_code,
        location=project.location,
        project_type=project.project_type,
        industry_type=project.industry_type,
        building_area=project.building_area,
        site_area=project.site_area,
        status=project.status,
        material_count=0,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    count_result = await db.execute(
        select(func.count(MaterialFile.id)).where(MaterialFile.project_id == project.id)
    )
    material_count = count_result.scalar() or 0

    return ProjectResponse(
        id=project.id,
        name=project.name,
        owner=project.owner,
        owner_code=project.owner_code,
        location=project.location,
        project_type=project.project_type,
        industry_type=project.industry_type,
        building_area=project.building_area,
        site_area=project.site_area,
        status=project.status,
        material_count=material_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.put("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: int, data: ProjectUpdate, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(project, key, value)

    await db.commit()
    await db.refresh(project)

    count_result = await db.execute(
        select(func.count(MaterialFile.id)).where(MaterialFile.project_id == project.id)
    )
    material_count = count_result.scalar() or 0

    return ProjectResponse(
        id=project.id,
        name=project.name,
        owner=project.owner,
        owner_code=project.owner_code,
        location=project.location,
        project_type=project.project_type,
        industry_type=project.industry_type,
        building_area=project.building_area,
        site_area=project.site_area,
        status=project.status,
        material_count=material_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.delete("/{project_id}")
async def delete_project(project_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    await db.delete(project)
    await db.commit()
    return {"message": "项目已删除"}
