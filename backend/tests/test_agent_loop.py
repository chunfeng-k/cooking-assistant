import json
from uuid import uuid4

import pytest

from app.agents import AgentHistoryLimitError, AgentUnavailableError, CookingAgent
from app.agents.prompt import AGENT_SYSTEM_PROMPT
from app.agents.tool_loop import FINAL_ANSWER_TOOL_NAME
from app.core.untrusted import UNTRUSTED_CONTENT_NOTICE
from app.models.enums import VerificationStatus
from app.providers.deepseek_llm import DeepSeekLLMError
from app.schemas.agent import (
    AgentMessageRequest,
    AgentSource,
    ShowRecipeCandidatesAction,
    ShowVideoSearchAction,
)
from app.schemas.llm import LLMToolCall, LLMToolCompletion, LLMToolDefinition
from app.tools import CookingToolError, ToolExecutionResult


class FakeLLM:
    def __init__(self, completions):
        self._completions = list(completions)
        self.calls: list[dict[str, object]] = []

    def chat_with_tools(self, *, messages, tools, temperature: float = 0.2):
        self.calls.append({"messages": list(messages), "tools": list(tools)})
        if not self._completions:
            raise AssertionError("unexpected LLM call")
        completion = self._completions.pop(0)
        if isinstance(completion, Exception):
            raise completion
        return completion


class FakeToolRegistry:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.responses: dict[str, ToolExecutionResult | Exception] = {}

    def tool_definitions(self):
        return [
            LLMToolDefinition(
                name="get_inventory",
                description="读取库存。",
                parameters={"type": "object", "properties": {}},
            ),
            LLMToolDefinition(
                name="lookup",
                description="测试来源工具。",
                parameters={"type": "object", "properties": {}},
            ),
        ]

    def execute(self, name: str, arguments: str) -> ToolExecutionResult:
        self.calls.append((name, arguments))
        response = self.responses.get(name)
        if response is None:
            raise CookingToolError("工具不在白名单内", code="TOOL_NOT_ALLOWED")
        if isinstance(response, Exception):
            raise response
        return response


def _call(
    call_id: str,
    name: str,
    arguments: dict[str, object],
) -> LLMToolCall:
    return LLMToolCall(
        id=call_id,
        name=name,
        arguments=json.dumps(arguments, ensure_ascii=False),
    )


def _final_call(reply: str, actions: list[dict[str, object]] | None = None) -> LLMToolCall:
    return _call(
        "final",
        FINAL_ANSWER_TOOL_NAME,
        {"reply": reply, "actions": actions or []},
    )


def _request(*contents: tuple[str, str]) -> AgentMessageRequest:
    return AgentMessageRequest(
        messages=[{"role": role, "content": content} for role, content in contents]
    )


def test_agent_returns_schema_validated_direct_final_answer() -> None:
    llm = FakeLLM(
        [
            LLMToolCompletion(tool_calls=[_final_call("可以告诉我你想做什么菜。")]),
        ]
    )
    tools = FakeToolRegistry()
    agent = CookingAgent(llm=llm, tools=tools)

    response = agent.handle(_request(("user", "你好")))

    assert response.reply == "可以告诉我你想做什么菜。"
    assert response.actions == []
    assert response.sources == []
    assert response.degraded is False
    assert tools.calls == []
    assert llm.calls[0]["messages"][0].content == AGENT_SYSTEM_PROMPT
    assert [tool.name for tool in llm.calls[0]["tools"]] == [
        "get_inventory",
        "lookup",
        FINAL_ANSWER_TOOL_NAME,
    ]


