import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.sql_audit import SQLAudit

DEFAULT_HISTORY_LIMIT = 500
DEFAULT_TOP_K = 5
DEFAULT_SIMILARITY_THRESHOLD = 0.70


class HistoricalQueryLike(Protocol):
    id: int
    question: str
    sql_text: str


@dataclass(frozen=True)
class HistoricalQueryCandidate:
    audit_id: int
    original_question: str
    normalized_question: str
    sql_text: str


@dataclass(frozen=True)
class HistoricalQueryMatch:
    audit_id: int
    historical_question: str
    candidate_sql: str
    similarity_score: float
    exact_match: bool
    eligible_for_reuse: bool
    rejection_reason: str | None


@dataclass(frozen=True)
class HistoricalQueryMatchResult:
    current_question: str
    normalized_question: str
    matched: bool
    best_match: HistoricalQueryMatch | None
    candidates: list[HistoricalQueryMatch]


# 只处理比较明确的同义表达。
# 不在这里进行复杂语义推断。
NORMALIZATION_RULES = (
    # 查询维度
    (r"各个产品|各产品|每个产品", "每个产品"),
    (r"各个站点|各站点|每个站点", "每个站点"),
    # 失败状态
    (r"测试失败|失败测试|失败状态", "失败"),
    # 数量指标
    (r"失败次数|失败数量|失败记录数", "失败数量"),
    (r"测试次数|测试数量|测试记录数", "测试数量"),
    # 中文问句表达
    (r"分别有多少次测试失败", "失败数量"),
    (r"有多少次测试失败", "失败数量"),
    (r"分别有多少次失败", "失败数量"),
    (r"有多少次失败", "失败数量"),
    # 其他数量表达
    (r"分别有多少次|分别有多少条","数量"),
    # 排序
    (r"从高到底|由高到底|降序排列|倒序排列", "降序"),
    (r"从低到高|由低到高|升序排列", "升序"),
    # 时间
    (r"最近三十天|近三十天", "最近30天"),
    (r"最近九十天|近九十天", "最近90天")
)


def normalize_question(
    question: str,
) -> str:
    if not question:
        return ""

    normalized = unicodedata.normalize(
        "NFKC",
        question,
    ).strip().lower()

    normalized = re.sub(
        r"\s+",
        "",
        normalized,
    )

    normalized = re.sub(
        r"[，。！？、；：,.!?;:]",
        "",
        normalized,
    )

    for pattern, replacement in NORMALIZATION_RULES:
        normalized = re.sub(
            pattern,
            replacement,
            normalized,
        )

    # 删除不改变统计语义的常见表达
    normalized = re.sub(
        r"^(请|帮我|帮忙|麻烦)?(统计|查询|查看|列出|显示)",
        "",
        normalized,
    )

    normalized = re.sub(
        r"分别|各自",
        "",
        normalized,
    )

    normalized = re.sub(
        r"(每个产品|每个站点)的(?=失败数量|测试数量)",
        r"\1",
        normalized,
    )

    return normalized


def build_character_ngrams(
    text: str,
    min_n: int = 2,
    max_n: int = 3,
) -> list[str]:
    if not text:
        return []

    tokens: list[str] = []

    for n in range(min_n, max_n + 1):
        if len(text) < n:
            continue

        for index in range(len(text) - n + 1):
            tokens.append(
                text[index:index + n]
            )

    return tokens


def build_tfidf_vectors(
    documents: list[str],
) -> list[dict[str, float]]:
    tokenized_documents = [
        build_character_ngrams(document)
        for document in documents
    ]

    document_count = len(documents)

    document_frequency: Counter[str] = Counter()

    for tokens in tokenized_documents:
        document_frequency.update(set(tokens))

    vectors: list[dict[str, float]] = []

    for tokens in tokenized_documents:
        term_frequency = Counter(tokens)

        vector: dict[str, float] = {}

        total_terms = sum(term_frequency.values())

        if total_terms == 0:
            vectors.append(vector)
            continue

        for term, count in term_frequency.items():
            tf = count / total_terms

            idf = math.log(
                (1 + document_count)
                / (1 + document_frequency[term])
            ) + 1

            vector[term] = tf * idf

        vectors.append(vector)

    return vectors


