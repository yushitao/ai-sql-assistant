import json
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    RateLimitError,
)
from pydantic import (
    BaseModel,
    ValidationError,
)

from app.core.config import settings
from app.prompts.registry import (
    build_conversation_context_messages,
    get_conversation_context_prompt,
)
from app.schemas.llm import TokenUsage
from app.services.llm_client import get_llm_client

logger = logging.getLogger(__name__)

DEFAULT_MAX_CONTEXT_MESSAGES = 6
DEFAULT_MAX_CONTEXT_CHARACTERS = 8000


@dataclass(frozen=True)
class ConversationHistoryItem:
    role: str
    content: str


class ContextResolutionPayload(BaseModel):
    standalone_question: str
    context_used: bool
    reason: str


@dataclass(frozen=True)
class ConversationContextResult:
    original_question: str
    standalone_question: str
    context_used: bool
    context_message_count: int
    reason: str
    prompt_version: str


class ConversationContextError(Exception):
    def __init__(
        self,
        message: str,
        token_usage: (TokenUsage | None) = None,
    ) -> None:
        super().__init__(message)

        self.token_usage = (
            token_usage.model_copy(deep=True)
            if token_usage is not None
            else TokenUsage()
        )


class ChatMessageLike(Protocol):
    question: str
    summary: str | None

class ConversationContextRateLimitError(
    ConversationContextError,
):
    pass


def normalize_content(
    value: str,
) -> str:
    return re.sub(
        r"\s+",
        " ",
        value,
    ).strip()


def normalize_role(
    role: str,
) -> str:
    normalized_role = role.strip().lower()

    if normalized_role in {
        "user",
        "assistant",
    }:
        return normalized_role

    raise ValueError("历史消息role只允许user或assistant")


def build_history_from_chat_messages(
    messages: Iterable[ChatMessageLike],
) -> list[ConversationHistoryItem]:
    history: list[ConversationHistoryItem] = []

    for message in messages:
        question = normalize_content(message.question)

        if question:
            history.append(
                ConversationHistoryItem(
                    role="user",
                    content=question,
                )
            )

        if message.summary:
            summary = normalize_content(message.summary)

            if summary:
                history.append(
                    ConversationHistoryItem(
                        role="assistant",
                        content=summary,
                    )
                )
    return history


def select_recent_history(
    history: list[ConversationHistoryItem],
    max_messages: int = (DEFAULT_MAX_CONTEXT_MESSAGES),
    max_characters: int = (DEFAULT_MAX_CONTEXT_CHARACTERS),
) -> list[ConversationHistoryItem]:
    if max_messages < 1:
        raise ValueError("max_messages必须大于等于1")

    if max_characters < 1:
        raise ValueError("max_characters必须大于等于1")

    selected_reversed: list[ConversationHistoryItem] = []

    used_characters = 0

    for item in reversed(history):
        if len(selected_reversed) >= max_messages:
            break

        role = normalize_role(item.role)

        content = normalize_content(item.content)

        if not content:
            continue

        remaining_characters = max_characters - used_characters

        if remaining_characters <= 0:
            break

        if len(content) > remaining_characters:
            content = content[-remaining_characters:]

        selected_reversed.append(
            ConversationHistoryItem(
                role=role,
                content=content,
            )
        )

        used_characters += len(content)

    return list(reversed(selected_reversed))


def format_history_text(
    history: list[ConversationHistoryItem],
) -> str:
    if not history:
        return "无历史对话"

    role_labels = {
        "user": "用户",
        "assistant": "助手",
    }

    lines = []

    for index, item in enumerate(
        history,
        start=1,
    ):
        role = normalize_role(item.role)

        content = normalize_content(item.content)

        if not content:
            continue

        lines.append(f"{index}. {role_labels[role]}: {content}")

    if not lines:
        return "无历史对话"

    return "\n".join(lines)


def extract_json_object(
    content: str,
) -> dict[
    str,
    object,
]:
    normalized_content = content.strip()

    if normalized_content.startswith("```"):
        normalized_content = re.sub(
            r"^```(?:json)?\s*",
            "",
            normalized_content,
            count=1,
            flags=re.IGNORECASE,
        )

        normalized_content = re.sub(
            r"\s*```$",
            "",
            normalized_content,
            count=1,
        )

    try:
        parsed = json.loads(normalized_content)

    except json.JSONDecodeError:
        match = re.search(
            r"\{.*\}",
            normalized_content,
            re.DOTALL,
        )

        if match is None:
            raise ConversationContextError("上下文解析结果不是合法JSON") from None

        try:
            parsed = json.loads(match.group(0))

        except json.JSONDecodeError as exc:
            raise ConversationContextError("上下文解析结果不是合法JSON") from exc

    if not isinstance(
        parsed,
        dict,
    ):
        raise ConversationContextError("上下文解析结果必须是JSON对象")

    return parsed


