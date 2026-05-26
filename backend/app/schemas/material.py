import datetime
from pydantic import BaseModel, Field


class MaterialResponse(BaseModel):
    id: int
    project_id: int
    original_name: str
    stored_path: str
    file_type: str
    file_size: int | None
    subcategory: str
    source_dir: str
    extraction_status: str
    page_count: int | None
    extracted_at: datetime.datetime | None
    created_at: datetime.datetime

    class Config:
        from_attributes = True


class MaterialUploadResult(BaseModel):
    success: list[MaterialResponse]
    failed: list[dict]
