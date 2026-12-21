import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "api", Path(__file__).parent.parent / "custom_components/home_display/api.py"
)
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


class MockResponse:
    status = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def json(self):
        return {"layout": "clock", "locked": True}


class MockSession:
    def request(self, method, url, **options):
        self.last = (method, url, options)
        return self.response


class ClientTest(unittest.IsolatedAsyncioTestCase):
    async def test_success_denial_disconnect_recovery(self):
        session = MockSession()
        client = api.Client(session, "https://display.example.invalid/", "some-token")
        response = session.response = MockResponse()
        self.assertTrue((await client.status())["locked"])
        self.assertFalse(session.last[2]["allow_redirects"])
        response.status = 403
        with self.assertRaises(api.AuthenticationError):
            await client.action("lock")
        response.status = 503
        with self.assertRaises(api.DisplayError):
            await client.status()
        response.status = 200
        self.assertEqual((await client.status())["layout"], "clock")

    async def test_sequence_posts_ordered_steps_and_validates_acknowledgment(self):
        class SequenceResponse(MockResponse):
            async def json(self):
                return {"accepted": True}

        session = MockSession()
        session.response = SequenceResponse()
        client = api.Client(session, "https://display.example.invalid", "some-token")
        steps = [{"action": "camera.show", "target": "overlay"},
                 {"action": "wait", "seconds": 10},
                 {"action": "camera.hide", "target": "overlay"}]
        await client.sequence(steps)
        self.assertEqual(session.last[:2], ("POST", "https://display.example.invalid/v1/actions/sequence"))
        self.assertEqual(session.last[2]["json"], {"steps": steps})
        self.assertFalse(session.last[2]["allow_redirects"])
        session.response = MockResponse()
        with self.assertRaises(api.DisplayError):
            await client.sequence(steps)

    async def test_unlock_uses_dedicated_endpoint_and_requires_confirmation(self):
        class UnlockResponse(MockResponse):
            async def json(self):
                return {"locked": False}

        session = MockSession()
        session.response = UnlockResponse()
        client = api.Client(session, "https://display.example.invalid", "unlock-token")
        await client.unlock()
        self.assertEqual(session.last[:2], ("POST", "https://display.example.invalid/v1/unlock"))
        self.assertEqual(session.last[2]["headers"]["Authorization"], "Bearer unlock-token")
        self.assertFalse(session.last[2]["allow_redirects"])
        session.response = MockResponse()
        with self.assertRaisesRegex(api.DisplayError, "did not confirm unlock"):
            await client.unlock()

    def test_insecure_or_credentialled_url_rejected(self):
        for value in ("http://display.example.invalid", "https://user:pass@example.invalid"):
            with self.assertRaises(ValueError):
                api.validate_url(value)


class CapabilityTest(unittest.TestCase):
    def test_advertised_actions_are_instance_specific(self):
        from pathlib import Path
        import runpy

        path = Path(__file__).parents[1] / "custom_components/home_display/capabilities.py"
        supported = runpy.run_path(str(path))["supported_actions"]
        self.assertIn("lock", supported({}))
        self.assertEqual(supported({"capabilities": {"actions": ["select", "countdown.start"]}}),
                         {"select", "countdown.start"})
        self.assertEqual(supported({"capabilities": {"actions": []}}), set())
