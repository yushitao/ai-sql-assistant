from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.services import ai_query_service as service
from app.services.sql_reuse_validator import SQLReuseDecision

SAFE_SQL = (
    "SELECT product, COUNT(*) AS test_count "
    "FROM test_results "
    "GROUP BY product LIMIT 100"
)

GENERATED_SQL = (
    "SELECT station, COUNT(*) AS test_count "
    "FROM test_results "
    "GROUP BY station LIMIT 100"
)

REPAIRED_SQL = (
    "SELECT product, COUNT(*) AS test_count "
    "FROM test_results "
    "GROUP BY product ORDER BY product LIMIT 100"
)


def make_usage(
    prompt: int = 0,
    completion: int = 0,
) -> service.TokenUsage:
    return service.TokenUsage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=prompt + completion,
    )


def make_reuse_decision(
    reused: bool,
) -> SQLReuseDecision:
    return SQLReuseDecision(
        reused=reused,
        sql_text=SAFE_SQL if reused else None,
        source_audit_id=82 if reused else None,
        similarity_score=1.0 if reused else None,
        reason=None if reused else "没有符合要求的历史SQL",
    )


@pytest.fixture
def mock_environment(monkeypatch):
    db = MagicMock()
    db.get_bind.return_value = MagicMock()

    # 1. Context Resolver
    context_result = SimpleNamespace(
        original_question="统计每个产品的测试数量",
        standalone_question="统计每个产品的测试数量",
        context_used=False,
        context_message_count=0,
        prompt_version="conversation_context_v1",
    )

    context_mock = MagicMock(
        return_value=(
            context_result,
            make_usage(),
        )
    )

    monkeypatch.setattr(
        service,
        "resolve_conversation_context",
        context_mock,
    )

    # 2. Schema 获取
    schema_mock = MagicMock(
        return_value={"test_results": {}}
    )

    monkeypatch.setattr(
        service,
        "get_allowed_database_schema",
        schema_mock,
    )

    # 3. Schema Selector
    selection = SimpleNamespace(
        selected_tables=["test_results"],
        schema_data={"test_results": {}},
        table_scores={"test_results": 10},
        used_fallback=False,
    )

    selector_mock = MagicMock(
        return_value=selection
    )

    monkeypatch.setattr(
        service,
        "select_relevant_schema",
        selector_mock,
    )

    monkeypatch.setattr(
        service,
        "format_schema_for_llm",
        MagicMock(return_value="TEST SCHEMA"),
    )

    # 4. 历史候选
    history_mock = MagicMock(
        return_value=SimpleNamespace(
            candidates=[]
        )
    )

    monkeypatch.setattr(
        service,
        "find_similar_historical_queries",
        history_mock,
    )

    # 5. 默认不复用
    reuse_mock = MagicMock(
        return_value=make_reuse_decision(False)
    )

    monkeypatch.setattr(
        service,
        "select_reusable_sql",
        reuse_mock,
    )

    # 6. SQL Generator
    generator_mock = MagicMock(
        return_value=(
            SimpleNamespace(
                sql=GENERATED_SQL,
                explanation="Mock生成SQL",
            ),
            make_usage(100,50),
        )
    )

    monkeypatch.setattr(
        service,
        "generate_sql",
        generator_mock,
    )

    # 7. SQL Validator
    validator_mock = MagicMock(
        return_value=SimpleNamespace(
            valid=True,
            message="SQL安全校验通过",
        )
    )

    monkeypatch.setattr(
        service,
        "validate_readonly_sql",
        validator_mock,
    )

    # 8. SQL Executor
    execution_mock = MagicMock(
        return_value=SimpleNamespace(
            columns=["product", "test_count"],
            rows=[
                {"product": "product-A", "test_count": 2}
            ],
            row_count=1,
            execution_time_ms=1.5,
            truncated=False,
        )
    )

    monkeypatch.setattr(
        service,
        "execute_readonly_sql",
        execution_mock,
    )

    # 9. SQL Repair
    repair_mock = MagicMock(
        return_value=(
            SimpleNamespace(
                sql=REPAIRED_SQL,
                explanation="Mock修复SQL",
            ),
            make_usage(60, 30),
        )
    )

    monkeypatch.setattr(
        service,
        "repair_sql",
        repair_mock,
    )

    # 10. Result Summary
    summary_mock = MagicMock(
        return_value=(
            "查询成功，共返回1条记录",
            make_usage(40,20),
        )
    )

    monkeypatch.setattr(
        service,
        "summarize_query_result",
        summary_mock,
    )

    return SimpleNamespace(
        db=db,
        context=context_mock,
        schema=schema_mock,
        selector=selector_mock,
        history=history_mock,
        reuse=reuse_mock,
        generator=generator_mock,
        validator=validator_mock,
        execution=execution_mock,
        repair=repair_mock,
        summary=summary_mock,
    )

