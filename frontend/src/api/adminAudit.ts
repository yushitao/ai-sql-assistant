import client from "./client";

export interface SQLAudit {
	id: number;
	user_id: number;
	username: string;
	question: string | null;
	sql_text: string;
	validation_passed: boolean;
	execution_success: boolean;
	row_count: number | null;
	execution_time_ms: number | null;
	error_message: string | null;
	prompt_tokens: number | null;
	completion_tokens: number | null;
	total_tokens: number | null;
	repair_count: number;
	generation_prompt_version: string | null;
	repair_prompt_version: string | null;
	summary_prompt_version: string | null;
	resolved_question: string | null;
	context_attempted: boolean | null;
	context_used: boolean | null;
	context_message_count: number | null;
	context_prompt_version: string | null;
	context_prompt_tokens: number | null;
	context_completion_tokens: number | null;
	context_total_tokens: number | null;
	sql_reuse_attempted: boolean | null;
	sql_reused: boolean | null;
	sql_reuse_source_audit_id: number | null;
	sql_reuse_similarity_score: number | null;
	sql_reuse_fallback_reason: string | null;
	selected_tables: string | null;
	selected_table_count: number | null;
	schema_fallback_used: boolean | null;
	created_at: string;
}

export interface SQLAuditPage {
	items: SQLAudit[];
	total: number;
	limit: number;
	offset: number;
}

export interface SQLAuditStats {
	total: number;
	success_count: number;
	failure_count: number;
	success_rate: number;
	failure_rate: number;
	avg_execution_time_ms: number;
	like_count: number;
	dislike_count: number;
	satisfaction_rate: number;
}

export interface SQLAuditTrendItem {
	date: string;
	count: number;
}

export interface SatisfactionTrendItem {
	date: string;
	satisfaction_rate: number;
}

export interface AuditQualityTrendItem {
	date: string;
	query_count: number;
	like_count: number;
	dislike_count: number;
	satisfaction_rate: number | null;
}

export interface TopQuestionItem {
	question: string;
	count: number;
}

export interface AuditHistoryParams {
	keyword?: string;
	execution_success?: boolean;
	limit?: number;
	offset?: number;
}

export interface RepairCountDistribution{
	no_repair: number;
	repaired_once: number;
	repaired_twice: number;
}

export interface AIQualityMetrics {
	total_queries: number;

	first_try_success_count: number;
	first_try_success_rate: number;

	repair_triggered_count: number;
	repair_trigger_rate: number;

	repair_success_count: number;
	repair_success_rate: number;

	final_success_count: number;
	final_success_rate: number;

	average_repair_count: number;

	repair_count_distribution: RepairCountDistribution;
}

export interface AIQualityDailyTrendItem {
	date: string;
	total_queries: number;

	first_try_success_rate: number;
	repair_trigger_rate: number;
	final_success_rate: number;

	averate_total_tokens: number;
	token_sample_count: number;
}

export interface AISchemaQualityAnalysis {
	fallback_count: number;
	fallback_rate: number;

	smart_selection_count: number;
	smart_selection_success_rate: number;

	fallback_success_rate: number;

	average_selected_table_count: number;
}

export interface AITokenQualityAnalysis {
	first_try_average_tokens: number;
	repaired_once_average_tokens: number;
	repaired_twice_average_tokens: number;
}

export interface AIQualityAnalysis {
	days: number;

	daily_trend: AIQualityDailyTrendItem[];

	schema_analysis: AISchemaQualityAnalysis;

	token_analysis: AITokenQualityAnalysis;
}


export interface PromptVersionQualityItem {
	prompt_version: string;
	query_count: number;
	first_try_success_count: number;
	first_try_success_rate: number;
	repair_triggered_count: number;
	repair_trigger_rate: number;
	repair_success_count: number;
	repair_success_rate: number;
	final_success_count: number;
	final_success_rate: number;
	average_repair_count: number;
	average_total_tokens: number;
	token_sample_count: number;
}

export interface PromptVersionQualityResponse {
	total_version_queries: number;
	versions: PromptVersionQualityItem[];
}

