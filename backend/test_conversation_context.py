from app.services.conversation_context import (
    ConversationContextError,
    ConversationHistoryItem,
    resolve_conversation_context,
)

TEST_CASES = [
    {
        "name": "继承上一轮统计对象和指标",
        "history": [
            ConversationHistoryItem(
                role="user",
                content=(
                    "统计每个产品的"
                    "失败数量"
                ),
            ),
            ConversationHistoryItem(
                role="assistant",
                content=(
                    "Product-A有12条"
                    "失败记录，"
                    "Product-B有8条。"
                ),
            ),
        ],
        "question": "只看最近30天",
    },
    {
        "name": "继承条件并新增排序",
        "history": [
            ConversationHistoryItem(
                role="user",
                content=(
                    "统计最近30天每个"
                    "产品的失败数量"
                ),
            ),
            ConversationHistoryItem(
                role="assistant",
                content=(
                    "已完成最近30天"
                    "产品失败数量统计。"
                ),
            ),
        ],
        "question": (
            "按数量倒序，"
            "只显示前5个"
        ),
    },
    {
        "name": "继续筛选上一轮结果",
        "history": [
            ConversationHistoryItem(
                role="user",
                content=(
                    "统计每个站点的"
                    "测试数量"
                ),
            ),
            ConversationHistoryItem(
                role="assistant",
                content=(
                    "已按站点返回"
                    "测试数量。"
                ),
            ),
        ],
        "question": "只看失败状态",
    },
    {
        "name": "当前问题已经完整",
        "history": [
            ConversationHistoryItem(
                role="user",
                content=(
                    "统计每个产品的"
                    "测试数量"
                ),
            ),
            ConversationHistoryItem(
                role="assistant",
                content=(
                    "已返回产品测试数量。"
                ),
            ),
        ],
        "question": (
            "统计每个测试项目的"
            "平均测试时长"
        ),
    },
    {
        "name": "没有历史消息",
        "history": [],
        "question": (
            "统计不同测试状态的数量"
        ),
    },
]


for test_case in TEST_CASES:
    print(
        "\n"
        "=============================="
    )

    print(
        "CASE:",
        test_case["name"],
    )

    try:
        result,usage = (
            resolve_conversation_context(
                current_question=(
                    test_case["question"]
                ),
                history=(
                    test_case["history"]
                ),
            )
        )

    except ConversationContextError as exc:
        print(
            "FAILED:",
            str(exc),
        )

        continue
    
    print(
        "ORIGINAL:",
        result.original_question,
    )

    print(
        "STANDALONE:",
        result.standalone_question,
    )

    print(
        "CONTEXT USED:",
        result.context_used,
    )

    print(
        "CONTEXT MESSAGE COUNT:",
        result.context_message_count,
    )

    print(
        "REASON:",
        result.reason,
    )

    print(
        "PROMPT VERSION:",
        result.prompt_version,
    )

    print(
        "TOKEN USAGE:",
        {
            "prompt": usage.prompt_tokens,
            "completion": usage.completion_tokens,
            "total": usage.total_tokens,
        },
    )

long_history = [
    ConversationHistoryItem(
        role="user",
        content=(
            f"这是第{index}条历史问题"
        ),
    )
    for index in range(10)
]

result,usage = (
    resolve_conversation_context(
        current_question="继续统计",
        history=long_history,
        max_messages=3,
    )
)

print(
    "LIMITED MESSAGE COUNT:",
    result.context_message_count,
)


