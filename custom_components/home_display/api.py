"""Async client for the Home Display v1 API."""
import asyncio
from urllib.parse import urlsplit


class DisplayError(Exception):
    pass


class AuthenticationError(DisplayError):
    pass


def validate_url(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or "@" in parts.netloc
            or parts.path not in {"", "/"} or parts.query or parts.fragment):
        raise ValueError("Use the HTTPS origin of the display")
    return url.rstrip("/")


class Client:
    def __init__(self, session, url, token):
        self.session = session
        self.url = validate_url(url)
        self.headers = {"Authorization": f"Bearer {token}"}

    async def request(self, method, path, *, expect_status=True, **kwargs):
        try:
            async with asyncio.timeout(5):
                async with self.session.request(method, f"{self.url}/v1/{path}", headers=self.headers,
                                                allow_redirects=False, **kwargs) as response:
                    if response.status in {401, 403}:
                        raise AuthenticationError("Home Display denied access")
                    if response.status != 200:
                        raise DisplayError(f"Home Display returned HTTP {response.status}")
                    data = await response.json()
        except DisplayError:
            raise
        except (OSError, ValueError, TimeoutError) as error:
            raise DisplayError("Home Display request failed") from error
        if not isinstance(data, dict) or (expect_status and ("layout" not in data or "locked" not in data)):
            raise DisplayError("Home Display returned invalid status")
        return data

    async def status(self):
        return await self.request("GET", "status")

    async def action(self, action, **options):
        return await self.request("POST", "actions", json={"action": action, **options})

    async def unlock(self):
        result = await self.request("POST", "unlock", expect_status=False)
        if result.get("locked") is not False:
            raise DisplayError("Home Display did not confirm unlock")

    async def entity_targets(self):
        return await self.request("GET", "entity-status", expect_status=False)

    async def publish(self, states, temperatures=None, forecasts=None):
        body = {"states": states}
        if temperatures:
            body["temperatures"] = temperatures
        if forecasts:
            body["forecasts"] = forecasts
        return await self.request("PUT", "entity-status", expect_status=False, json=body)

    async def sequence(self, steps):
        result = await self.request("POST", "actions/sequence", expect_status=False, json={"steps": steps})
        if result.get("accepted") is not True:
            raise DisplayError("Home Display did not accept the action sequence")