def test_reuse_hit_skips_generation(
    mock_environment,
):
    env = mock_environment

    env.reuse.return_value = make_reuse_decision(True)

    result, usage = service.process_ai_query(
        db=env.db,
        question="统计每个产品的测试数量",
        user_id=2,
    )

    # 必须执行历史匹配
    env.history.assert_called_once()

    # 必须执行复用资格判断
    env.reuse.assert_called_once()

    # 复用命中后不能调用SQL Generator
    env.generator.assert_not_called()

    # 必须重新执行SQL
    env.execution.assert_called_once()

    # 必须执行安全校验
    env.validator.assert_called()

    # 仍然生成结果汇总
    env.summary.assert_called_once()

    assert result.generated_sql == SAFE_SQL
    assert result.row_count == 1

    # 只有Summary消耗Token
    assert usage.prompt_tokens == 40
    assert usage.completion_tokens == 20
    assert usage.total_tokens == 60

    assert result.sql_reuse_attempted is True
    assert result.sql_reused is True
    assert result.sql_reuse_source_audit_id == 82
    assert result.sql_reuse_similarity_score == 1.0
    assert result.sql_reuse_fallback_reason is None

def test_reuse_miss_calls_generator(
    mock_environment,
):
    env = mock_environment

    env.reuse.return_value = make_reuse_decision(False)

    result, usage = service.process_ai_query(
        db=env.db,
        question="统计每个产品的测试数量",
        user_id =2,
    )

    env.generator.assert_called_once()
    env.execution.assert_called_once()
    env.summary.assert_called_once()

    assert result.generated_sql == GENERATED_SQL

    # SQL Generation: 100 + 50
    # Summary: 40 + 20
    assert usage.prompt_tokens == 140
    assert usage.completion_tokens == 70
    assert usage.total_tokens == 210

    assert result.sql_reuse_attempted is True
    assert result.sql_reused is False
    assert result.sql_reuse_source_audit_id is None
    assert result.sql_reuse_similarity_score is None
    assert result.sql_reuse_fallback_reason == "no_candidate"

def test_reuse_validation_failure_fallback(
    mock_environment,
):
    env = mock_environment

    env.reuse.return_value = make_reuse_decision(True)

    env.validator.side_effect = [
        SimpleNamespace(
            valid=False,
            message="SQL安全校验失败",
        ),
        SimpleNamespace(
            valid=True,
            message="SQL安全校验通过",
        ),
        SimpleNamespace(
            valid=True,
            message="SQL安全校验通过",
        ),
    ]

    result, usage = service.process_ai_query(
        db=env.db,
        question="统计每个产品的测试数量",
        user_id=2,
    )

    # 复用失败后必须调用SQL Generator
    env.generator.assert_called_once()

    # 最终执行新生成的SQL
    assert result.generated_sql == GENERATED_SQL

    # 不应触发SQL Repair
    env.repair.assert_not_called()

    assert usage.total_tokens == 210

    assert result.sql_reuse_attempted is True
    assert result.sql_reused is False
    assert result.sql_reuse_source_audit_id is None
    assert result.sql_reuse_fallback_reason == "validation_failed"