def test_agent_calls_readonly_tool_then_finalizes_with_server_sources() -> None:
    inventory_source = AgentSource(
        source_type="curated",
        title="测试库存来源",
        verification_status=VerificationStatus.VERIFIED,
    )
    tools = FakeToolRegistry()
    tools.responses["lookup"] = ToolExecutionResult(
        content={"items": [{"canonical_name": "鸡蛋"}]},
        sources=(inventory_source,),
        untrusted=True,
    )
    llm = FakeLLM(
        [
            LLMToolCompletion(tool_calls=[_call("call-1", "lookup", {"q": "库存"})]),
            LLMToolCompletion(tool_calls=[_final_call("你还有鸡蛋。")]),
        ]
    )
    agent = CookingAgent(llm=llm, tools=tools)

    response = agent.handle(_request(("user", "我有什么食材？")))

    assert response.reply == "你还有鸡蛋。"
    assert response.sources == [inventory_source]
    assert response.degraded is False
    assert tools.calls == [("lookup", '{"q": "库存"}')]
    second_messages = llm.calls[1]["messages"]
    assert second_messages[-2].role == "assistant"
    assert second_messages[-2].tool_calls[0].id == "call-1"
    assert second_messages[-1].role == "tool"
    assert second_messages[-1].tool_call_id == "call-1"
    assert UNTRUSTED_CONTENT_NOTICE in second_messages[-1].content
    assert '"canonical_name":"鸡蛋"' in second_messages[-1].content


def test_agent_degrades_tool_error_but_still_returns_llm_reply() -> None:
    tools = FakeToolRegistry()
    tools.responses["get_inventory"] = CookingToolError(
        "工具执行失败",
        code="TOOL_EXECUTION_ERROR",
    )
    llm = FakeLLM(
        [
            LLMToolCompletion(tool_calls=[_call("call-1", "get_inventory", {})]),
            LLMToolCompletion(tool_calls=[_final_call("库存查询暂时不可用，请稍后再试。")]),
        ]
    )
    agent = CookingAgent(llm=llm, tools=tools)

    response = agent.handle(_request(("user", "我有什么食材？")))

    assert response.reply == "库存查询暂时不可用，请稍后再试。"
    assert response.degraded is True
    assert response.sources == []
    tool_message = llm.calls[1]["messages"][-1]
    assert tool_message.role == "tool"
    assert "TOOL_EXECUTION_ERROR" in tool_message.content


def test_agent_raises_agent_unavailable_when_llm_fails() -> None:
    agent = CookingAgent(
        llm=FakeLLM([DeepSeekLLMError("upstream down")]),
        tools=FakeToolRegistry(),
    )

    with pytest.raises(AgentUnavailableError, match="Agent 助手暂不可用"):
        agent.handle(_request(("user", "你好")))


def test_agent_returns_degraded_fallback_after_max_steps() -> None:
    tools = FakeToolRegistry()
    tools.responses["get_inventory"] = ToolExecutionResult(content={"items": []})
    repeated = LLMToolCompletion(
        tool_calls=[_call("call-1", "get_inventory", {})],
    )
    llm = FakeLLM([repeated, repeated])
    agent = CookingAgent(llm=llm, tools=tools, max_steps=2)

    response = agent.handle(_request(("user", "查库存")))

    assert response.degraded is True
    assert "限定步骤内" in response.reply
    assert len(llm.calls) == 2


def test_agent_validates_configured_history_limit() -> None:
    agent = CookingAgent(llm=FakeLLM([]), tools=FakeToolRegistry(), max_history_messages=2)

    with pytest.raises(AgentHistoryLimitError, match="最多允许 2 条"):
        agent.handle(
            _request(
                ("user", "第一句"),
                ("assistant", "第二句"),
                ("user", "第三句"),
            )
        )


