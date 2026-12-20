from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from typing import TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.schemas.llm import (
    LLMProviderMessage,
    LLMToolCall,
    LLMToolCallMessage,
    LLMToolCompletion,
    LLMToolDefinition,
)

ModelT = TypeVar("ModelT", bound=BaseModel)

_RETRYABLE_STATUSES = {408, 429, 500, 502, 503, 504}
_SUPPORTED_PROVIDERS = {"deepseek", "deepseek-api"}


class DeepSeekLLMError(Exception):
    """Raised when the DeepSeek chat completion request fails or cannot be validated."""


class DeepSeekLLMClient:
    """OpenAI-compatible DeepSeek client for structured output and native tool calling."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str | None,
        api_key: str | None,
        connect_timeout_seconds: float,
        read_timeout_seconds: float,
        max_attempts: int,
        backoff_seconds: float,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key
        self._connect_timeout_seconds = connect_timeout_seconds
        self._read_timeout_seconds = read_timeout_seconds
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._transport = transport
        self._sleep = sleep

    def generate_structured(
        self,
        *,
        messages: Sequence[LLMProviderMessage],
        response_model: type[ModelT],
        temperature: float = 0.2,
    ) -> ModelT:
        """Request JSON output and validate it with the supplied Pydantic schema."""

        api_key, model = self._validated_connection(messages)
        payload: dict[str, object] = {
            "model": model,
            "messages": [_serialize_provider_message(message) for message in messages],
            "response_format": {"type": "json_object"},
            "temperature": temperature,
            "stream": False,
        }
        body = self._post_completion(payload, api_key)
        content = _extract_json_content(body)
        try:
            return response_model.model_validate_json(content)
        except ValidationError as exc:
            raise DeepSeekLLMError("DeepSeek LLM 输出不符合结构 Schema") from exc

    def chat_with_tools(
        self,
        *,
        messages: Sequence[LLMProviderMessage],
        tools: Sequence[LLMToolDefinition],
        temperature: float = 0.2,
    ) -> LLMToolCompletion:
        """Request one native tool-calling completion from DeepSeek."""

        if not tools:
            raise DeepSeekLLMError("工具列表不能为空")
        api_key, model = self._validated_connection(messages)
        payload: dict[str, object] = {
            "model": model,
            "messages": [_serialize_provider_message(message) for message in messages],
            "tools": [_serialize_tool_definition(tool) for tool in tools],
            "tool_choice": "auto",
            "temperature": temperature,
            "stream": False,
        }
        body = self._post_completion(payload, api_key)
        return _extract_tool_completion(body)

    def _validated_connection(self, messages: Sequence[LLMProviderMessage]) -> tuple[str, str]:
        if not messages:
            raise DeepSeekLLMError("消息不能为空")
        api_key = self._api_key.strip() if self._api_key else ""
        if not api_key:
            raise DeepSeekLLMError("未配置 DeepSeek API Key")
        model = self._model.strip() if self._model else ""
        if not model:
            raise DeepSeekLLMError("未配置 DeepSeek 模型")
        parsed = urlsplit(self._base_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise DeepSeekLLMError("DeepSeek 服务地址必须为 https URL")
        return api_key, model

    def _post_completion(self, payload: dict[str, object], api_key: str) -> object:
        timeout = httpx.Timeout(
            connect=self._connect_timeout_seconds,
            read=self._read_timeout_seconds,
            write=self._read_timeout_seconds,
            pool=self._connect_timeout_seconds,
        )
        with httpx.Client(
            timeout=timeout,
            transport=self._transport,
            follow_redirects=False,
        ) as client:
            for attempt in range(1, self._max_attempts + 1):
                try:
                    response = client.post(
                        f"{self._base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    if attempt < self._max_attempts:
                        self._sleep(self._backoff_seconds * attempt)
                        continue
                    raise DeepSeekLLMError("DeepSeek LLM 请求超时或网络错误") from exc

                if response.status_code in _RETRYABLE_STATUSES and attempt < self._max_attempts:
                    self._sleep(self._backoff_seconds * attempt)
                    continue
                if response.status_code >= 400:
                    raise DeepSeekLLMError(_status_message(response.status_code))
                if not 200 <= response.status_code < 300:
                    raise DeepSeekLLMError(f"DeepSeek LLM 返回 HTTP {response.status_code}")
                try:
                    return response.json()
                except ValueError as exc:
                    raise DeepSeekLLMError("DeepSeek LLM 返回格式无效") from exc

        raise DeepSeekLLMError("DeepSeek LLM 请求失败")


def _serialize_provider_message(message: LLMProviderMessage) -> dict[str, object]:
    if isinstance(message, LLMToolCallMessage):
        serialized: dict[str, object] = {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": tool_call.id,
                    "type": "function",
                    "function": {
                        "name": tool_call.name,
                        "arguments": tool_call.arguments,
                    },
                }
                for tool_call in message.tool_calls
            ],
        }
        if message.content is not None:
            serialized["content"] = message.content
        return serialized
    return message.model_dump()


def _serialize_tool_definition(tool: LLMToolDefinition) -> dict[str, object]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def _extract_provider_message(body: object) -> dict[str, object]:
    if not isinstance(body, dict):
        raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
    first_choice = choices[0]
    if not isinstance(first_choice, dict):
        raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
    message = first_choice.get("message")
    if not isinstance(message, dict):
        raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
    return message


def _extract_json_content(body: object) -> str:
    message = _extract_provider_message(body)
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
    return content


def _extract_tool_completion(body: object) -> LLMToolCompletion:
    message = _extract_provider_message(body)
    raw_content = message.get("content")
    if raw_content is not None and not isinstance(raw_content, str):
        raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
    content = raw_content.strip() if isinstance(raw_content, str) and raw_content.strip() else None

    raw_calls = message.get("tool_calls")
    if raw_calls is None:
        raw_calls = []
    if not isinstance(raw_calls, list):
        raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")

    calls: list[LLMToolCall] = []
    for raw_call in raw_calls:
        if not isinstance(raw_call, dict):
            raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
        raw_function = raw_call.get("function")
        if not isinstance(raw_function, dict):
            raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
        call_id = raw_call.get("id")
        name = raw_function.get("name")
        arguments = raw_function.get("arguments")
        if (
            not isinstance(call_id, str)
            or not call_id.strip()
            or not isinstance(name, str)
            or not name.strip()
            or not isinstance(arguments, str)
        ):
            raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
        calls.append(LLMToolCall(id=call_id, name=name, arguments=arguments))

    if content is None and not calls:
        raise DeepSeekLLMError("DeepSeek LLM 返回格式无效")
    return LLMToolCompletion(content=content, tool_calls=calls)


def _status_message(status_code: int) -> str:
    if status_code == 401:
        return "DeepSeek LLM 鉴权失败"
    if status_code == 402:
        return "DeepSeek LLM 余额不足"
    if status_code == 429:
        return "DeepSeek LLM 请求过于频繁"
    return f"DeepSeek LLM 返回 HTTP {status_code}"


def build_deepseek_llm_client(settings: Settings) -> DeepSeekLLMClient:
    """Build the DeepSeek LLM client from application configuration."""

    provider = settings.effective_llm_provider.lower()
    if provider not in _SUPPORTED_PROVIDERS:
        raise DeepSeekLLMError(f"不支持的 LLM Provider：{provider}")
    return DeepSeekLLMClient(
        base_url=settings.effective_llm_base_url,
        model=settings.effective_llm_model,
        api_key=settings.effective_llm_api_key,
        connect_timeout_seconds=settings.external_connect_timeout_seconds,
        read_timeout_seconds=settings.llm_timeout_seconds,
        max_attempts=settings.external_max_attempts,
        backoff_seconds=settings.external_retry_backoff_seconds,
    )
