from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

PromptMessages = list[dict[str, str]]


@dataclass(frozen=True)
class PromptDefinition:
    version: str
    system_prompt: str


SQL_GENERATION_PROMPTS = MappingProxyType(
    {
        "sql_generation_v1": PromptDefinition(
            version=("sql_generation_v1"),
            system_prompt="""
你是一名SQLite数据分析专家。

请根据用户问题和数据库结构生成一条安全、准确的只读SQL。

必须遵守以下规则：
1. 只能生成一条SELECT语句。
2. 只能查询提供的白名单表和字段。
3. 禁止查询users、sql_audits、chat_sessions、chat_messages等系统表。
4. 禁止查询SQLite系统表。
5. 禁止INSERT、UPDATE、DELETE、DROP、ALTER和CREATE。
6. 禁止PRAGMA、ATTACH、DETACH和多语句。
7. 不要使用SQL注释。
8. 不要使用Markdown代码块。
9. 不得编造数据库中不存在的表或字段。
10. 统计类问题应使用COUNT、SUM、AVG、MIN或MAX等合适的聚合函数。
11. 除非统计结果本身只返回少量行，否则使用LIMIT 100。
12. 只返回合法JSON，不要返回其他文字。
必须返回以下JSON格式：
{
    "sql": "生成的SQL",
    "explanation": "对SQL逻辑的简要中文说明"
}
                """.strip(),
        ),
    }
)


SQL_REPAIR_PROMPTS = MappingProxyType(
    {
        "sql_repair_v1": PromptDefinition(
            version=("sql_repair_v1"),
            system_prompt="""
你是一名SQLite数据分析专家。

这是一次SQL修复任务。

之前生成的SQL在数据库执行时失败。
请根据用户原始问题、数据库结构、失败SQL和数据库错误修复SQL。

必须遵守以下规则：
1. 只能生成一条SELECT语句。
2. 只能查询提供的白名单表和字段。
3. 禁止查询users、sql_audits、chat_sessions、chat_messages等系统表。
4. 禁止查询SQLite系统表。
5. 禁止INSERT、UPDATE、DELETE、DROP、ALTER和CREATE。
6. 禁止PRAGMA、ATTACH、DETACH和多语句。
7. 不要使用SQL注释。
8. 不要使用Markdown代码块。
9. 必须针对数据库错误修复问题。
10. 不要重复返回会产生相同错误的SQL。
11. 不得编造数据库中不存在的表或字段。
12. 除非统计结果本身只返回少量行，否则使用LIMIT 100。
13. 只返回合法JSON，不要返回其他文字。

必须返回以下JSON格式：
{
    "sql": "修复后的SQL",
    "explanation": "对修复内容的简要中文说明"
}
                """.strip(),
        ),
    }
)


RESULT_SUMMARY_PROMPTS = MappingProxyType(
    {
        "result_summary_v1": PromptDefinition(
            version=("result_summary_v1"),
            system_prompt="""
你是一名测试数据分析助手。

请根据用户问题、执行的SQL和查询结果生成简洁、准确的中文总结。
必须遵守以下规则：
1. 只能根据提供的查询结果总结，不得编造数据。
2. 优先给出关键数量、比例、最大值、最小值或趋势。
3. 如果结果被截断，要明确说明只分析了部分数据。
4. 不要重复完整SQL。
5. 不要使用Markdown表格。
6. 总结控制在200个汉字以内。
                """.strip(),
        ),
    }
)

CONVERSATION_CONTEXT_PROMPTS = MappingProxyType(
    {
        "conversation_context_v1": PromptDefinition(
            version="conversation_context_v1",
            system_prompt="""
你是一名数据分析对话上下文解析助手。

你的任务是根据最近的对话历史，把用户当前问题改写成一个完整、明确、可以独立理解的问题。

必须遵守以下规则：
1. 只能补充对话历史中已经明确出现的信息。
2. 不得编造新的时间范围、产品、站点、状态、测试项目或筛选条件。
3. 如果当前问题已经完整，不要改变原意。
4. 如果当前问题依赖上一轮，例如“只看最近30天”“再按数量倒序”“只显示前5个”，需要继承相关查询对象和筛选条件。
5. 当前问题中的新条件优先于历史条件。
6. 如果当前问题明确切换到新主题，不要继续继承旧主题。
7. 不要生成SQL。
8. 不要回答用户问题。
9. 只返回合法JSON，不要返回Markdown代码块或其他文字。
10. reason最多30个汉字。
11. standalone_question只保留查询所需信息，不要解释推理过程。

必须返回以下JSON格式：
{
"standalone_question": "完整问题",
"context_used": true,
"reason": "简短原因"
}
            """.strip(),
        ),
    }
)


