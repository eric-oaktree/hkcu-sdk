"""Minimal async client for DeepSeek's OpenAI-compatible chat completions API."""

from __future__ import annotations

import asyncio
import logging

import aiohttp

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
_RETRY_STATUS = {429, 500, 502, 503, 504}
_BACKOFF_S = (2.0, 8.0)


class DeepSeekError(RuntimeError):
    """The DeepSeek API returned an error or an unusable reply."""


class DeepSeekClient:
    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: int = 90,
        sleep=asyncio.sleep,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._sleep = sleep

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    async def chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
        max_tokens: int = 2000,
    ) -> dict:
        """Send one chat completion request; return the first choice's message dict."""
        if not self.configured:
            raise DeepSeekError("DEEPSEEK_TOKEN is not set")
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "thinking": {"type": "disabled"},
        }
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice
        data = await self._post(payload)
        try:
            return data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise DeepSeekError(f"Unexpected DeepSeek response: {data!r}") from exc

    async def _post(self, payload: dict) -> dict:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        url = f"{self.base_url}/chat/completions"
        timeout = aiohttp.ClientTimeout(total=self.timeout_s)
        for delay in (*_BACKOFF_S, None):
            try:
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.post(url, json=payload, headers=headers) as resp:
                        if resp.status in _RETRY_STATUS and delay is not None:
                            logger.warning(
                                "DeepSeek HTTP %s, retrying in %ss", resp.status, delay
                            )
                            await self._sleep(delay)
                            continue
                        if resp.status < 200 or resp.status >= 300:
                            text = await resp.text()
                            raise DeepSeekError(
                                f"DeepSeek returned {resp.status}: {text[:300]}"
                            )
                        return await resp.json()
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                if delay is None:
                    raise DeepSeekError(f"DeepSeek request failed: {exc}") from exc
                logger.warning(
                    "DeepSeek %s, retrying in %ss", type(exc).__name__, delay
                )
                await self._sleep(delay)
        raise DeepSeekError("DeepSeek request failed after retries")