def cosine_similarity(
    vector_a: dict[str, float],
    vector_b: dict[str, float],
) -> float:
    if not vector_a or not vector_b:
        return 0.0

    common_terms = (
        vector_a.keys()
        & vector_b.keys()
    )

    dot_product = sum(
        vector_a[term] * vector_b[term]
        for term in common_terms
    )

    norm_a = math.sqrt(
        sum(value * value for value in vector_a.values())
    )

    norm_b = math.sqrt(
        sum(value * value for value in vector_b.values())
    )

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot_product / (norm_a * norm_b)


def extract_time_condition(
    question: str,
) -> str | None:
    match = re.search(
        r"(?:最近|近)(\d+)(天|日|周|个月|月|年)",
        question,
    )

    if match:
        return (
            f"{match.group(1)}"
            f"{match.group(2)}"
        )

    return None


def extract_limit_condition(
    question: str,
) -> int | None:
    match = re.search(
        r"(?:前|top)(\d+)(?:个|条|名)?",
        question,
        flags=re.IGNORECASE,
    )

    if match:
        return int(match.group(1))

    return None


def extract_sort_direction(
    question: str,
) -> str | None:
    if "升序" in question:
        return "ASC"

    if "降序" in question:
        return "DESC"

    return None


def extract_metric(
    question: str,
) -> str | None:
    if (
        "平均" in question
        and (
            "时长" in question
            or "时间" in question
        )
    ):
        return "average_duration"

    if "失败" in question and "数量" in question:
        return "failure_count"

    if "失败率" in question:
        return "failure_rate"

    if "测试数量" in question:
        return "test_count"

    return None


def extract_group_dimension(
    question: str,
) -> str | None:
    if "产品" in question:
        return "product"

    if "站点" in question:
        return "station"

    if "测试项目" in question:
        return "test_item"

    return None


def check_query_compatibility(
    current_question: str,
    historical_question: str,
) -> tuple[bool, str | None]:
    current = normalize_question(current_question)
    historical = normalize_question(historical_question)

    current_metric = extract_metric(current)
    historical_metric = extract_metric(historical)

    if (
        current_metric is None
        or historical_metric is None
        or current_metric != historical_metric
    ):
        return False, "统计指标不同或无法确认一致"

    current_dimension = extract_group_dimension(current)
    historical_dimension = extract_group_dimension(historical)

    if (
        current_dimension is None
        or historical_dimension is None
        or current_dimension != historical_dimension
    ):
        return False, "分组维度不同或无法确认一致"

    current_time = extract_time_condition(current)
    historical_time = extract_time_condition(historical)

    if current_time != historical_time:
        return False, "时间条件不同"

    current_limit = extract_limit_condition(current)
    historical_limit = extract_limit_condition(historical)

    if current_limit != historical_limit:
        return False, "Top N 条件不同"

    current_sort = extract_sort_direction(current)
    historical_sort = extract_sort_direction(historical)

    if current_sort != historical_sort:
        return False, "排序方向不同"

    return True, None


