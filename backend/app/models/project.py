import datetime

from sqlalchemy import String, Float, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(500), default="")
    owner: Mapped[str] = mapped_column(String(300), default="")
    owner_code: Mapped[str] = mapped_column(String(50), default="")
    location: Mapped[str] = mapped_column(String(500), default="")
    project_type: Mapped[str] = mapped_column(String(100), default="")
    industry_type: Mapped[str] = mapped_column(String(200), default="")
    building_area: Mapped[float] = mapped_column(Float, nullable=True)
    site_area: Mapped[float] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
