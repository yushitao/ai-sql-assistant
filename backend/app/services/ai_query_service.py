import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import engine
from app.prompts.registry import (
    get_result_summary_prompt,
    get_sql_generation_prompt,
    get_sql_repair_prompt,
)
from app.schemas.llm import TokenUsage
from app.services.conversation_context import (
    ConversationHistoryItem,
    resolve_conversation_context,
)
from app.services.historical_query_matcher import (
    find_similar_historical_queries,
)
from app.services.result_summarizer import (
    summarize_query_result,
)
from app.services.schema_selector import (
    select_relevant_schema,
)
from app.services.schema_service import (
    format_schema_for_llm,
    get_allowed_database_schema,
)
from app.services.sql_executor import execute_readonly_sql
from app.services.sql_generator import (
    generate_sql,
    repair_sql,
)
from app.services.sql_reuse_validator import (
    SQLReuseDecision,
    select_reusable_sql,
)
from app.services.sql_validator import validate_readonly_sql

MAX_SQL_REPAIR_ATTEMPTS = 2

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ContextAuditInfo:
    resolved_question: str
    attempted: bool
    used: bool
    message_count: int
    prompt_version: str
    token_usage: TokenUsage

@dataclass(frozen=True)
class SQLReuseAuditInfo:
    attempted: bool
    reused: bool
    source_audit_id: int | None
    similarity_score: float | None
    fallback_reason: str | None

class UnsafeGeneratedSQLError(Exception):
    def __init__(
        self,
        message: str,
        generated_sql: str,
        token_usage: TokenUsage,
        repair_count: int,
        generation_prompt_version: str,
        repair_prompt_version: (str | None),
        selected_tables: list[str],
        schema_fallback_used: bool,
        context_audit: ContextAuditInfo,
        sql_reuse_audit: SQLReuseAuditInfo,
    ) -> None:
        super().__init__(message)
        self.generated_sql = generated_sql
        self.token_usage = token_usage.model_copy(deep=True)
        self.repair_count = repair_count
        self.generation_prompt_version = generation_prompt_version
        self.repair_prompt_version = repair_prompt_version
        self.selected_tables = list(selected_tables)
        self.schema_fallback_used = schema_fallback_used
        self.context_audit = context_audit
        self.sql_reuse_audit = sql_reuse_audit


class AIQueryExecutionError(Exception):
    def __init__(
        self,
        message: str,
        generated_sql: str,
        token_usage: TokenUsage,
        database_error: str,
        repair_count: int,
        generation_prompt_version: str,
        repair_prompt_version: (str | None),
        selected_tables: list[str],
        schema_fallback_used: bool,
        context_audit: ContextAuditInfo,
        sql_reuse_audit: SQLReuseAuditInfo,
    ) -> None:
        super().__init__(message)
        self.generated_sql = generated_sql
        self.token_usage = token_usage.model_copy(deep=True)
        self.database_error = database_error
        self.repair_count = repair_count
        self.generation_prompt_version = generation_prompt_version
        self.repair_prompt_version = repair_prompt_version
        self.selected_tables = list(selected_tables)
        self.schema_fallback_used = schema_fallback_used
        self.context_audit = context_audit
        self.sql_reuse_audit = sql_reuse_audit

@dataclass(frozen=True)
class SQLSourceResult:
    sql: str
    explanation: str
    reused: bool
    source_audit_id: int | None
    similarity_score: float | None

@dataclass
class AIQueryResult:
    generated_sql: str
    sql_explanation: str
    summary: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    execution_time_ms: float
    truncated: bool
    repair_count: int
    selected_tables: list[str]
    schema_fallback_used: bool
    generation_prompt_version: str
    repair_prompt_version: str | None
    summary_prompt_version: str
    resolved_question: str
    context_attempted: bool
    context_used: bool
    context_message_count: int
    context_prompt_version: str

    context_prompt_tokens: int
    context_completion_tokens: int
    context_total_tokens: int

    sql_reuse_attempted: bool
    sql_reused: bool
    sql_reuse_source_audit_id: int | None
    sql_reuse_similarity_score: float | None
    sql_reuse_fallback_reason: str | None


