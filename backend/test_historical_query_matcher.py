from app.db.session import SessionLocal
from app.services.historical_query_matcher import (
    HistoricalQueryCandidate,
    check_query_compatibility,
    match_historical_queries,
    normalize_question,
    find_similar_historical_queries,
)


TEST_HISTORY = [
    (
        1,
        "统计每个产品的失败数量",
        (
            "SELECT product, COUNT(*) AS failure_count "
            "FROM test_results "
            "WHERE status = 'FAIL' "
            "GROUP BY product"
        ),
    ),
    (
        2,
        "统计最近30天每个产品的失败数量",
        (
            "SELECT product, COUNT(*) AS failure_count "
            "FROM test_results "
            "WHERE status = 'FAIL' "
            "AND test_time >= datetime('now', '-30 days') "
            "GROUP BY product"
        ),
    ),
    (
        3,
        "统计最近90天每个产品的失败数量",
        (
            "SELECT product, COUNT(*) AS failure_count "
            "FROM test_results "
            "WHERE status = 'FAIL' "
            "AND test_time >= datetime('now', '-90 days') "
            "GROUP BY product"
        ),
    ),
    (
        4,
        "统计每个产品的测试数量",
        (
            "SELECT product, COUNT(*) AS test_count "
            "FROM test_results "
            "GROUP BY product"
        ),
    ),
    (
        5,
        "统计每个产品的平均测试时长",
        (
            "SELECT product, AVG(duration_seconds) "
            "AS avg_duration "
            "FROM test_results "
            "GROUP BY product"
        ),
    ),
(
    6,
    "统计每个站点的测试数量",
    (
        "SELECT station, COUNT(*) AS test_count "
        "FROM test_results "
        "GROUP BY station"
    ),
),
]


candidates = [
    HistoricalQueryCandidate(
        audit_id=audit_id,
        original_question=question,
        normalized_question=normalize_question(
            question
        ),
        sql_text=sql_text,
    )
    for audit_id, question, sql_text in TEST_HISTORY
]


Test_CASES = [
    "统计每个产品的失败数量",
    "各产品分别有多少次测试失败？",
    "统计最近30天每个产品的失败数量",
    "统计最近90天每个产品的失败数量",
    "统计每个产品的测试数量",
    "统计每个产品的平均测试时长",
    "统计每个站点的测试数量",
    "统计最近30天每个产品的失败数量，按数量降序",
]


def run_tests() -> None:
    for question in Test_CASES:
        print("\n" + "=" * 60)
        print("CURRENT QUESTION:", question)

        result = match_historical_queries(
            current_question=question,
            candidates=candidates,
            top_k=3,
            similarity_threshold=0.60,
        )

        print("MATCHED:", result.matched)

        for match in result.candidates:
            compatible, reason = (
                check_query_compatibility(
                    question,
                    match.historical_question,
                )
            )
            
            print("-" * 40)
            print(
                "AUDIT ID:",
                match.audit_id,
            )
            print(
                "HISTORY:",
                match.historical_question,
            )
            print(
                "SCORE:",
                match.similarity_score,
            )
            print(
                "EXACT:",
                match.exact_match,
            )
            print(
                "COMPATIBLE:",
                compatible,
            )
            print(
                "REASON:",
                reason,
            )
            print(
                "AUTO REUSE:",
                match.eligible_for_reuse,
            )


def test_exact_match() -> None:
    result = match_historical_queries(
        current_question="统计每个产品的失败数量",
        candidates=candidates,
    )

    assert result.matched
    assert result.best_match is not None
    assert result.best_match.audit_id == 1
    assert result.best_match.exact_match
    assert result.best_match.similarity_score == 1.0


def test_time_condition_difference() -> None:
    compatible, reason = check_query_compatibility(
        "统计最近30天每个产品的失败数量",
        "统计最近90天每个产品的失败数量",
    )

    assert not compatible
    assert reason == "时间条件不同"


def test_metric_difference() -> None:
    compatible, reason = check_query_compatibility(
        "统计每个产品的测试数量",
        "统计每个产品的平均测试时长",
    )

    assert not compatible
    assert reason == "统计指标不同或无法确认一致"


def test_dimension_difference() -> None:
    compatible, reason = check_query_compatibility(
        "统计每个产品的测试数量",
        "统计每个站点的测试数量",
    )

    assert not compatible
    assert reason == "分组维度不同或无法确认一致"


def test_no_auto_reuse() -> None:
    result = match_historical_queries(
        current_question="统计每个产品的失败数量",
        candidates=candidates,
    )

    assert all(
        not item.eligible_for_reuse
        for item in result.candidates
    )


def test_empty_history() -> None:
    result = match_historical_queries(
        current_question="统计每个产品的失败数量",
        candidates=[],
    )

    assert not result.matched
    assert result.best_match is None
    assert result.candidates == []

def test_synonym_match() -> None:
    result = match_historical_queries(
        current_question="各产品分别有多少次测试失败？",
        candidates=candidates,
        top_k=3,
        similarity_threshold=0.06,
    )

    assert result.matched, (
        "统一表达未找到候选"
    )

    assert result.best_match is not None

    assert result.best_match.audit_id == 1, ("同义表达TOP1匹配错误")

    assert result.best_match.eligible_for_reuse is False


def test_synonym_normalization() -> None:
    current = normalize_question(
        "各产品分别有多少次测试失败？"
    )

    historical = normalize_question(
        "统计每个产品的失败数量"
    )

    assert current ==historical, (
        f"标准化不一致：{current} != {historical}"
    )

def run_assertion_tests() -> None:
    test_exact_match()
    test_time_condition_difference()
    test_metric_difference()
    test_dimension_difference()
    test_no_auto_reuse()
    test_empty_history()
    test_synonym_match()
    test_synonym_normalization()

    print("\nALL ASSERTION TESTS PASSED")


def test_real_history() -> None:
    db = SessionLocal()

    try:
        result = find_similar_historical_queries(
            db=db,
            user_id=2,
            current_question="统计每个产品的测试数量",
            top_k=5,
            history_limit=500,
            similarity_threshold=0.70,
        )

        print("\nREAL HISTORY MATCH")

        print(
            "MATCHED:",
            result.matched,
        )

        for match in result.candidates:
            print("-" * 40)
            print(
                "AUDIT ID:",
                match.audit_id,
            )
            print(
                "QUESTION:",
                match.historical_question,
            )
            print(
                "SCORE:",
                match.similarity_score,
            )
            print(
                "SQL:",
                match.candidate_sql,
            )
            print(
                "REUSE:",
                match.eligible_for_reuse,
            )

    finally:
        db.close()


if __name__ == "__main__":
    run_tests()
    run_assertion_tests()
    test_real_history()


