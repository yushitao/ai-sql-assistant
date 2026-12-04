import json
import logging
import re
from typing import Any

from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    NotFoundError,
    RateLimitError,
)
from pydantic import ValidationError

from app.core.config import settings
from app.prompts.registry import (
    build_sql_generation_messages,
    build_sql_repair_messages,
)
from app.schemas.ai_query import GeneratedSQL
from app.schemas.llm import TokenUsage
from app.services.llm_client import get_llm_client

logger = logging.getLogger(__name__)

# SQL_GENERATION_PROMPT_VERSION = "sql_generation_v1"

# SQL_REPAIR_PROMPT_VERSION = "sql_repair_v1"


class SQLGenerationError(Exception):
    pass


def extract_json_object(content: str) -> dict[str, Any]:
    cleaned_content = content.strip()

    if cleaned_content.startswith("```"):
        cleaned_content = re.sub(
            r"^```(?:json)?\s*",
            "",
            cleaned_content,
            flags=re.IGNORECASE,
        )
        cleaned_content = re.sub(
            r"\s*```$",
            "",
            cleaned_content,
        )

    try:
        parsed_content = json.loads(cleaned_content)
    except json.JSONDecodeError as exc:
        first_brace = cleaned_content.find("{")
        last_brace = cleaned_content.rfind("}")

        if first_brace == -1 or last_brace == -1:
            raise SQLGenerationError("大模型没有返回有效的JSON对象") from exc

        json_text = cleaned_content[first_brace : last_brace + 1]

        try:
            parsed_content = json.loads(json_text)
        except json.JSONDecodeError as second_exc:
            raise SQLGenerationError("无法解析大模型返回的JSON") from second_exc

    if not isinstance(parsed_content, dict):
        raise SQLGenerationError("大模型返回的数据不是JSON对象")
    return parsed_content


def build_sql_generation_prompt(
    question: str,
    schema_text: str,
) -> list[dict[str, str]]:
    return build_sql_generation_messages(
        question=question,
        schema_text=schema_text,
    )


##    system_prompt = """
##你是一名SQLite数据分析专家。
##
##你的任务是根据用户问题和数据库结构生成一条只读SQL查询。
##
##必须遵守以下规则：
##1. 只能生成一条SELECT语句。
##2. 只能查询提供的白名单表。
##3. 禁止查询users、sql_audits和SQLite系统表。
##4. 禁止INSERT、UPDATE、DELETE、DROP、ALTER、CREATE。
##5. 禁止PRAGMA、ATTACH、DETACH和多语句。
##6. 不要使用SQL注释。
##7. 不要使用Markdown代码块。
##8. 如果用户问题不够明确，生成最合理、最保守的查询。
##9. 除非统计本身只返回少量行，否则使用LIMIT 100。
##10. 只返回合法JSON，不要返回其他文字。
##
##必须返回以下JSON格式：
##
##{
##    "sql": "生成的SQL",
##    "explanation": "对SQL逻辑的简要中文说明"
##}
##    """.strip()
##    user_prompt = f"""
##数据库类型：SQLit
##
##允许访问的数据库结构：
##
##{schema_text}
##
##用户问题：
##
##{question}
##
##请生成只读SQL查询。
##    """.strip()
##
##    return [
##        {
##            "role": "system",
##            "content": system_prompt,
##        },
##        {
##            "role": "user",
##            "content": user_prompt,
##        },
##    ]


def build_sql_repair_prompt(
    question: str,
    failed_sql: str,
    database_error: str,
    schema_text: str,
) -> list[dict[str, str]]:
    return build_sql_repair_messages(
        question=question,
        failed_sql=failed_sql,
        database_error=database_error,
        schema_text=schema_text,
    )


##    system_prompt = """
##你是一名SQLite数据分析专家。
##
##这是一次SQL修复任务。
##
##之前生成的SQL在数据库执行时失败。
##请根据用户原始问题、数据库结构、
##失败SQL和数据库错误信息修复SQL。
##
##必须遵守一下规则：
##1. 只能生成一条SELECT语句。
##2. 只能查询提供的白名单表。
##3. 禁止查询users、sql_audits和SQLite系统表。
##4. 禁止INSERT、UPDATE、DELETE、DROP、ALTER、CREATE。
##5. 禁止PRAGMA、ATTACH、DETACH和多语句。
##6. 不要使用SQL注释。
##7. 不要使用Markdown代码块。
##8. 必须针对数据库错误修复问题。
##9. 不要重复返回明显会产生同一错误的SQL。
##10. 除非统计本身只返回少量行，否则使用LIMIT 100.
##11. 只返回合法JSON，不要返回其他文字。
##
##必须返回以下JSON格式:
##    {
##        "sql": "修复后的SQL",
##        "explanation": "对修复内容的简要中文说明"
##    }
##    """.strip()
##    user_prompt = f"""
##数据库类型:
##SQLite
##
##允许访问的数据库结构:
##{schema_text}
##
##用户原始问题:
##{question}
##
##执行失败的SQL:
##{failed_sql}
##
##数据库返回的错误:
##{database_error}
##
##请根据数据库结构和错误信息修复SQL。
##    """.strip()
##
##    return [
##        {
##            "role": "system",
##            "content": system_prompt,
##        },
##        {
##            "role": "user",
##            "content": user_prompt,
##        },
##    ]


