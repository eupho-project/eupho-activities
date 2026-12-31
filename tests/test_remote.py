import asyncio
import json
import ssl
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch

from llm import ChatModel, Observation, Unavailable
from test_model import answer
from test_timeline import DEFAULTS, WINDOW, page, record


def config():
    return {
        "llm": {
            "base_url": "https://service.example:8443/custom/v1/",
            "api_key": "synthetic-secret",
            "model": "org/demo",
        }
    }


class RemoteTests(unittest.IsolatedAsyncioTestCase):
    def test_endpoint_and_secret(self):
        model = ChatModel.from_config(config())
        self.assertTrue(model.remote)
        self.assertEqual(
            model.endpoint, "https://service.example:8443/custom/v1/chat/completions"
        )
        self.assertEqual(
            ChatModel(model.endpoint, model.model).endpoint, model.endpoint
        )
        self.assertNotIn(model.api_key, repr(model))
        self.assertNotIn(model.api_key.encode(), model.payload([]))
        self.assertNotIn("thinking", json.loads(model.payload([])))
        deepseek = ChatModel("https://api.deepseek.com", "deepseek-flash")
        self.assertEqual(
            json.loads(deepseek.payload([]))["thinking"], {"type": "disabled"}
        )
        for url in (
            "http://remote.example",
            "https://u:pw@example.com",
            "https://example.com/?key=token",
            "https://example.com/#target",
            "https://example.com:0",
            "https://example.com/a/../b",
            "https://example.com\r\n",
            "file:///tmp/secret",
        ):
            with self.assertRaises(ValueError):
                ChatModel(url, "test")
        with self.assertRaises(ValueError):
            ChatModel("https://example.com", "test", "fake\r\nX-Header: value")

    async def test_tls_bearer_and_no_redirect(self):
        model = ChatModel.from_config(config())
        reader = asyncio.StreamReader()
        reader.feed_data(
            b"HTTP/1.1 307 Temporary Redirect\r\nLocation: https://other.example\r\nContent-Length: 0\r\n\r\n"
        )
        writer = Mock()
        writer.drain = AsyncMock()
        with patch(
            "llm.asyncio.open_connection", return_value=(reader, writer)
        ) as connect:
            with self.assertRaises(Unavailable):
                await model.classify([Observation(1, 5, "journal", "synthetic")], False)
        connect.assert_awaited_once()
        self.assertEqual(connect.await_args.args, ("service.example", 8443))
        options = connect.await_args.kwargs
        self.assertEqual(options["server_hostname"], "service.example")
        self.assertEqual(options["ssl"].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(options["ssl"].check_hostname)
        raw = b"".join(call.args[0] for call in writer.write.call_args_list)
        self.assertTrue(raw.startswith(b"POST /custom/v1/chat/completions HTTP/1.1"))
        self.assertIn(b"Authorization: Bearer synthetic-secret\r\n", raw)
        writer.close.assert_called_once()

    @unittest.skipUnless(sys.platform == "linux", "Tenon SDK requires Linux")
    async def test_core_permissions_and_explicit_remote_action(self):
        from main import Activities

        peer = Mock()
        peer.select.return_value = "binding"
        peer.call = AsyncMock(
            return_value=page(record("journal", "n", "10:00", "10:05", "翻开书"))
        )
        app = Activities(peer)
        await app.initialize(config())
        desc = app.description
        self.assertNotIn("synthetic-secret", json.dumps(desc))
        self.assertEqual(desc["exports"]["browse"], {"permissions": ["records.read"]})
        need = desc["exports"]["browse_remote"]
        self.assertEqual(
            set(need["permissions"]), {"records.read", "model.invoke", "data.egress"}
        )
        self.assertEqual(need["scope_ids"], [desc["egress_scopes"][0]["id"]])
        self.assertEqual(desc["egress_scopes"][0]["target"], app.model.endpoint)
        args = {
            "input": WINDOW,
            "user_context": "ctx",
            "subject": "test",
            "method": "browse",
            "settings": DEFAULTS,
        }
        with patch(
            "llm.post", return_value=answer({"label": "阅读", "refs": [0]})
        ) as send:
            ordinary = await app.call(1, args, 10)
            self.assertEqual(ordinary["body"]["engine"], "rules")
            self.assertNotIn("synthetic-secret", str(ordinary))
            off = args | {
                "method": "browse_remote",
                "settings": DEFAULTS | {"use_llm": False},
            }
            disabled = await app.call(2, off, 10)
            self.assertNotIn("remote", disabled["body"])
            send.assert_not_called()
            remote = await app.call(3, args | {"method": "browse_remote"}, 10)
            send.assert_awaited_once()
            self.assertEqual(remote["body"]["engine"], "remote")
            self.assertNotIn("synthetic-secret", str(remote))
        other = Activities(peer)
        await other.initialize({})
        refused = await other.call(4, args | {"method": "browse_remote"}, 10)
        self.assertEqual(refused["error"]["code"], "method-not-exported")
