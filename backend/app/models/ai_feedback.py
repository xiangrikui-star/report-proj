"""AI Feedback model — tracks user ratings on AI responses for self-training.

Positive (thumbs-up) responses are stored as quality examples for few-shot injection
into future LLM calls. Feedback patterns also drive prompt tuning.
"""

import datetime

from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, Text, Boolean, func
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class AIFeedback(Base):
    __tablename__ = "ai_feedback"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    section_name: Mapped[str] = mapped_column(String(200), default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    question: Mapped[str] = mapped_column(Text, default="")
    answer: Mapped[str] = mapped_column(Text, default="")
    rating: Mapped[int] = mapped_column(Integer, default=0)  # 1=thumbs-up, -1=thumbs-down, 0=neutral
    quality_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0.0-1.0 computed quality
    is_quality_example: Mapped[bool] = mapped_column(Boolean, default=False)  # curated flag
    tags: Mapped[str] = mapped_column(String(500), default="")  # comma-separated auto-extracted tags
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
