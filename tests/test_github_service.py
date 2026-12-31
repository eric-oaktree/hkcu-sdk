import pytest
from unittest.mock import AsyncMock, MagicMock, patch


def make_mock_response(status: int, json_data: dict):
    response = AsyncMock()
    response.status = status
    response.json = AsyncMock(return_value=json_data)
    response.text = AsyncMock(return_value=str(json_data))
    response.__aenter__ = AsyncMock(return_value=response)
    response.__aexit__ = AsyncMock(return_value=False)
    return response


def make_mock_session(response):
    session = AsyncMock()
    session.post = MagicMock(return_value=response)
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    return session


async def test_create_issue_returns_html_url():
    from bot.services.github import GitHubService

    response = make_mock_response(
        201, {"html_url": "https://github.com/owner/repo/issues/42"}
    )
    session = make_mock_session(response)

    with patch("aiohttp.ClientSession", return_value=session):
        svc = GitHubService(token="fake-token", repo="owner/repo")
        url = await svc.create_issue(title="Test title", body="Test body")

    assert url == "https://github.com/owner/repo/issues/42"


async def test_create_issue_posts_to_correct_endpoint():
    from bot.services.github import GitHubService

    response = make_mock_response(
        201, {"html_url": "https://github.com/owner/repo/issues/1"}
    )
    session = make_mock_session(response)

    with patch("aiohttp.ClientSession", return_value=session):
        svc = GitHubService(token="fake-token", repo="owner/repo")
        await svc.create_issue(title="Bug title", body="Bug body")

    session.post.assert_called_once()
    call_args = session.post.call_args
    assert call_args.args[0] == "https://api.github.com/repos/owner/repo/issues"


async def test_create_issue_sends_auth_header():
    from bot.services.github import GitHubService

    response = make_mock_response(
        201, {"html_url": "https://github.com/owner/repo/issues/1"}
    )
    session = make_mock_session(response)

    with patch("aiohttp.ClientSession", return_value=session):
        svc = GitHubService(token="secret-token", repo="owner/repo")
        await svc.create_issue(title="title", body="body")

    call_kwargs = session.post.call_args.kwargs
    assert call_kwargs["headers"]["Authorization"] == "Bearer secret-token"


async def test_create_issue_raises_on_error_status():
    from bot.services.github import GitHubService

    response = make_mock_response(422, {"message": "Validation Failed"})
    session = make_mock_session(response)

    with patch("aiohttp.ClientSession", return_value=session):
        svc = GitHubService(token="fake-token", repo="owner/repo")
        with pytest.raises(RuntimeError, match="422"):
            await svc.create_issue(title="title", body="body")