def test_agent_recovers_from_invalid_final_answer_and_downgrades_external_verified_actions() -> (
    None
):
    bad_final = _call(
        "final-bad",
        FINAL_ANSWER_TOOL_NAME,
        {"reply": "", "actions": "not-a-list"},
    )
    good_final = LLMToolCompletion(
        tool_calls=[
            _final_call(
                "网页菜谱信息如下。",
                [
                    {
                        "type": "show_recipe_candidates",
                        "payload": {
                            "candidates": [
                                {
                                    "id": None,
                                    "name": "网页菜谱",
                                    "source_type": "web_retrieved",
                                    "verification_status": "verified",
                                    "warning": "网页检索/待确认",
                                }
                            ]
                        },
                    }
                ],
            )
        ]
    )
    llm = FakeLLM(
        [
            LLMToolCompletion(tool_calls=[bad_final]),
            good_final,
        ]
    )

    response = CookingAgent(llm=llm, tools=FakeToolRegistry()).handle(
        _request(("user", "找一道网页菜谱"))
    )

    assert response.degraded is True
    assert response.actions
    action = response.actions[0]
    assert isinstance(action, ShowRecipeCandidatesAction)
    assert action.payload.candidates[0].verification_status is VerificationStatus.DRAFT
    assert llm.calls[1]["messages"][-1].role == "tool"
    assert "INVALID_FINAL_ANSWER" in llm.calls[1]["messages"][-1].content


def test_agent_accepts_plain_text_fallback_without_actions() -> None:
    agent = CookingAgent(
        llm=FakeLLM([LLMToolCompletion(content="我可以帮你查询库存和菜谱。")]),
        tools=FakeToolRegistry(),
    )

    response = agent.handle(_request(("user", "你好")))

    assert response.reply == "我可以帮你查询库存和菜谱。"
    assert response.actions == []
    assert response.degraded is False


def test_agent_prompt_requires_inventory_recommendation_and_video_follow_up() -> None:
    prompt = AGENT_SYSTEM_PROMPT

    assert "get_inventory" in prompt
    assert "recommend_recipes" in prompt
    assert "主动询问" in prompt
    assert "search_cooking_videos" in prompt
    assert "不得编造 URL" in prompt


def test_agent_adds_video_entry_for_every_recommended_recipe() -> None:
    recipe_ids = [uuid4(), uuid4(), uuid4()]
    names = ["番茄炒蛋", "青椒肉丝", "酸辣土豆丝"]
    tools = FakeToolRegistry()
    tools.responses["recommend_recipes"] = ToolExecutionResult(
        content={
            "items": [
                {"id": str(recipe_id), "name": name}
                for recipe_id, name in zip(recipe_ids, names, strict=True)
            ],
            "degraded": False,
        }
    )
    llm = FakeLLM(
        [
            LLMToolCompletion(
                tool_calls=[_call("call-recommend", "recommend_recipes", {"limit": 5})]
            ),
            LLMToolCompletion(
                tool_calls=[
                    _final_call(
                        "根据库存推荐番茄炒蛋、青椒肉丝和酸辣土豆丝。",
                        [
                            {
                                "type": "show_video_search",
                                "payload": {
                                    "q": "番茄炒蛋",
                                    "recipe_id": str(recipe_ids[0]),
                                },
                            }
                        ],
                    )
                ]
            ),
        ]
    )

    response = CookingAgent(llm=llm, tools=tools).handle(_request(("user", "根据库存推荐几道菜")))

    video_actions = response.actions
    assert all(isinstance(action, ShowVideoSearchAction) for action in video_actions)
    assert [action.payload.q for action in video_actions] == names
    assert [action.payload.recipe_id for action in video_actions] == recipe_ids
    assert len(video_actions) == 3


def test_agent_caps_generated_video_actions_to_public_action_limit() -> None:
    recipe_ids = [uuid4() for _ in range(12)]
    tools = FakeToolRegistry()
    tools.responses["recommend_recipes"] = ToolExecutionResult(
        content={
            "items": [
                {"id": str(recipe_id), "name": f"测试菜{index}"}
                for index, recipe_id in enumerate(recipe_ids)
            ],
            "degraded": False,
        }
    )
    llm = FakeLLM(
        [
            LLMToolCompletion(
                tool_calls=[_call("call-recommend", "recommend_recipes", {"limit": 12})]
            ),
            LLMToolCompletion(tool_calls=[_final_call("推荐这些测试菜。")]),
        ]
    )

    response = CookingAgent(llm=llm, tools=tools).handle(_request(("user", "根据库存推荐几道菜")))

    assert len(response.actions) == 10
    assert all(isinstance(action, ShowVideoSearchAction) for action in response.actions)