def build_sql_reuse_audit(
    *,
    attempted: bool,
    sql_source: SQLSourceResult,
    fallback_reason: str | None,
) -> SQLReuseAuditInfo:
    reused = sql_source.reused

    return SQLReuseAuditInfo(
        attempted=attempted,
        reused=reused,
        source_audit_id=(
            sql_source.source_audit_id
            if reused
            else None
        ),
        similarity_score=(
            sql_source.similarity_score
            if reused
            else None
        ),
        fallback_reason=(
            None
            if reused
            else fallback_reason
        ),
    )

def process_ai_query(
    db: Session,
    question: str,
    conversation_history: list[ConversationHistoryItem] | None = None,
    user_id: int | None = None,
) -> tuple[
    AIQueryResult,
    TokenUsage,
]:
    total_usage = TokenUsage()

    context_result, context_usage = resolve_conversation_context(
        current_question=question,
        history=(conversation_history or []),
    )

    context_attempted = bool(conversation_history)

    context_audit = ContextAuditInfo(
        resolved_question=context_result.standalone_question,
        attempted=context_attempted,
        used=context_result.context_used,
        message_count=context_result.context_message_count,
        prompt_version=context_result.prompt_version,
        token_usage=context_usage.model_copy(deep=True),
    )

    total_usage.add(context_usage)

    resolved_question = context_result.standalone_question

    active_generation_prompt_version = get_sql_generation_prompt().version

    active_summary_prompt_version = get_result_summary_prompt().version

    active_repair_prompt_version = get_sql_repair_prompt().version

    # Schema智能选择，更新代码
    schema_data = get_allowed_database_schema(engine)

    schema_selection = select_relevant_schema(
        question=resolved_question,
        schema_data=schema_data,
        max_tables=5,
    )

    schema_text = format_schema_for_llm(schema_selection.schema_data)

    sql_reuse_attempted = False
    sql_reuse_fallback_reason: str | None = None

    reuse_decision = SQLReuseDecision(
        reused=False,
        sql_text=None,
        source_audit_id=None,
        similarity_score=None,
        reason="未执行历史SQL匹配",
    )

    if user_id is not None:
        sql_reuse_attempted = True

        match_result = find_similar_historical_queries(
            db=db,
            user_id=user_id,
            current_question=resolved_question,
            top_k=20,
            history_limit=500,
            similarity_threshold=1.0,
        )

        allowed_tables = {
            table.lower()
            for table in schema_selection.selected_tables
        }

        reuse_decision = select_reusable_sql(
            current_question=resolved_question,
            candidates=match_result.candidates,
            allowed_tables=allowed_tables,
        )

        if not reuse_decision.reused:
            sql_reuse_fallback_reason = (
                "no_candidate"
                if not match_result.candidates
                else "not_eligible"
            )

    if (
        reuse_decision.reused
        and reuse_decision.sql_text is not None
    ):
        reuse_validation = validate_readonly_sql(
            reuse_decision.sql_text
        )

        if not reuse_validation.valid:
            sql_reuse_fallback_reason = "validation_failed"

            logger.warning(
                "SQL reuse validation rejected: "
                "source_audit_id=%s, reason=%s",
                reuse_decision.source_audit_id,
                reuse_validation.message,
            )

            reuse_decision = SQLReuseDecision(
                reused=False,
                sql_text=None,
                source_audit_id=None,
                similarity_score=None,
                reason="历史SQL未通过当前安全校验",
            )


    print(
        "SCHEMA SELECTION:",
        {
            "selected_tables": schema_selection.selected_tables,
            "table_scores": schema_selection.table_scores,
            "used_fallback": schema_selection.used_fallback,
        },
    )

    # schema_text = format_schema_for_llm(schema_data)
    """
    generated, sql_usage = generate_sql(
        question=resolved_question,
        schema_text=schema_text,
    )

    total_usage.add(sql_usage)

    current_sql = generated.sql
    # 验证AI修复功能，临时替代语句,一次错误仅执行这个，两次及以上这个要一起执行
    # current_sql = ("SELECT product_name, COUNT(*) AS test_count FROM test_results GROUP BY product_name")

    current_explanation = generated.explanation

    repair_count = 0

    repair_prompt_version: str | None = None
    """
    if (
        reuse_decision.reused
        and reuse_decision.sql_text is not None
    ):
        sql_source = SQLSourceResult(
            sql=reuse_decision.sql_text,
            explanation="复用经过验证的历史SQL",
            reused=True,
            source_audit_id=reuse_decision.source_audit_id,
            similarity_score=reuse_decision.similarity_score,
        )

        logger.info(
            "SQL REUSE HIT: "
            "source_audit_id=%s, similarity=%s",
            sql_source.source_audit_id,
            sql_source.similarity_score,
        )
    else:
        generated, sql_usage= generate_sql(
            question=resolved_question,
            schema_text=schema_text,
        )

        total_usage.add(sql_usage)

        sql_source = SQLSourceResult(
            sql=generated.sql,
            explanation=generated.explanation,
            reused=False,
            source_audit_id=None,
            similarity_score=None,
        )

        logger.info(
            "SQL REUSE MISS: reason=%s",
            reuse_decision.reason,
        )

    current_sql = sql_source.sql
    current_explanation =sql_source.explanation

    repair_count = 0
    repair_prompt_version: str | None = None

    def fallback_to_generation(
        reason: str,
    ) -> SQLSourceResult:
        logger.warning(
            "SQL REUSE FALLBACK: reason=%s",
            reason,
        )

        generated, generation_usage = generate_sql(
            question=resolved_question,
            schema_text=schema_text,
        )

        total_usage.add(generation_usage)

        return SQLSourceResult(
            sql=generated.sql,
            explanation=generated.explanation,
            reused=False,
            source_audit_id=None,
            similarity_score=None,
        )

    while True:
        validation = validate_readonly_sql(current_sql)

        if not validation.valid:

            if sql_source.reused:
                sql_source = fallback_to_generation(
                    "复用SQL未通过安全校验"
                )

                current_sql = sql_source.sql
                current_explanation = sql_source.explanation
                
                continue

            logger.warning(
                "SQL validation failed: "
                "reason=%s, sql=%s",
                validation.message,
                current_sql,
            )

            raise UnsafeGeneratedSQLError(
                message=validation.message,
                generated_sql=current_sql,
                token_usage=total_usage,
                repair_count=repair_count,
                # generation_prompt_version=ACTIVE_SQL_GENERATION_PROMPT_VERSION,
                generation_prompt_version=active_generation_prompt_version,
                repair_prompt_version=repair_prompt_version,
                selected_tables=schema_selection.selected_tables,
                schema_fallback_used=schema_selection.used_fallback,
                context_audit=context_audit,
                sql_reuse_audit=build_sql_reuse_audit(
                    attempted=sql_reuse_attempted,
                    sql_source=sql_source,
                    fallback_reason=sql_reuse_fallback_reason,
                ),
            )

        try:
            execution = execute_readonly_sql(
                db=db,
                sql=current_sql,
                # sql=test_sql,
            )

            break

        except SQLAlchemyError as exc:
            database_error = str(exc)

            print(
                "SQL EXECUTION FAILED:",
                {
                    "repair_count": repair_count,
                    "sql": current_sql,
                    "error": database_error,
                },
            )

            # 清理失败SQL留下的事务状态，
            # 让下一次修复后的SQL可以继续执行。
            db.rollback()

            if sql_source.reused:
                sql_reuse_fallback_reason = "execution_failed"

                sql_source = fallback_to_generation(
                    "历史SQL执行失败"
                )

                current_sql = sql_source.sql
                current_explanation = sql_source.explanation

                continue

            if repair_count >= MAX_SQL_REPAIR_ATTEMPTS:
                raise AIQueryExecutionError(
                    message=("AI生成的SQL经过自动修复后仍执行失败"),
                    generated_sql=current_sql,
                    token_usage=total_usage,
                    database_error=database_error,
                    repair_count=repair_count,
                    # generation_prompt_version=ACTIVE_SQL_GENERATION_PROMPT_VERSION,
                    generation_prompt_version=active_generation_prompt_version,
                    repair_prompt_version=repair_prompt_version,
                    selected_tables=schema_selection.selected_tables,
                    schema_fallback_used=schema_selection.used_fallback,
                    context_audit=context_audit,
                    sql_reuse_audit=build_sql_reuse_audit(
                        attempted=sql_reuse_attempted,
                        sql_source=sql_source,
                        fallback_reason=sql_reuse_fallback_reason,
                    ),
                ) from exc

            repaired, repair_usage = repair_sql(
                question=resolved_question,
                failed_sql=current_sql,
                database_error=database_error,
                schema_text=schema_text,
            )

            ##repair_prompt_version = ACTIVE_SQL_REPAIR_PROMPT_VERSION
            repair_prompt_version = active_repair_prompt_version

            total_usage.add(repair_usage)

            repair_count += 1

            current_sql = repaired.sql
            # 验证sql执行两次及以上错误的临时代码
            # current_sql = ("SELECT definitely_missing_column FROM test_results")

            current_explanation = repaired.explanation

            # raise AIQueryExecutionError(
            #    message=(
            #        "AI生成的SQL执行失败"
            #    ),
            #    generated_sql=generated.sql,
            #    token_usage=total_usage,
            #    database_error=str(exc)
            # ) from exc

    summary, summary_usage = summarize_query_result(
        question=resolved_question,
        sql=current_sql,
        columns=execution.columns,
        rows=execution.rows,
        row_count=execution.row_count,
        truncated=execution.truncated,
    )

    total_usage.add(summary_usage)

    sql_reuse_audit = build_sql_reuse_audit(
        attempted=sql_reuse_attempted,
        sql_source=sql_source,
        fallback_reason=sql_reuse_fallback_reason,
    )

    result = AIQueryResult(
        generated_sql=current_sql,
        sql_explanation=current_explanation,
        summary=summary,
        columns=execution.columns,
        rows=execution.rows,
        row_count=execution.row_count,
        execution_time_ms=execution.execution_time_ms,
        truncated=execution.truncated,
        repair_count=repair_count,
        # generation_prompt_version = ACTIVE_SQL_GENERATION_PROMPT_VERSION,
        generation_prompt_version=active_generation_prompt_version,
        repair_prompt_version=repair_prompt_version,
        # summary_prompt_version = ACTIVE_RESULT_SUMMARY_PROMPT_VERSION,
        summary_prompt_version=active_summary_prompt_version,
        selected_tables=schema_selection.selected_tables,
        schema_fallback_used=schema_selection.used_fallback,
        ## original_question=context_result.original_question,
        resolved_question=context_result.standalone_question,
        context_attempted=context_attempted,
        context_used=context_result.context_used,
        context_message_count=context_result.context_message_count,
        context_prompt_version=context_result.prompt_version,
        context_prompt_tokens=context_usage.prompt_tokens,
        context_completion_tokens=context_usage.completion_tokens,
        context_total_tokens=context_usage.total_tokens,

        sql_reuse_attempted=sql_reuse_audit.attempted,
        sql_reused=sql_reuse_audit.reused,
        sql_reuse_source_audit_id=(
            sql_reuse_audit.source_audit_id
        ),
        sql_reuse_similarity_score=(
            sql_reuse_audit.similarity_score
        ),
        sql_reuse_fallback_reason=(
            sql_reuse_audit.fallback_reason
        ),
    )

    return (
        result,
        total_usage,
    )