def repair_sql(
    question: str,
    failed_sql: str,
    database_error: str,
    schema_text: str,
) -> tuple[
    GeneratedSQL,
    TokenUsage,
]:
    client = get_llm_client()

    messages = build_sql_repair_prompt(
        question=question,
        failed_sql=failed_sql,
        database_error=database_error,
        schema_text=schema_text,
    )

    try:
        response = client.chat.completions.create(
            model=settings.llm_model,
            messages=messages,
            temperature=0,
            max_tokens=800,
        )

    except RateLimitError as exc:
        logger.warning(
            "SQL Repair rate limited:"
            "model=%s, status_code=%s",
            settings.llm_model,
            exc.status_code,
        )

        raise SQLGenerationError(
            "SQL修复模型请求受限，请检查API额度"
        ) from exc

    except NotFoundError as exc:
        logger.error(
            "SQL Repair model not found: "
            "model=%s, status_code=%s",
            settings.llm_model,
            exc.status_code,
        )

        raise SQLGenerationError(
            "SQL修复模型不可用或路由不存在"
        ) from exc

    except APITimeoutError as exc:
        logger.warning(
            "SQL Repair timeout: model=%s",
            settings.llm_model,
        )

        raise SQLGenerationError("大模型SQL修复请求超时，请稍后重试") from exc

    except APIConnectionError as exc:
        logger.warning(
            "SQL Repair connection failed: model=%s",
            settings.llm_model,
        )

        raise SQLGenerationError("无法连接大模型服务，SQL自动修复失败") from exc

    except APIError as exc:
        logger.error(
            "SQL Repair API failed: "
            "error_type=%s, status_code=%s, model=%s",
            type(exc).__name__,
            getattr(exc, "status_code", None),
            settings.llm_model,
        )

        raise SQLGenerationError("大模型SQL自动修复失败") from exc

    usage = response.usage

    token_usage = TokenUsage(
        prompt_tokens=(usage.prompt_tokens if usage is not None else 0),
        completion_tokens=(usage.completion_tokens if usage is not None else 0),
        total_tokens=(usage.total_tokens if usage is not None else 0),
    )

    content = response.choices[0].message.content

    if not content:
        raise SQLGenerationError("大模型SQL修复返回内容为空")

    parsed_content = extract_json_object(content)

    try:
        repaired_sql = GeneratedSQL.model_validate(parsed_content)

    except ValidationError as exc:
        raise SQLGenerationError("大模型SQL修复结果缺少sql或explanation字段") from exc

    return (
        repaired_sql,
        token_usage,
    )


def generate_sql(
    question: str,
    schema_text: str,
) -> tuple[
    GeneratedSQL,
    TokenUsage,
]:
    client = get_llm_client()

    messages = build_sql_generation_prompt(
        question=question,
        schema_text=schema_text,
    )

    try:
        response = client.chat.completions.create(
            model=settings.llm_model,
            messages=messages,
            temperature=0,
            max_tokens=800,
        )

    except RateLimitError as exc:
        logger.warning(
            "SQL generation rate limited: "
            "model=%s, status_code=%s",
            settings.llm_model,
            exc.status_code,
        )

        raise SQLGenerationError(
            "大模型请求受到限流，请检查模型额度"
        ) from exc

    except NotFoundError as exc:
        logger.error(
            "SQL generation model not found: "
            "model=%s, status_code=%s",
            settings.llm_model,
            exc.status_code,
        )

        raise SQLGenerationError(
            "当前SQL生成模型不可用或路由不存在"
        ) from exc

    except APITimeoutError as exc:
        logger.warning(
            "SQL generation timeout: model=%s",
            settings.llm_model,
        )

        raise SQLGenerationError("大模型请求超时，请稍后重试") from exc

    except APIConnectionError as exc:
        logger.warning(
            "SQL generation connection failed: model=%s",
            settings.llm_model,
        )

        raise SQLGenerationError("无法连接大模型服务，请检查网络") from exc

    except APIError as exc:
        logger.error(
            "SQL Generation API failed: "
            "error_type=%s, status_code=%s, model=%s",
            type(exc).__name__,
            getattr(exc, "status_code", None),
            settings.llm_model,
        )

        raise SQLGenerationError("大模型服务调用失败") from exc

    usage = response.usage

    token_usage = TokenUsage(
        prompt_tokens=(usage.prompt_tokens if usage is not None else 0),
        completion_tokens=(usage.completion_tokens if usage is not None else 0),
        total_tokens=(usage.total_tokens if usage is not None else 0),
    )

    content = response.choices[0].message.content

    if not content:
        raise SQLGenerationError("大模型返回内容为空")

    parsed_content = extract_json_object(content)

    try:
        generated_sql = GeneratedSQL.model_validate(parsed_content)
    except ValidationError as exc:
        raise SQLGenerationError("大模型返回内容缺少sql或explanation字段") from exc
    return (
        generated_sql,
        token_usage,
    )
