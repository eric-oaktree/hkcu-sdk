from __future__ import annotations
import aiohttp


class WebhookService:
    """Async HTTP client for firing webhook calls."""

    async def post(self, url: str, payload: dict, timeout: int = 30) -> str:
        """POST JSON payload to url. Returns response text on 2xx, raises on error."""
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as response:
                text = await response.text()
                if response.status < 200 or response.status >= 300:
                    raise RuntimeError(f"Webhook returned {response.status}: {text}")
                return text
