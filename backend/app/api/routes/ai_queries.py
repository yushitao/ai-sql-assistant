import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.dependencies import CurrentUser, DatabaseSession
from app.models.chat_message import ChatMessage
from app.models.chat_session import ChatSession
from app.models.sql_audit import SQLAudit
from app.schemas.ai_query import (
    AIQueryRequest,
    AIQueryResponse,
)
from app.services.ai_query_service import (
    AIQueryExecutionError,
    UnsafeGeneratedSQLError,
    process_ai_query,
)
from app.services.conversation_context import (
    ConversationContextError,
    ConversationContextRateLimitError,
    ConversationHistoryItem,
    build_history_from_chat_messages,
)
from app.services.sql_generator import SQLGenerationError

logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/ai",
    tags=["AI Queries"],
)

CONTEXT_HISTORY_MESSAGE_LIMIT = 3


def load_conversation_history(
    db: DatabaseSession,
    session_id: int | None,
    user_id: int,
) -> list[ConversationHistoryItem]:
    if session_id is None:
        return []

    session_statement = select(ChatSession.id).where(
        ChatSession.id == session_id,
        ChatSession.user_id == user_id,
    )

    existing_session_id = db.scalar(session_statement)

    if existing_session_id is None:
        return []

    statement = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(
            ChatMessage.created_at.desc(),
            ChatMessage.id.desc(),
        )
        .limit(CONTEXT_HISTORY_MESSAGE_LIMIT)
    )

    recent_messages = list(db.scalars(statement).all())

    recent_messages.reverse()

    return build_history_from_chat_messages(recent_messages)


