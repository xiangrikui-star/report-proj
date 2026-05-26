import datetime
from pydantic import BaseModel


class TemplateResponse(BaseModel):
    id: int
    name: str
    template_type: str
    file_path: str
    section_name: str
    variables: str
    is_default: bool
    created_at: datetime.datetime

    class Config:
        from_attributes = True
