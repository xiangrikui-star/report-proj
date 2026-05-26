"""Report assembly router — lightweight DOCX/XLSX/MD assembler.

Reads AI-generated sections (from AIGeneration table) + calculation results
(CaculationEngine) → assembles into final deliverable files.
Does NOT auto-generate any chapter content (human + AI assistant write each section interactively).
"""

import json
import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..models.project import Project
from ..models.report import GeneratedReport, AIGeneration
from ..models.extraction import ExtractedData
from ..schemas.report import ReportResponse, ReportGenerationRequest
from ..services.ai_service import AIService
from ..services.calculation_engine import CalculationEngine
from ..services.template_engine import TemplateEngine
from ..services.xlsx_report import generate_calculation_xlsx, generate_markdown_report
from ..utils.constants import REPORT_SECTIONS

router = APIRouter(prefix="/api/v1/projects", tags=["reports"])
ai_service = AIService()
calc_engine = CalculationEngine()
template_engine = TemplateEngine()


@router.post("/{project_id}/reports/generate", response_model=ReportResponse)
async def assemble_report(
    project_id: int,
    request: ReportGenerationRequest = ReportGenerationRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Assemble a report from saved AI-generated sections + calculation results.

    Does NOT auto-generate section content. Sections must be written via the AI
    assistant (/api/v1/ai/chat or /api/v1/ai/write-section) and saved via
    /api/v1/ai/sections BEFORE calling this endpoint.
    """
    # 1. Load project
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    # 2. Load saved AI-generated sections
    stmt = (
        select(AIGeneration)
        .where(
            AIGeneration.project_id == project_id,
            AIGeneration.report_id == None,  # latest unsaved-to-report entries
        )
        .order_by(AIGeneration.created_at.desc())
    )
    gen_result = await db.execute(stmt)
    generations = gen_result.scalars().all()

    sections: dict[str, str] = {}
    for gen in generations:
        if gen.section_name and gen.generated_text:
            # Keep the latest version of each section
            if gen.section_name not in sections:
                sections[gen.section_name] = gen.generated_text

    if request.sections:
        # Filter to requested sections only
        sections = {k: v for k, v in sections.items() if k in request.sections}

    # 3. Load extracted data for calculation
    stmt2 = select(ExtractedData).where(ExtractedData.project_id == project_id)
    data_result = await db.execute(stmt2)
    extracted_items = data_result.scalars().all()
    extracted_dict = {item.data_key: item.data_value for item in extracted_items}

    # 4. Run calculation engine
    energy_summary = calc_engine.calculate_total(extracted_dict)
    formula_results = {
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

    # 5. Build project context
    project_context = {
        "project_name": project.name or "",
        "project_owner": project.owner or "",
        "project_owner_code": project.owner_code or "",
        "project_location": project.location or "",
        "project_type": project.project_type or "",
        "industry_type": project.industry_type or "",
        "building_area": project.building_area or 0,
        "site_area": project.site_area or 0,
    }

    # 6. Determine output directory
    report_dir = settings.data_path / "reports" / str(project_id)
    report_dir.mkdir(parents=True, exist_ok=True)

    # Find next version
    ver_stmt = select(GeneratedReport).where(
        GeneratedReport.project_id == project_id
    ).order_by(GeneratedReport.version.desc()).limit(1)
    ver_result = await db.execute(ver_stmt)
    last_report = ver_result.scalar_one_or_none()
    version = (last_report.version + 1) if last_report else 1

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    docx_path = report_dir / f"节能报告_v{version}_{timestamp}.docx"
    xlsx_path = report_dir / f"计算表_v{version}_{timestamp}.xlsx"
    md_path = report_dir / f"报告预览_v{version}_{timestamp}.md"

    # 7. Assemble DOCX via TemplateEngine
    try:
        docx_buffer = template_engine.render_full_report(sections, project_context)
        docx_path.write_bytes(docx_buffer.getvalue())
        docx_ok = True
    except Exception as e:
        docx_ok = False
        docx_error = str(e)

    # 8. Generate XLSX calculation sheet
    try:
        xlsx_buffer = generate_calculation_xlsx(formula_results, project_context)
        xlsx_path.write_bytes(xlsx_buffer.getvalue())
        xlsx_ok = True
    except Exception as e:
        xlsx_ok = False
        xlsx_error = str(e)

    # 9. Generate Markdown preview
    try:
        md_content = generate_markdown_report(sections, project_context, formula_results)
        md_path.write_text(md_content, encoding="utf-8")
        md_ok = True
    except Exception as e:
        md_ok = False
        md_error = str(e)

    # 10. Build generation config for audit trail
    gen_config = {
        "version": version,
        "sections_included": list(sections.keys()),
        "section_count": len(sections),
        "total_sections_expected": 9,
        "formula_results": formula_results,
        "files": {
            "docx": str(docx_path) if docx_ok else None,
            "xlsx": str(xlsx_path) if xlsx_ok else None,
            "markdown": str(md_path) if md_ok else None,
        },
        "timestamp": timestamp,
    }

    # 11. Save GeneratedReport record
    report = GeneratedReport(
        project_id=project_id,
        template_id=request.template_id,
        report_path=str(docx_path) if docx_ok else "",
        calc_sheet_path=str(xlsx_path) if xlsx_ok else "",
        version=version,
        status="completed" if (docx_ok and xlsx_ok) else "partial",
        generation_config=json.dumps(gen_config, ensure_ascii=False),
        error_message="",
        file_size=docx_path.stat().st_size if docx_ok else None,
        generated_at=datetime.datetime.now(),
    )
    db.add(report)
    await db.commit()
    await db.refresh(report)

    return ReportResponse(
        id=report.id,
        project_id=report.project_id,
        template_id=report.template_id,
        report_path=report.report_path,
        calc_sheet_path=report.calc_sheet_path,
        version=report.version,
        status=report.status,
        generation_config=report.generation_config,
        error_message=report.error_message,
        file_size=report.file_size,
        generated_at=report.generated_at,
        created_at=report.created_at,
    )


@router.get("/{project_id}/reports", response_model=list[ReportResponse])
async def list_reports(project_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(GeneratedReport)
        .where(GeneratedReport.project_id == project_id)
        .order_by(GeneratedReport.version.desc())
    )
    reports = result.scalars().all()
    return [
        ReportResponse(
            id=r.id,
            project_id=r.project_id,
            template_id=r.template_id,
            report_path=r.report_path,
            calc_sheet_path=r.calc_sheet_path,
            version=r.version,
            status=r.status,
            generation_config=r.generation_config,
            error_message=r.error_message,
            file_size=r.file_size,
            generated_at=r.generated_at,
            created_at=r.created_at,
        )
        for r in reports
    ]


@router.get("/{project_id}/reports/{report_id}/download")
async def download_report(
    project_id: int, report_id: int, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(GeneratedReport).where(GeneratedReport.id == report_id))
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在")

    path = Path(report.report_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="报告文件不存在")

    return FileResponse(
        str(path),
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
