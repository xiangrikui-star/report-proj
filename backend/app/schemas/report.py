import datetime
from pydantic import BaseModel, Field


class ReportGenerationRequest(BaseModel):
    template_id: int | None = None
    sections: list[str] = Field(default_factory=list)
    use_ai: bool = False
    ai_model: str | None = None


class ReportResponse(BaseModel):
    id: int
    project_id: int
    template_id: int | None
    report_path: str
    calc_sheet_path: str
    version: int
    status: str
    generation_config: str
    error_message: str
    file_size: int | None
    generated_at: datetime.datetime | None
    created_at: datetime.datetime

    class Config:
        from_attributes = True