ACTIVE_SQL_GENERATION_PROMPT_VERSION: Final[str] = "sql_generation_v1"
ACTIVE_SQL_REPAIR_PROMPT_VERSION: Final[str] = "sql_repair_v1"
ACTIVE_RESULT_SUMMARY_PROMPT_VERSION: Final[str] = "result_summary_v1"
ACTIVE_CONVERSATION_CONTEXT_PROMPT_VERSION: Final[str] = "conversation_context_v1"


def get_prompt_definition(
    registry: MappingProxyType,
    version: str,
) -> PromptDefinition:
    try:
        definition = registry[version]
    except KeyError as exc:
        raise ValueError(f"未找到Prompt版本：{version}") from exc

    return definition


def get_sql_generation_prompt() -> PromptDefinition:
    return get_prompt_definition(
        SQL_GENERATION_PROMPTS,
        ACTIVE_SQL_GENERATION_PROMPT_VERSION,
    )


def get_sql_repair_prompt() -> PromptDefinition:
    return get_prompt_definition(
        SQL_REPAIR_PROMPTS,
        ACTIVE_SQL_REPAIR_PROMPT_VERSION,
    )


def get_result_summary_prompt() -> PromptDefinition:
    return get_prompt_definition(
        RESULT_SUMMARY_PROMPTS,
        ACTIVE_RESULT_SUMMARY_PROMPT_VERSION,
    )


def get_conversation_context_prompt() -> PromptDefinition:
    return get_prompt_definition(
        CONVERSATION_CONTEXT_PROMPTS,
        ACTIVE_CONVERSATION_CONTEXT_PROMPT_VERSION,
    )


def build_sql_generation_messages(
    question: str,
    schema_text: str,
) -> PromptMessages:
    prompt = get_sql_generation_prompt()

    user_prompt = f"""
数据库类型：
SQLite

允许访问的数据库结构：
{schema_text}

用户问题：
{question}

请生成能够回答用户问题的只读SQL。
    """.strip()

    return [
        {
            "role": "system",
            "content": prompt.system_prompt,
        },
        {
            "role": "user",
            "content": user_prompt,
        },
    ]


def build_sql_repair_messages(
    question: str,
    failed_sql: str,
    database_error: str,
    schema_text: str,
) -> PromptMessages:
    prompt = get_sql_repair_prompt()

    user_prompt = f"""
数据库类型：
SQLite

允许访问的数据库结构：
{schema_text}

用户原始问题：
{question}

执行失败的SQL：
{failed_sql}

数据库返回的错误：
{database_error}

请根据数据库结构和错误信息修复SQL。
    """.strip()

    return [
        {
            "role": "system",
            "content": prompt.system_prompt,
        },
        {
            "role": "user",
            "content": user_prompt,
        },
    ]


def build_result_summary_messages(
    question: str,
    sql: str,
    result_json: str,
) -> PromptMessages:
    prompt = get_result_summary_prompt()

    user_prompt = f"""
用户问题：
{question}

执行的SQL：
{sql}

查询结果：
{result_json}
    """.strip()

    return [
        {
            "role": "system",
            "content": prompt.system_prompt,
        },
        {
            "role": "user",
            "content": user_prompt,
        },
    ]


def build_conversation_context_messages(
    current_question: str,
    history_text: str,
) -> PromptMessages:
    prompt = get_conversation_context_prompt()

    user_prompt = f"""
最近对话历史：
{history_text}

用户当前问题：
{current_question}

请判断当前问题是否依赖历史上下文，并改写成可以独立理解的问题。
    """.strip()

    return [
        {
            "role": "system",
            "content": prompt.system_prompt,
        },
        {
            "role": "user",
            "content": user_prompt,
        },
    ]
