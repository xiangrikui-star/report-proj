import datetime
from pydantic import BaseModel, Field


class ExtractedDataResponse(BaseModel):
    id: int
    project_id: int
    material_id: int | None
    category: str
    data_key: str
    data_value: str
    data_unit: str
    source_text: str
    confidence: float
    is_ai_generated: bool
    user_edited: bool
    created_at: datetime.datetime

    class Config:
        from_attributes = True


class ExtractionRequest(BaseModel):
    material_ids: list[int] | None = None
    use_ai: bool = False