def load_historical_queries(
    db: Session,
    user_id: int,
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> list[HistoricalQueryCandidate]:
    if limit < 1:
        raise ValueError("limit必须大于等于1")

    statement = (
        select(SQLAudit)
        .where(
            SQLAudit.user_id == user_id,
            SQLAudit.execution_success.is_(True),
            SQLAudit.validation_passed.is_(True),
            SQLAudit.question.is_not(None),
            SQLAudit.sql_text.is_not(None),
        )
        .order_by(
            SQLAudit.created_at.desc(),
            SQLAudit.id.desc(),
        )
        .limit(limit)
    )

    audits = db.scalars(statement).all()

    candidates: list[HistoricalQueryCandidate] = []

    seen_keys: set[tuple[str, str]] = set()

    for audit in audits:
        question = (
            audit.resolved_question
            or audit.question
        )

        if not question or not question.strip():
            continue

        sql_text = audit.sql_text

        if not sql_text or not sql_text.strip():
            continue

        normalized_question = normalize_question(question)
        normalized_sql = " ".join(
            sql_text.strip().split()
        ).rstrip(";")

        dedup_key = (
            normalized_question,
            normalized_sql,
        )

        if dedup_key in seen_keys:
            continue

        seen_keys.add(dedup_key)

        candidates.append(
            HistoricalQueryCandidate(
                audit_id=audit.id,
                original_question=question,
                normalized_question=normalized_question,
                sql_text=sql_text,
            )
        )

    return candidates


def match_historical_queries(
    current_question: str,
    candidates: list[HistoricalQueryCandidate],
    top_k: int = DEFAULT_TOP_K,
    similarity_threshold: float = (
        DEFAULT_SIMILARITY_THRESHOLD
    ),
) -> HistoricalQueryMatchResult:
    if top_k < 1:
        raise ValueError("top_k必须大于等于1")

    if not 0 <= similarity_threshold <= 1:
        raise ValueError(
            "similarity_threshold必须在0到1之间"
        )

    normalized_current = normalize_question(
        current_question
    )

    if not normalized_current:
        raise ValueError("current_question不能为空")

    if not candidates:
        return HistoricalQueryMatchResult(
            current_question=current_question,
            normalized_question=normalized_current,
            matched=False,
            best_match=None,
            candidates=[],
        )

    documents = [
        normalized_current,
        *[
            candidate.normalized_question
            for candidate in candidates
        ],
    ]

    vectors = build_tfidf_vectors(documents)

    current_vector = vectors[0]

    matches: list[HistoricalQueryMatch] = []

    for candidate,vector in zip(
        candidates,
        vectors[1:],
        strict=True,
    ):
        exact_match = (
            normalized_current
            == candidate.normalized_question
        )

        similarity = (
            1.0
            if exact_match
            else cosine_similarity(
                current_vector,
                vector,
            )
        )

        if similarity < similarity_threshold:
            continue

        compatible,reason = (
            check_query_compatibility(
                current_question,
                candidate.original_question,
            )
        )

        # 阶段1不授权SQL自动复用。
        # 这里只表示查询条件检查是否通过。
        matches.append(
            HistoricalQueryMatch(
                audit_id=candidate.audit_id,
                historical_question=(
                    candidate.original_question
                ),
                candidate_sql=candidate.sql_text,
                similarity_score=round(
                    similarity,
                    4,
                ),
                exact_match=exact_match,
                eligible_for_reuse=False,
                rejection_reason=(
                    reason
                    if not compatible
                    else "阶段1仅推荐候选，不允许自动复用"
                ),
            )
        )

    matches.sort(
        key=lambda item:(
            item.similarity_score,
            item.exact_match,
        ),
        reverse=True,
    )

    selected_matches = matches[:top_k]

    return HistoricalQueryMatchResult(
        current_question=current_question,
        normalized_question=normalized_current,
        matched=bool(selected_matches),
        best_match=(
            selected_matches[0]
            if selected_matches
            else None
        ),
        candidates=selected_matches,
    )


def find_similar_historical_queries(
    db: Session,
    user_id: int,
    current_question: str,
    top_k: int = DEFAULT_TOP_K,
    history_limit: int = DEFAULT_HISTORY_LIMIT,
    similarity_threshold: float = (
        DEFAULT_SIMILARITY_THRESHOLD
    ),
) -> HistoricalQueryMatchResult:
    candidates = load_historical_queries(
        db=db,
        user_id=user_id,
        limit=history_limit,
    )

    return match_historical_queries(
        current_question=current_question,
        candidates=candidates,
        top_k=top_k,
        similarity_threshold=similarity_threshold,
    )



