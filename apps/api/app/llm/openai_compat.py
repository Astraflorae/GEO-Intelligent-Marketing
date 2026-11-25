"""OpenAI-compatible chat completions. Keys stay on the server."""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx

from app.llm.base import LanguageModel, ModelCallError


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
        return self._read_body(response)

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        payload = self._payload(messages, stream=True)
        self.last_finish_reason = ""
        self.last_reasoning_chars = 0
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
                    choice = choices[0]
                    reason = choice.get("finish_reason") or choice.get("finishReason")
                    if reason:
                        self.last_finish_reason = str(reason)
                    delta = choice.get("delta") or {}
                    thought = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    if thought:
                        self.last_reasoning_chars += len(thought)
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
        name = (self.name or "").lower()
        reasoner = "reasoner" in name or "r1" in name
        budget = max(self.max_tokens, 8192) if reasoner else self.max_tokens
        return {
            "model": self.name,
            "messages": messages,
            "temperature": 0,
            "max_tokens": budget,
            "stream": stream,
        }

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
        self.last_finish_reason = str(choices[0].get("finish_reason") or "")
        content = message.get("content") or ""
        thought = message.get("reasoning_content") or message.get("reasoning") or ""
        self.last_reasoning_chars = len(thought)
        if not content.strip():
            raise ModelCallError("模型返回了空内容。")
        return content

    def _url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _http_message(self, status: int) -> str:
        return f"模型服务返回 {status}。没有生成已证实回答。"
