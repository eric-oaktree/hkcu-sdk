import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from bot.services.webhooks import WebhookService


async def test_post_success_returns_response_text():
    service = WebhookService()
    mock_response = AsyncMock()
    mock_response.status = 200
    mock_response.text = AsyncMock(return_value='{"ok": true}')
    mock_response.__aenter__ = AsyncMock(return_value=mock_response)
    mock_response.__aexit__ = AsyncMock(return_value=False)

    mock_session = AsyncMock()
    mock_session.post = MagicMock(return_value=mock_response)
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)

    with patch(
        "bot.services.webhooks.aiohttp.ClientSession", return_value=mock_session
    ):
        result = await service.post("https://example.com/webhook", {"key": "value"})

    assert result == '{"ok": true}'


async def test_post_non_2xx_raises():
    service = WebhookService()
    mock_response = AsyncMock()
    mock_response.status = 500
    mock_response.text = AsyncMock(return_value="Internal Server Error")
    mock_response.__aenter__ = AsyncMock(return_value=mock_response)
    mock_response.__aexit__ = AsyncMock(return_value=False)

    mock_session = AsyncMock()
    mock_session.post = MagicMock(return_value=mock_response)
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)

    with patch(
        "bot.services.webhooks.aiohttp.ClientSession", return_value=mock_session
    ):
        with pytest.raises(RuntimeError, match="500"):
            await service.post("https://example.com/webhook", {})