def create_token_usage(
    response: object,
) -> TokenUsage:
    usage = getattr(
        response,
        "usage",
        None,
    )

    if usage is None:
        return TokenUsage()

    return TokenUsage(
        prompt_tokens=(usage.prompt_tokens or 0),
        completion_tokens=(usage.completion_tokens or 0),
        total_tokens=(usage.total_tokens or 0),
    )


def extract_response_content(
    response: object,
) -> str:
    choices = getattr(
        response,
        "choices",
        None,
    )

    if not choices:
        raise ConversationContextError("上下文解析响应不包含choices")

    message = getattr(
        choices[0],
        "message",
        None,
    )

    if message is None:
        raise ConversationContextError("上下文解析响应不包含message")

    content = getattr(
        message,
        "content",
        None,
    )

    if (
        isinstance(
            content,
            str,
        )
        and content.strip()
    ):
        return content.strip()

    reasoning_content = getattr(
        message,
        "reasoning_content",
        None,
    )

    if (
        isinstance(
            reasoning_content,
            str,
        )
        and reasoning_content.strip()
    ):
        return reasoning_content.strip()

    refusal = getattr(
        message,
        "refusal",
        None,
    )

    if (
        isinstance(
            refusal,
            str,
        )
        and refusal.strip()
    ):
        raise ConversationContextError(f"上下文解析请求被模型拒绝：{refusal.strip()}")

    finish_reason = getattr(
        choices[0],
        "finish_reason",
        None,
    )

    if finish_reason == "length":
        raise ConversationContextError(
            "上下文解析输出超过Token上限，请提高max_tokens或使用轻量非推理模型"
        )

    raise ConversationContextError(
        f"上下文解析返回内容为空，finish_reason={finish_reason}"
    )


def resolve_conversation_context(
    current_question: str,
    history: list[ConversationHistoryItem],
    max_messages: int = (DEFAULT_MAX_CONTEXT_MESSAGES),
    max_characters: int = (DEFAULT_MAX_CONTEXT_CHARACTERS),
) -> tuple[
    ConversationContextResult,
    TokenUsage,
]:
    normalized_question = normalize_content(current_question)

    if not normalized_question:
        raise ValueError("current_question不能为空")

    selected_history = select_recent_history(
        history=history,
        max_messages=max_messages,
        max_characters=max_characters,
    )

    prompt_version = get_conversation_context_prompt().version

    if not selected_history:
        return (
            ConversationContextResult(
                original_question=normalized_question,
                standalone_question=normalized_question,
                context_used=False,
                context_message_count=0,
                reason="没有可用的历史对话",
                prompt_version=prompt_version,
            ),
            TokenUsage(),
        )

    history_text = format_history_text(selected_history)

    messages = build_conversation_context_messages(
        current_question=normalized_question,
        history_text=history_text,
    )

    client = get_llm_client()

    try:
        response = client.chat.completions.create(
            model=(settings.llm_model),
            messages=messages,
            temperature=0,
            max_tokens=2000,
        )

    except RateLimitError as exc:
        raise ConversationContextRateLimitError(
            "大模型请求额度已用完，"
            "请在额度重置后重试"
        ) from exc

    except APITimeoutError as exc:
        raise ConversationContextError("大模型上下文解析请求超时") from exc

    except APIConnectionError as exc:
        raise ConversationContextError("无法连接大模型上下文解析服务") from exc

    except APIError as exc:
        logger.exception("LLM conversation context request failed")

        raise ConversationContextError("大模型上下文解析失败") from exc

    token_usage = create_token_usage(response)

    content = extract_response_content(response)

    parsed_content = extract_json_object(content)

    try:
        payload = ContextResolutionPayload.model_validate(parsed_content)

    except ValidationError as exc:
        raise ConversationContextError(
            "上下文解析结果缺少standalone_question、context_used或reason字段"
        ) from exc

    standalone_question = normalize_content(payload.standalone_question)

    if not standalone_question:
        raise ConversationContextError("改写后的独立问题为空")

    return (
        ConversationContextResult(
            original_question=normalized_question,
            standalone_question=standalone_question,
            context_used=payload.context_used,
            context_message_count=(
                len(selected_history) if payload.context_used else 0
            ),
            reason=(normalize_content(payload.reason)),
            prompt_version=prompt_version,
        ),
        token_usage,
    )
