from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
from pydantic import BaseModel

from app.providers.deepseek_llm import DeepSeekLLMClient, DeepSeekLLMError
from app.schemas.llm import (
    LLMMessage,
    LLMToolCall,
    LLMToolCallMessage,
    LLMToolDefinition,
    LLMToolResultMessage,
)


class RecipeDraft(BaseModel):
    name: str
    servings: int


def _client(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    api_key: str | None = "test-llm-key",
    model: str | None = "test-model",
    max_attempts: int = 2,
) -> DeepSeekLLMClient:
    return DeepSeekLLMClient(
        base_url="https://api.deepseek.com",
        model=model,
        api_key=api_key,
        connect_timeout_seconds=1,
        read_timeout_seconds=1,
        max_attempts=max_attempts,
        backoff_seconds=0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _seconds: None,
    )


def _messages() -> list[LLMMessage]:
    return [
        LLMMessage(role="system", content="只返回 JSON。"),
        LLMMessage(role="user", content="生成一个菜谱"),
    ]


def test_deepseek_llm_generates_schema_validated_json() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["auth"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"name": "番茄炒蛋", "servings": 2}',
                        }
                    }
                ]
            },
        )

    result = _client(handler).generate_structured(
        messages=_messages(),
        response_model=RecipeDraft,
        temperature=0.1,
    )

    assert result.name == "番茄炒蛋"
    assert result.servings == 2
    assert captured["path"] == "/chat/completions"
    assert captured["auth"] == "Bearer test-llm-key"
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["model"] == "test-model"
    assert body["response_format"] == {"type": "json_object"}
    assert body["temperature"] == 0.1
    assert body["stream"] is False
    assert body["messages"] == [
        {"role": "system", "content": "只返回 JSON。"},
        {"role": "user", "content": "生成一个菜谱"},
    ]


def test_deepseek_llm_fails_after_timeout_retries() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        raise httpx.ReadTimeout("slow response", request=request)

    with pytest.raises(DeepSeekLLMError, match="超时"):
        _client(handler, max_attempts=2).generate_structured(
            messages=_messages(),
            response_model=RecipeDraft,
        )

    assert call_count == 2


def test_deepseek_llm_requires_api_key_and_model() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("request must not be sent without credentials")

    with pytest.raises(DeepSeekLLMError, match="API Key"):
        _client(handler, api_key=None).generate_structured(
            messages=_messages(),
            response_model=RecipeDraft,
        )
    with pytest.raises(DeepSeekLLMError, match="模型"):
        _client(handler, model=None).generate_structured(
            messages=_messages(),
            response_model=RecipeDraft,
        )


def test_deepseek_llm_retries_timeout() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.ReadTimeout("slow response", request=request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"name": "番茄炒蛋", "servings": 2}'}}]},
        )

    result = _client(handler, max_attempts=2).generate_structured(
        messages=_messages(),
        response_model=RecipeDraft,
    )

    assert call_count == 2
    assert result.name == "番茄炒蛋"


def test_deepseek_llm_rejects_invalid_json_and_schema() -> None:
    def not_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "not-json"}}]},
        )

    def wrong_schema(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"name": "番茄炒蛋", "servings": "two"}'}}]},
        )

    with pytest.raises(DeepSeekLLMError, match="Schema"):
        _client(not_json).generate_structured(
            messages=_messages(),
            response_model=RecipeDraft,
        )
    with pytest.raises(DeepSeekLLMError, match="Schema"):
        _client(wrong_schema).generate_structured(
            messages=_messages(),
            response_model=RecipeDraft,
        )


def test_deepseek_llm_serializes_native_tool_calling_messages_and_tools() -> None:
    captured: dict[str, object] = {}
    previous_call = LLMToolCall(id="call-prev", name="get_inventory", arguments="{}")
    messages = [
        LLMMessage(role="system", content="只读工具。"),
        LLMMessage(role="user", content="我有什么食材？"),
        LLMToolCallMessage(content="先查库存", tool_calls=[previous_call]),
        LLMToolResultMessage(tool_call_id="call-prev", content='{"items":[]}'),
    ]
    tools = [
        LLMToolDefinition(
            name="get_inventory",
            description="读取当前用户库存。",
            parameters={"type": "object", "properties": {}},
        )
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "get_inventory",
                                        "arguments": "{}",
                                    },
                                },
                                {
                                    "id": "call-2",
                                    "type": "function",
                                    "function": {
                                        "name": "recommend_recipes",
                                        "arguments": '{"limit": 3}',
                                    },
                                },
                            ]
                        }
                    }
                ]
            },
        )

    result = _client(handler).chat_with_tools(
        messages=messages,
        tools=tools,
        temperature=0.1,
    )

    assert result.content is None
    assert [(call.id, call.name, call.arguments) for call in result.tool_calls] == [
        ("call-1", "get_inventory", "{}"),
        ("call-2", "recommend_recipes", '{"limit": 3}'),
    ]
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["tool_choice"] == "auto"
    assert "response_format" not in body
    assert body["temperature"] == 0.1
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "get_inventory",
                "description": "读取当前用户库存。",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]
    assert body["messages"][2] == {
        "role": "assistant",
        "content": "先查库存",
        "tool_calls": [
            {
                "id": "call-prev",
                "type": "function",
                "function": {"name": "get_inventory", "arguments": "{}"},
            }
        ],
    }
    assert body["messages"][3] == {
        "role": "tool",
        "tool_call_id": "call-prev",
        "content": '{"items":[]}',
    }


def test_deepseek_llm_accepts_plain_text_tool_completion() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "你好！"}}]})

    result = _client(handler).chat_with_tools(
        messages=_messages(),
        tools=[
            LLMToolDefinition(
                name="get_inventory",
                description="读取库存。",
                parameters={"type": "object"},
            )
        ],
    )

    assert result.content == "你好！"
    assert result.tool_calls == []


def test_deepseek_llm_rejects_malformed_tool_calls() -> None:
    def malformed(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {"name": "get_inventory", "arguments": {}},
                                }
                            ]
                        }
                    }
                ]
            },
        )

    with pytest.raises(DeepSeekLLMError, match="格式无效"):
        _client(malformed).chat_with_tools(
            messages=_messages(),
            tools=[
                LLMToolDefinition(
                    name="get_inventory",
                    description="读取库存。",
                    parameters={"type": "object"},
                )
            ],
        )


def test_deepseek_llm_does_not_retry_auth_errors() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(401)

    with pytest.raises(DeepSeekLLMError, match="鉴权失败"):
        _client(handler, max_attempts=2).generate_structured(
            messages=_messages(),
            response_model=RecipeDraft,
        )

    assert call_count == 1