@router.post(
    "/query",
    response_model=AIQueryResponse,
)
def query_data_with_ai(
    request_data: AIQueryRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> AIQueryResponse:
    try:
        conversation_history = load_conversation_history(
            db=db,
            session_id=request_data.session_id,
            user_id=current_user.id,
        )

        result, token_usage = process_ai_query(
            db=db,
            question=request_data.question,
            conversation_history=conversation_history,
            user_id=current_user.id,
        )

        chat_session: ChatSession | None = None

        if request_data.session_id is not None:
            statement = select(ChatSession).where(
                ChatSession.id == request_data.session_id,
                ChatSession.user_id == current_user.id,
            )

            chat_session = db.scalar(statement)

            if chat_session is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="会话不存在",
                )

        if chat_session is None:
            session_title = request_data.question.strip()[:50]

            chat_session = ChatSession(
                user_id=current_user.id,
                title=session_title,
            )

            db.add(chat_session)
            db.flush()

        chat_session.updated_at = datetime.now(timezone.utc)

        chat_message = ChatMessage(
            session_id=chat_session.id,
            question=request_data.question,
            generated_sql=result.generated_sql,
            sql_explanation=result.sql_explanation,
            summary=result.summary,
            columns_data=result.columns,
            rows_data=result.rows,
            row_count=result.row_count,
            execution_time_ms=(result.execution_time_ms),
            truncated=result.truncated,
        )

        db.add(chat_message)
        db.flush()

        audit = SQLAudit(
            user_id=current_user.id,
            question=request_data.question,
            sql_text=result.generated_sql,
            validation_passed=True,
            execution_success=True,
            row_count=result.row_count,
            execution_time_ms=result.execution_time_ms,
            error_message=None,
            prompt_tokens=token_usage.prompt_tokens,
            completion_tokens=token_usage.completion_tokens,
            total_tokens=token_usage.total_tokens,
            repair_count=result.repair_count,
            generation_prompt_version=result.generation_prompt_version,
            repair_prompt_version=result.repair_prompt_version,
            summary_prompt_version=result.summary_prompt_version,
            resolved_question=result.resolved_question,
            context_attempted=result.context_attempted,
            context_used=result.context_used,
            context_message_count=result.context_message_count,
            context_prompt_version=result.context_prompt_version,
            context_prompt_tokens=result.context_prompt_tokens,
            context_completion_tokens=result.context_completion_tokens,
            context_total_tokens=result.context_total_tokens,

            sql_reuse_attempted=result.sql_reuse_attempted,
            sql_reused=result.sql_reused,
            sql_reuse_source_audit_id=(
                result.sql_reuse_source_audit_id
            ),
            sql_reuse_similarity_score=(
                result.sql_reuse_similarity_score
            ),
            sql_reuse_fallback_reason=(
                result.sql_reuse_fallback_reason
            ),
            selected_tables=json.dumps(
                result.selected_tables,
                ensure_ascii=False,
            ),
            selected_table_count=len(result.selected_tables),
            schema_fallback_used=result.schema_fallback_used,
        )

        db.add(audit)
        db.commit()

        return AIQueryResponse(
            session_id=chat_session.id,
            message_id=chat_message.id,
            question=request_data.question,
            generated_sql=result.generated_sql,
            sql_explanation=result.sql_explanation,
            summary=result.summary,
            columns=result.columns,
            rows=result.rows,
            row_count=result.row_count,
            execution_time_ms=result.execution_time_ms,
            truncated=result.truncated,
        )

    except ConversationContextRateLimitError as exc:
        db.rollback()

        logger.warning(
            (
                "Conversation context rate limited: "
                "user_id=%s, session_id=%s"
            ),
            current_user.id,
            request_data.session_id,
        )

        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc

    except ConversationContextError as exc:
        db.rollback()

        logger.warning(
            (
                "Conversation context "
                "resolution failed: "
                "user_id=%s, "
                "session_id=%s, "
                "error=%s"
            ),
            current_user.id,
            request_data.session_id,
            str(exc),
        )

        raise HTTPException(
            status_code=(status.HTTP_502_BAD_GATEWAY),
            detail=("对话上下文解析失败，请稍后重试或使用完整问题"),
        ) from exc

    except SQLGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    except UnsafeGeneratedSQLError as exc:
        audit = SQLAudit(
            user_id=current_user.id,
            question=request_data.question,
            sql_text=exc.generated_sql,
            validation_passed=False,
            execution_success=False,
            row_count=0,
            execution_time_ms=None,
            error_message=str(exc),
            prompt_tokens=exc.token_usage.prompt_tokens,
            completion_tokens=exc.token_usage.completion_tokens,
            total_tokens=exc.token_usage.total_tokens,
            repair_count=exc.repair_count,
            generation_prompt_version=exc.generation_prompt_version,
            repair_prompt_version=exc.repair_prompt_version,
            summary_prompt_version=None,
            resolved_question=exc.context_audit.resolved_question,
            context_attempted=exc.context_audit.attempted,
            context_used=exc.context_audit.used,
            context_message_count=exc.context_audit.message_count,
            context_prompt_version=exc.context_audit.prompt_version,
            context_prompt_tokens=exc.context_audit.token_usage.prompt_tokens,
            context_completion_tokens=exc.context_audit.token_usage.completion_tokens,
            context_total_tokens=exc.context_audit.token_usage.total_tokens,
            sql_reuse_attempted=exc.sql_reuse_audit.attempted,
            sql_reused=exc.sql_reuse_audit.reused,
            sql_reuse_source_audit_id=exc.sql_reuse_audit.source_audit_id,
            sql_reuse_similarity_score=exc.sql_reuse_audit.similarity_score,
            sql_reuse_fallback_reason=exc.sql_reuse_audit.fallback_reason,
            selected_tables=json.dumps(
                exc.selected_tables,
                ensure_ascii=False,
            ),
            selected_table_count=len(exc.selected_tables),
            schema_fallback_used=exc.schema_fallback_used,
        )

        db.add(audit)
        db.commit()

        logger.warning(
            "Unsafe SQL generated by LLM: user_id=%s, sql=%r, reason=%s",
            current_user.id,
            exc.generated_sql,
            str(exc),
        )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(f"大模型生成的SQL未通过安全验证：{exc}"),
        ) from exc

    except AIQueryExecutionError as exc:
        db.rollback()

        audit = SQLAudit(
            user_id=current_user.id,
            question=request_data.question,
            sql_text=exc.generated_sql,
            validation_passed=True,
            execution_success=False,
            row_count=0,
            execution_time_ms=None,
            error_message=str(exc.database_error),
            prompt_tokens=exc.token_usage.prompt_tokens,
            completion_tokens=exc.token_usage.completion_tokens,
            total_tokens=exc.token_usage.total_tokens,
            repair_count=exc.repair_count,
            generation_prompt_version=exc.generation_prompt_version,
            repair_prompt_version=exc.repair_prompt_version,
            summary_prompt_version=None,
            resolved_question=exc.context_audit.resolved_question,
            context_attempted=exc.context_audit.attempted,
            context_used=exc.context_audit.used,
            context_message_count=exc.context_audit.message_count,
            context_prompt_version=exc.context_audit.prompt_version,
            context_prompt_tokens=exc.context_audit.token_usage.prompt_tokens,
            context_completion_tokens=exc.context_audit.token_usage.completion_tokens,
            context_total_tokens=exc.context_audit.token_usage.total_tokens,
            sql_reuse_attempted=exc.sql_reuse_audit.attempted,
            sql_reused=exc.sql_reuse_audit.reused,
            sql_reuse_source_audit_id=exc.sql_reuse_audit.source_audit_id,
            sql_reuse_similarity_score=exc.sql_reuse_audit.similarity_score,
            sql_reuse_fallback_reason=exc.sql_reuse_audit.fallback_reason,
            selected_tables=json.dumps(
                exc.selected_tables,
                ensure_ascii=False,
            ),
            selected_table_count=len(exc.selected_tables),
            schema_fallback_used=exc.schema_fallback_used,
        )

        db.add(audit)
        db.commit()

        logger.exception(
            "AI generated SQL execution failed, after automatic repair: user_id=%s, repair_count=%s, sql=%r",
            current_user.id,
            exc.repair_count,
            exc.generated_sql,
        )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="AI生成的SQL经过自动修复后仍执行失败",
        ) from exc

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "AI generated SQL execution failed: user_id=%s",
            current_user.id,
        )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="AI生成的SQL执行失败",
        ) from exc
