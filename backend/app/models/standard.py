"""Standard data model — stores parsed JSON standards for O(1) numerical lookup."""
import datetime

from sqlalchemy import String, Integer, Float, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class StandardData(Base):
    """One row per standard file, stores the full parsed JSON for exact lookup."""
    __tablename__ = "standard_data"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String(300), unique=True)
    standard_id: Mapped[str] = mapped_column(String(100), default="")
    table_id: Mapped[str] = mapped_column(String(50), default="")
    voltage_level: Mapped[str] = mapped_column(String(20), default="")
    transformer_type: Mapped[str] = mapped_column(String(20), default="")
    capacity_count: Mapped[int] = mapped_column(Integer, default=0)
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
