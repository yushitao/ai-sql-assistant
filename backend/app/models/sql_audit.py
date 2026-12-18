from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from app.db.base import Base


class SQLAudit(Base):
    __tablename__ = "sql_audits"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
        nullable=False,
    )

    question: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )

    sql_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    validation_passed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    execution_success: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    row_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    execution_time_ms: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    prompt_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    completion_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    total_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    repair_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    generation_prompt_version: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    repair_prompt_version: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    summary_prompt_version: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    resolved_question: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    context_attempted: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    context_used: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    context_message_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    context_prompt_version: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    context_prompt_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    context_completion_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    context_total_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    # ---------------------------------------------------------
    # SQL Reuse Audit
    # ---------------------------------------------------------

    # 是否尝试历史SQL匹配
    sql_reuse_attempted: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    # 最终成功使用的SQL是否来自历史复用
    sql_reused: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    # 历史SQL来源审计ID
    sql_reuse_source_audit_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    # 历史问题相似度，范围 0~1
    sql_reuse_similarity_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 未复用或复用失败的原因
    sql_reuse_fallback_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    selected_tables: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    selected_table_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    schema_fallback_used: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
        nullable=False,
    )