def test_reuse_execution_failure_fallback(
    mock_environment,
):
    env = mock_environment

    env.reuse.return_value = make_reuse_decision(True)

    successful_execution = (
        env.execution.return_value
    )

    env.execution.side_effect = [
        SQLAlchemyError(
            "Mock历史SQL执行失败"
        ),
        successful_execution,
    ]

    result, usage = service.process_ai_query(
        db=env.db,
        question="统计每个产品的测试数量",
        user_id=2,
    )

    # 历史SQL执行失败一次
    # 回退生成SQL执行成功一次
    assert env.execution.call_count == 2

    # 只回退生成一次
    env.generator.assert_called_once()

    # 复用失败不应直接触发SQL Repair
    env.repair.assert_not_called()

    #数据库异常后应该回滚
    env.db.rollback.assert_called()

    assert result.generated_sql == GENERATED_SQL
    assert usage.total_tokens == 210

    assert result.sql_reuse_attempted is True
    assert result.sql_reused is False
    assert result.sql_reuse_source_audit_id is None
    assert result.sql_reuse_fallback_reason == "execution_failed"

def test_fallback_then_sql_repair(
    mock_environment,
):
    env = mock_environment

    env.reuse.return_value = make_reuse_decision(True)

    successful_execution = (
        env.execution.return_value
    )

    env.execution.side_effect = [
        SQLAlchemyError(
            "历史SQL执行失败"
        ),
        SQLAlchemyError(
            "重新生成SQL执行失败"
        ),
        successful_execution,
    ]

    result, usage = service.process_ai_query(
        db=env.db,
        question="统计每个产品的测试数量",
        user_id=2,
    )

    assert env.execution.call_count == 3

    # 历史复用失败后生成一次
    env.generator.assert_called_once()

    # 新生成SQL失败后触发修复
    env.repair.assert_called_once()

    assert result.generated_sql == REPAIRED_SQL
    assert result.repair_count == 1

    # Generation: 150
    # Repair: 90
    # Summary: 60
    assert usage.total_tokens == 300

    assert result.sql_reuse_attempted is True
    assert result.sql_reused is False
    assert result.sql_reuse_fallback_reason == "execution_failed"
    assert result.repair_count == 1

def test_reuse_with_context_tokens(
    mock_environment,
):
    env = mock_environment

    env.reuse.return_value = make_reuse_decision(True)

    context_result = SimpleNamespace(
        original_question="只看最近90天",
        standalone_question="统计每个产品的测试数量",
        context_used=True,
        context_message_count=2,
        prompt_version="conversation_context_v1",
    )

    env.context.return_value = (
        context_result,
        make_usage(80, 40),
    )

    history = [
        SimpleNamespace(
            role="user",
            content="统计每个产品的测试数量",
        ),
        SimpleNamespace(
            role="assistant",
            content="已统计每个产品的测试数量",
        ),
    ]

    result, usage = service.process_ai_query(
        db=env.db,
        question="只看最近90天",
        conversation_history=history,
        user_id=2,
    )

    env.generator.assert_not_called()
    env.summary.assert_called_once()

    assert result.context_used is True
    assert result.context_message_count == 2

    assert result.context_prompt_tokens == 80
    assert result.context_completion_tokens == 40

    assert result.sql_reuse_attempted is True
    assert result.sql_reused is True
    assert result.sql_reuse_source_audit_id == 82

    assert result.context_total_tokens == 120

    # Context 120 + Summary 60
    assert usage.total_tokens == 180

def test_reuse_not_attempted_without_user(
    mock_environment,
):
    env = mock_environment

    result, _usage = service.process_ai_query(
        db=env.db,
        question="统计每个产品的测试数量",
        user_id=None,
    )

    env.history.assert_not_called()
    env.reuse.assert_not_called()
    env.generator.assert_called_once()

    assert result.sql_reuse_attempted is False
    assert result.sql_reused is False
    assert result.sql_reuse_source_audit_id is None
    assert result.sql_reuse_similarity_score is None
    assert result.sql_reuse_fallback_reason is None

