import datetime
from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(default="", max_length=500)
    owner: str = Field(default="", max_length=300)
    owner_code: str = Field(default="", max_length=50)
    location: str = Field(default="", max_length=500)
    project_type: str = Field(default="", max_length=100)
    industry_type: str = Field(default="", max_length=200)
    building_area: float | None = None
    site_area: float | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=500)
    owner: str | None = Field(default=None, max_length=300)
    owner_code: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=500)
    project_type: str | None = Field(default=None, max_length=100)
    industry_type: str | None = Field(default=None, max_length=200)
    building_area: float | None = None
    site_area: float | None = None
    status: str | None = Field(default=None, max_length=20)


class ProjectResponse(BaseModel):
    id: int
    name: str
    owner: str
    owner_code: str
    location: str
    project_type: str
    industry_type: str
    building_area: float | None
    site_area: float | None
    status: str
    material_count: int = 0
    created_at: datetime.datetime
    updated_at: datetime.datetime

    class Config:
        from_attributes = True


class ProjectList(BaseModel):
    items: list[ProjectResponse]
    total: int
