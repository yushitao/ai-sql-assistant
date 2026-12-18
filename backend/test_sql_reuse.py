from app.services.historical_query_matcher import (
    HistoricalQueryMatch,
)
from app.services.sql_reuse_validator import (
    select_reusable_sql,
    validate_sql_reuse,
)

SAFE_SQL = (
    "SELECT product, "
    "COUNT(*) AS test_count "
    "FROM test_results "
    "GROUP BY product "
    "LIMIT 100"
)


def make_candidate(
    audit_id: int,
    question: str,
    sql: str,
    exact_match: bool = True,
) -> HistoricalQueryMatch:
    return HistoricalQueryMatch(
        audit_id=audit_id,
        historical_question=question,
        candidate_sql=sql,
        similarity_score=(
            1.0 if exact_match else 0.8
        ),
        exact_match=exact_match,
        eligible_for_reuse=False,
        rejection_reason=None,
    )


def test_safe_reuse() -> None:
    result = validate_sql_reuse(
        current_question=(
            "统计每个产品的测试数量"
        ),
        historical_question=(
            "统计每个产品的测试数量"
        ),
        candidate_sql=SAFE_SQL,
        allowed_tables={"test_results"},
    )

    assert result.eligible
    assert result.validated_sql == SAFE_SQL


def test_different_question() -> None:
    result = validate_sql_reuse(
        current_question=(
            "统计每个产品的失败数量"
        ),
        historical_question=(
            "统计每个产品的测试数量"
        ),
        candidate_sql=SAFE_SQL,
        allowed_tables={"test_results"},
    )

    assert not result.eligible


def test_disallowed_table() -> None:
    result = validate_sql_reuse(
        current_question=(
            "统计每个产品的测试数量"
        ),
        historical_question=(
            "统计每个产品的测试数量"
        ),
        candidate_sql=SAFE_SQL,
        allowed_tables={"other_table"},
    )

    assert not result.eligible


def test_where_rejected() -> None:
    sql = (
        "SELECT product, "
        "COUNT(*) AS test_count "
        "FROM test_results "
        "WHERE status= 'FAIL' "
        "GROUP BY product "
        "LIMIT 100"
    )

    result = validate_sql_reuse(
        current_question=(
            "统计每个产品的测试数量"
        ),
        historical_question=(
            "统计每个产品的测试数量"
        ),
        candidate_sql=sql,
        allowed_tables={"test_results"},
    )

    assert not result.eligible


def test_order_by_rejected() -> None:
    sql = (
        "SELECT product, "
        "COUNT(*) AS test_count "
        "FROM test_results "
        "GROUP BY product "
        "ORDER BY test_count DESC "
        "LIMIT 100"
    )

    result = validate_sql_reuse(
        current_question=(
            "统计每个产品的测试数量"
        ),
        historical_question=(
            "统计每个产品的测试数量"
        ),
        candidate_sql=sql,
        allowed_tables={"test_results"},
    )

    assert not result.eligible


def test_candidate_fallback() -> None:
    candidates = [
        make_candidate(
            audit_id=81,
            question="统计每个产品的测试数量",
            sql=(
                "SELECT product, "
                "COUNT(*) AS test_count "
                "FROM test_results "
                "GROUP BY product "
                "ORDER BY test_count DESC "
                "LIMIT 100"
            ),
        ),
        make_candidate(
            audit_id=82,
            question="统计每个产品的测试数量",
            sql=SAFE_SQL,
        ),
    ]

    decision = select_reusable_sql(
        current_question=(
            "统计每个产品的测试数量"
        ),
        candidates=candidates,
        allowed_tables={"test_results"},
    )

    assert decision.reused
    assert decision.source_audit_id == 82
    assert decision.sql_text == SAFE_SQL


def test_no_candidate() -> None:
    decision = select_reusable_sql(
        current_question=(
            "统计每个产品的测试数量"
        ),
        candidates=[],
        allowed_tables={"test_results"},
    )

    assert not decision.reused
    assert decision.sql_text is None


def run_tests() -> None:
    test_safe_reuse()
    test_different_question()
    test_disallowed_table()
    test_where_rejected()
    test_order_by_rejected()
    test_candidate_fallback()
    test_no_candidate()

    print("ALL SQL REUSE TESTS PASSED")


if __name__ == "__main__":
    run_tests()

