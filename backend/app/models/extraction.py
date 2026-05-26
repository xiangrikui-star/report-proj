import datetime

from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, Text, Boolean, func
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class ExtractedData(Base):
    __tablename__ = "extracted_data"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    material_id: Mapped[int] = mapped_column(
        ForeignKey("material_files.id"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(100), default="")
    data_key: Mapped[str] = mapped_column(String(200), default="")
    data_value: Mapped[str] = mapped_column(Text, default="")
    data_unit: Mapped[str] = mapped_column(String(50), default="")
    source_text: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    is_ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    user_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
