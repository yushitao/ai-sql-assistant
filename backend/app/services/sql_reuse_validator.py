import re
from dataclasses import dataclass

from app.services.historical_query_matcher import (
    normalize_question,
)


@dataclass(frozen=True)
class SQLReuseValidationResult:
    eligible: bool
    reason: str | None
    validated_sql: str | None


# 阶段2首版仅支持明确的分组计数问题。
QUESTION_PATTERNS = {
    "product": re.compile(
        r"^每个产品测试数量$"
    ),
    "station": re.compile(
        r"^每个站点测试数量$"
    ),
}


# 只允许简单的单表分组计数。
# 不允许 WHERE、JOIN、CTE、子查询等结构。
SIMPLE_COUNT_SQL_PATTERN = re.compile(
    r"""
    ^SELECT\s+
    (?P<dimension>product|station)
    \s*,\s*
    COUNT\s*\(\s*\*\s*\)
    \s+AS\s+
    (?P<alias>test_count)
    \s+FROM\s+
    (?P<table>test_results)
    \s+GROUP\s+BY\s+
    (?P<group_dimension>product|station)
    \s+LIMIT\s+100
    \s*;?\s*$
    """,
    flags=re.IGNORECASE | re.VERBOSE,
)


def get_question_dimension(
    question: str,
) -> str | None:
    normalized = normalize_question(
        question
    )

    for dimension, pattern in (
        QUESTION_PATTERNS.items()
    ):
        if pattern.fullmatch(normalized):
            return dimension

    return None


def validate_sql_reuse(
    current_question: str,
    historical_question: str,
    candidate_sql: str,
    allowed_tables: set[str],
) -> SQLReuseValidationResult:

    current_normalized = normalize_question(
        current_question
    )

    historical_normalized = normalize_question(
        historical_question
    )

    # 1.必须是标准化后的精确匹配。
    if (
        current_normalized
        != historical_normalized
    ):
        return SQLReuseValidationResult(
            eligible=False,
            reason="当前问题与历史问题不完全等价",
            validated_sql=None,
        )

    # 2. 当前问题必须属于首版白名单。
    dimension = get_question_dimension(
        current_question
    )

    if dimension is None:
        return SQLReuseValidationResult(
            eligible=False,
            reason="查询类型暂不支持自动复用",
            validated_sql=None,
        )

    # 3. 严格匹配 SQL 结构。
    match = SIMPLE_COUNT_SQL_PATTERN.fullmatch(
        candidate_sql.strip()
    )

    if match is None:
        return SQLReuseValidationResult(
            eligible=False,
            reason="历史SQL结构不符合复用规则",
            validated_sql=None,
        )

    sql_dimension = (
        match.group("dimension").lower()
    )

    group_dimension = (
        match.group("group_dimension").lower()
    )

    table_name = (
        match.group("table").lower()
    )

    # 4. 检查统计维度。
    if (
        sql_dimension != dimension
        or group_dimension != dimension
    ):
        return SQLReuseValidationResult(
            eligible=False,
            reason="SQL统计维度与问题不一致",
            validated_sql=None,
        )

    # 5. 检查当前允许的数据表。
    normalized_allowed_tables = {
        table.lower()
        for table in allowed_tables
    }

    if table_name not in normalized_allowed_tables:
        return SQLReuseValidationResult(
            eligible=False,
            reason="历史SQL引用的数据表不在当前白名单",
            validated_sql=None,
        )

    return SQLReuseValidationResult(
        eligible=True,
        reason=None,
        validated_sql=candidate_sql.strip(),
    )


@dataclass(frozen=True)
class SQLReuseDecision:
    reused: bool
    sql_text: str | None
    source_audit_id: int | None
    similarity_score: float | None
    reason: str | None


def select_reusable_sql(
    current_question: str,
    candidates: list,
    allowed_tables: set[str],
) -> SQLReuseDecision:

    if not candidates:
        return SQLReuseDecision(
            reused=False,
            sql_text=None,
            source_audit_id=None,
            similarity_score=None,
            reason="没有历史候选",
        )

    for candidate in candidates:
        # 阶段2只考虑标准化精确匹配。
        if not candidate.exact_match:
            continue

        validation = validate_sql_reuse(
            current_question=current_question,
            historical_question=candidate.historical_question,
            candidate_sql=candidate.candidate_sql,
            allowed_tables=allowed_tables,
        )

        if not validation.eligible:
             continue

        return SQLReuseDecision(
            reused=True,
            sql_text=validation.validated_sql,
            source_audit_id=candidate.audit_id,
            similarity_score=candidate.similarity_score,
            reason=None,
        )

    return SQLReuseDecision(
        reused=False,
        sql_text=None,
        source_audit_id=None,
        similarity_score=None,
        reason="没有符合安全要求的历史SQL",
    )

