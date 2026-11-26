"""Unit tests for enterprise TLS truststore, proxy hints, and browser channel fallback."""

from __future__ import annotations

import asyncio
import os
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import truststore

from demo_studio_mcp import binaries, server, tts_engine


class EnterpriseSupportTests(unittest.TestCase):
    def test_os_trust_patches_edge_tts_ssl_contexts(self) -> None:
        import edge_tts.communicate
        import edge_tts.voices

        tts_engine.use_os_trust_for_edge_tts()
        self.assertIsInstance(edge_tts.communicate._SSL_CTX, truststore.SSLContext)
        self.assertIsInstance(edge_tts.voices._SSL_CTX, truststore.SSLContext)

    def test_is_ssl_error_handles_direct_chained_and_message(self) -> None:
        cert_err = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] self-signed cert")
        self.assertTrue(tts_engine.is_ssl_error(cert_err))

        try:
            try:
                raise cert_err
            except ssl.SSLCertVerificationError as inner:
                raise RuntimeError("handshake failed") from inner
        except RuntimeError as outer:
            self.assertTrue(tts_engine.is_ssl_error(outer))

        self.assertTrue(tts_engine.is_ssl_error(RuntimeError("CERTIFICATE_VERIFY_FAILED")))
        self.assertFalse(tts_engine.is_ssl_error(RuntimeError("temporary network timeout")))

    def test_tls_inspection_hints_in_provider_and_server_tools(self) -> None:
        cert_err = ssl.SSLCertVerificationError(1, "unable to get local issuer certificate")

        class _FailingCommunicate:
            def __init__(self, *_args, **_kwargs) -> None:
                pass

            async def stream(self):
                raise cert_err
                yield {}  # pragma: no cover

        with tempfile.TemporaryDirectory() as tmp:
            out_audio = Path(tmp) / "out.mp3"
            with patch("edge_tts.Communicate", _FailingCommunicate):
                with self.assertRaises(RuntimeError) as ctx:
                    asyncio.run(tts_engine.EdgeTTSProvider().synthesize("hello", "en-US-AriaNeural", out_audio))
            self.assertIn("TLS inspection", str(ctx.exception))
            self.assertNotIn("Retry, or set another provider", str(ctx.exception))

        with patch.object(server, "_list_voices", side_effect=cert_err):
            env_report = server.demo_check_environment()
            voices_report = server.demo_list_voices(provider="edge")

        self.assertIn("TLS inspection", env_report)
        self.assertIn("TLS inspection", voices_report)
        self.assertNotIn("pick provider edge, openai, or elevenlabs", voices_report)

    def test_openai_and_elevenlabs_use_os_trust_verify_context(self) -> None:
        captured_verifies: list[object] = []

        class _FakeResponse:
            status_code = 200
            content = b"fake-audio"

        class _FakeAsyncClient:
            def __init__(self, *args, **kwargs) -> None:
                captured_verifies.append(kwargs.get("verify"))

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def post(self, *_args, **_kwargs):
                return _FakeResponse()

        with tempfile.TemporaryDirectory() as tmp:
            out_audio = Path(tmp) / "tts.mp3"
            with (
                patch.object(tts_engine.httpx, "AsyncClient", _FakeAsyncClient),
                patch.object(tts_engine, "probe_duration", return_value=1.5),
            ):
                asyncio.run(tts_engine.OpenAITTSProvider("sk-test").synthesize("Hello world", "alloy", out_audio))
                asyncio.run(tts_engine.ElevenLabsProvider("el-test").synthesize("Hello world", "voice-1", out_audio))

        self.assertEqual(len(captured_verifies), 2)
        for ctx in captured_verifies:
            self.assertIsInstance(ctx, truststore.SSLContext)

        sync_get_kwargs: dict[str, object] = {}

        def _fake_get(url, **kwargs):
            sync_get_kwargs.update(kwargs)
            resp = MagicMock()
            resp.json.return_value = {"voices": []}
            return resp

        with patch("httpx.get", side_effect=_fake_get):
            server._elevenlabs_voices("el-test")
        self.assertIsInstance(sync_get_kwargs.get("verify"), truststore.SSLContext)

    def test_browser_channel_fallback_and_launch_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            edge_bin = root / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            edge_bin.parent.mkdir(parents=True, exist_ok=True)
            edge_bin.write_text("stub", encoding="utf-8")

            env = {
                "DEMO_STUDIO_BROWSER_CHANNEL": "auto",
                "PROGRAMFILES": str(root),
                "PROGRAMFILES(X86)": "",
                "LOCALAPPDATA": "",
            }
            with (
                patch.dict(os.environ, env, clear=False),
                patch.object(binaries, "_bundled_chromium_path", return_value=None),
                patch.object(binaries.shutil, "which", return_value=None),
            ):
                exe, source = binaries.browser_executable_info()
                self.assertEqual(exe, str(edge_bin))
                self.assertEqual(source, "system msedge")
                self.assertEqual(binaries.chromium_executable(), str(edge_bin))

                pw = MagicMock()
                pw.chromium.executable_path = ""
                binaries.launch_browser(pw, headless=True)
                pw.chromium.launch.assert_called_once_with(headless=True, executable_path=str(edge_bin))

            with (
                patch.dict(os.environ, {"DEMO_STUDIO_BROWSER_CHANNEL": "edge"}, clear=False),
                patch.object(binaries, "_find_system_browser", return_value=None),
            ):
                pw2 = MagicMock()
                binaries.launch_browser(pw2, headless=True)
                pw2.chromium.launch.assert_called_once_with(headless=True, channel="msedge")


if __name__ == "__main__":
    unittest.main()
