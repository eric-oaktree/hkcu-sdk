from __future__ import annotations
import aiohttp


class GitHubService:
    def __init__(self, token: str, repo: str):
        self._token = token
        self._repo = repo

    async def create_issue(self, title: str, body: str) -> str:
        """Create a GitHub issue. Returns the HTML URL of the created issue."""
        url = f"https://api.github.com/repos/{self._repo}/issues"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url, json={"title": title, "body": body}, headers=headers
            ) as response:
                data = await response.json()
                if response.status < 200 or response.status >= 300:
                    raise RuntimeError(f"GitHub API returned {response.status}: {data}")
                return data["html_url"]
