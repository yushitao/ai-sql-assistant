from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SQLAuditHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    question: str | None
    sql_text: str
    validation_passed: bool
    execution_success: bool
    row_count: int | None
    execution_time_ms: float | None
    error_message: str | None
    created_at: datetime


class SQLAuditResponse(BaseModel):
    id: int
    user_id: int
    username: str
    question: str | None
    sql_text: str
    validation_passed: bool
    execution_success: bool
    row_count: int
    execution_time_ms: float | None
    error_message: str | None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    repair_count: int = 0
    generation_prompt_version: str | None = None
    repair_prompt_version: str | None = None
    summary_prompt_version: str | None = None
    resolved_question: str | None = None
    context_attempted: bool | None = None
    context_used: bool | None = None
    context_message_count: int | None = None
    context_prompt_version: str | None = None
    context_prompt_tokens: int | None = None
    context_completion_tokens: int | None = None
    context_total_tokens: int | None = None
    sql_reuse_attempted: bool | None = None
    sql_reused: bool | None = None
    sql_reuse_source_audit_id: int | None = None
    sql_reuse_similarity_score: float | None = None
    sql_reuse_fallback_reason: str | None = None
    selected_tables: str | None = None
    selected_table_count: int | None = None
    schema_fallback_used: bool | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SQLAuditPageResponse(BaseModel):
    items: list[SQLAuditResponse]
    total: int
    limit: int
    offset: int


class SQLAuditStatsResponse(BaseModel):
    total: int
    success_count: int
    failure_count: int
    success_rate: float
    failure_rate: float
    avg_execution_time_ms: float
    like_count: int
    dislike_count: int
    satisfaction_rate: float


class SQLAuditTrendItem(BaseModel):
    date: str
    count: int


class SatisfactionTrendItem(BaseModel):
    date: str
    satisfaction_rate: float


class AuditQualityTrendItem(BaseModel):
    date: str
    query_count: int
    like_count: int
    dislike_count: int
    satisfaction_rate: float | None


class TopQuestionItem(BaseModel):
    question: str
    count: int


class RepairCountDistribution(BaseModel):
    no_repair: int = 0
    repaired_once: int = 0
    repaired_twice: int = 0


class AIQualityMetricsResponse(BaseModel):
    total_queries: int

    first_try_success_count: int
    first_try_success_rate: float

    repair_triggered_count: int
    repair_trigger_rate: float

    repair_success_count: int
    repair_success_rate: float

    final_success_count: int
    final_success_rate: float

    average_repair_count: float

    repair_count_distribution: RepairCountDistribution


class AIQualityDailyTrendItem(BaseModel):
    date: str
    total_queries: int

    first_try_success_rate: float
    repair_trigger_rate: float
    final_success_rate: float

    average_total_tokens: float
    token_sample_count: int


class AISchemaQualityAnalysis(BaseModel):
    fallback_count: int
    fallback_rate: float

    smart_selection_count: int

    smart_selection_success_rate: float
    fallback_success_rate: float

    average_selected_table_count: float


class AITokenQualityAnalysis(BaseModel):
    first_try_average_tokens: float
    repaired_once_average_tokens: float
    repaired_twice_average_tokens: float


class AIQualityAnalysisResponse(BaseModel):
    days: int

    daily_trend: list[AIQualityDailyTrendItem]

    schema_analysis: AISchemaQualityAnalysis

    token_analysis: AITokenQualityAnalysis


class PromptVersionQualityItem(BaseModel):
    prompt_version: str
    query_count: int
    first_try_success_count: int
    first_try_success_rate: float
    repair_triggered_count: int
    repair_trigger_rate: float
    repair_success_count: int
    repair_success_rate: float
    final_success_count: int
    final_success_rate: float
    average_repair_count: float
    average_total_tokens: float
    token_sample_count: int


class PromptVersionQualityResponse(BaseModel):
    total_versioned_queries: int
    versions: list[PromptVersionQualityItem]


class ContextQualityMetricsResponse(BaseModel):
    total_versioned_queries: int
    context_attempted_count: int
    context_attempt_rate: float
    context_used_count: int
    context_used_rate: float
    context_success_count: int
    context_success_rate: float
    non_context_success_count: int
    non_context_success_rate: float
    average_context_tokens: float
    context_token_sample_count: int
    average_context_message_count: float


class SQLReuseFallbackReasonItem(BaseModel):
    reason: str
    count: int


class SQLReuseQualityMetricsResponse(BaseModel):
    # 已有复用审计信息的查询总数
    total_audited_queries: int

    # 复用尝试
    reuse_attempted_count: int
    reuse_attempt_rate: float

    # 最终成功复用
    reused_count: int
    reuse_hit_rate: float

    # 成功复用后， SQL执行成功的数量与比例
    reuse_execution_success_count: int
    reuse_execution_success_rate: float

    # 未复用查询
    non_reused_count: int

    # Token 成本
    average_reused_tokens: float
    reused_token_sample_count: int

    average_non_reused_tokens: float
    non_reused_token_sample_count: int

    # 正值表示复用组平均Token较低
    token_reduction_rate: float | None

    # 回退原因
    fallback_reason_distribution: list[SQLReuseFallbackReasonItem]
