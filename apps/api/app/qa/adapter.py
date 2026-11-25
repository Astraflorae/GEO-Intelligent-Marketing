"""OpenAI 兼容的模型调用。密钥只从服务端配置读取。"""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx

from app.config import settings


class ModelCallError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class LanguageModel:
    name = ""

    def complete(self, messages: list[dict[str, str]]) -> str:
        raise NotImplementedError

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        yield self.complete(messages)


class OpenAICompatibleModel(LanguageModel):
    def __init__(self, base_url: str, api_key: str, model: str, timeout: float, max_tokens: int) -> None:
        self.name = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_tokens = max_tokens

    def complete(self, messages: list[dict[str, str]]) -> str:
        payload = self._payload(messages, stream=False)
        try:
            response = httpx.post(self._url(), headers=self._headers(), json=payload, timeout=self.timeout, trust_env=False)
        except httpx.TimeoutException as exc:
            raise ModelCallError("模型请求超时。没有生成已证实回答。") from exc
        except httpx.HTTPError as exc:
            raise ModelCallError("模型服务没有连上。没有生成已证实回答。") from exc
        if response.status_code == 400 and "response_format" in payload:
            payload.pop("response_format")
            try:
                response = httpx.post(self._url(), headers=self._headers(), json=payload, timeout=self.timeout, trust_env=False)
            except httpx.HTTPError as exc:
                raise ModelCallError("模型服务没有连上。没有生成已证实回答。") from exc
        return self._read_body(response)

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        payload = self._payload(messages, stream=True)
        payload.pop("response_format", None)
        try:
            with httpx.stream("POST", self._url(), headers=self._headers(), json=payload, timeout=self.timeout, trust_env=False) as response:
                if response.status_code >= 400:
                    response.read()
                    raise ModelCallError(self._http_message(response.status_code))
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line.removeprefix("data:").strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content") or ""
                    if text:
                        yield text
        except ModelCallError:
            raise
        except httpx.TimeoutException as exc:
            raise ModelCallError("模型请求超时。没有生成已证实回答。") from exc
        except httpx.HTTPError as exc:
            raise ModelCallError("模型服务没有连上。没有生成已证实回答。") from exc

    def _payload(self, messages: list[dict[str, str]], stream: bool) -> dict[str, object]:
        return {
            "model": self.name,
            "messages": messages,
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "stream": stream,
            "response_format": {"type": "json_object"},
        }

    def _url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _read_body(self, response: httpx.Response) -> str:
        if response.status_code >= 400:
            raise ModelCallError(self._http_message(response.status_code))
        try:
            body = response.json()
        except json.JSONDecodeError as exc:
            raise ModelCallError("模型返回的内容无法解析。") from exc
        choices = body.get("choices") or []
        if not choices:
            raise ModelCallError("模型没有返回内容。")
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        if not content.strip():
            raise ModelCallError("模型返回了空内容。")
        return content

    def _http_message(self, status: int) -> str:
        return f"模型服务返回 {status}。没有生成已证实回答。"


def current_model() -> LanguageModel | None:
    if not settings.llm_configured:
        return None
    return OpenAICompatibleModel(
        settings.llm_api_base_url.strip(),
        settings.llm_api_key.strip(),
        settings.llm_model_name.strip(),
        settings.llm_timeout_seconds,
        settings.llm_max_output_tokens,
    )