export interface ContextQualityMetrics {
	total_versioned_queries: number;
	context_attempted_count: number;
	context_attempt_rate: number;
	context_used_count: number;
	context_used_rate: number;
	context_success_count: number;
	context_success_rate: number;
	non_context_success_count: number;
	non_context_success_rate: number;
	average_context_tokens: number;
	context_token_sample_count: number;
	average_context_message_count: number;
}

export interface SQLReuseFallbackReasonItem {
	reason: string;
	count: number;
}

export interface SQLReuseQualityMetrics {
	total_audited_queries: number;

	reuse_attempted_count: number;
	reuse_attempt_rate: number;

	reused_count: number;
	reuse_hit_rate: number;

	reuse_execution_success_count: number;
	reuse_execution_success_rate: number;

	non_reused_count: number;

	average_reused_tokens: number;
	reused_token_sample_count: number;

	average_non_reused_tokens: number;
	non_reused_token_sample_count: number;

	token_reduction_rate: number | null;

	fallback_reason_distribution: SQLReuseFallbackReasonItem[];
}

export async function getAuditHistory(
	params?: AuditHistoryParams,
):
	Promise<SQLAuditPage> {

		const response =
			await client.get(
					"/sql/admin/history",
					{
						params,
					},
				);

		return response.data;
	}

export async function getAuditStats(
	params?: AuditHistoryParams,
): Promise<SQLAuditStats> {
	const response =
		await client.get<SQLAuditStats>(
			"/sql/admin/stats",
			{
				params: {
					keyword: params?.keyword,
					execution_success: params?.execution_success,
				},
			},
		);

	return response.data;
}

export async function getAuditTrend():
	Promise<SQLAuditTrendItem[]> {
		const response =
			await client.get(
				"/sql/admin/trend",
			);

		return response.data;
	}

export async function getSatisfactionTrend():
	Promise<SatisfactionTrendItem[]> {
		const response =
			await client.get(
				"/sql/admin/satisfaction-trend",
			);

		return response.data;
	}

export async function getAuditQualityTrend(
	days = 30,
): Promise<AuditQualityTrendItem[]> {
	const response =
		await client.get<
			AuditQualityTrendItem[]
			>(
				"/sql/admin/quality-trend",
				{
					params: {
						days,
					},
				},
			);

	return response.data;
}

export async function getTopQuestions(
	days = 30,
	limit = 10,
): Promise<TopQuestionItem[]> {
	const response =
		await client.get<TopQuestionItem[]>(
			"/sql/admin/top-questions",
			{
				params: {
					days,
					limit,
				},
			},
		);

	return response.data;
}

export async function exportAuditHistory(
	params?: AuditHistoryParams,
): Promise<Blob> {

	const response =
		await client.get(
			"/sql/admin/export",
			{
				params,
				responseType:
					"blob",
			},
		);

	return response.data;
}

export async function getAIQualityMetrics():
	Promise<AIQualityMetrics> {
		const response =
			await client.get<AIQualityMetrics>(
				"/sql/admin/ai-quality",
			);
		return response.data;
	}

export async function getAIQualityAnalysis(
	days: 7 | 30 | 90,
): Promise<AIQualityAnalysis> {
	const response =
		await client.get<AIQualityAnalysis>(
			"/sql/admin/ai-quality-analysis",
			{
				params: {
					days,
				},
			},
		);

	return response.data;
}

export async function getPromptVersionQuality():
	Promise<PromptVersionQualityResponse> {
		const response =
			await client.get<
				PromptVersionQualityResponse
				>(
					"/sql/admin/prompt-version-quality",
				);
		return response.data;
	}

export async function getContextQualityMetrics():
	Promise<ContextQualityMetrics> {
		const response =
			await client.get<
				ContextQualityMetrics
				>(
					"/sql/admin/context-quality",
				);
		return response.data;
	}

export async function getSQLReuseQuality():
	Promise<SQLReuseQualityMetrics> {
		const response =
			await client.get<
				SQLReuseQualityMetrics
				>(
					"/sql/admin/reuse-quality"
				);

		return response.data;
	}

