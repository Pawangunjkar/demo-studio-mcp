"""
Text to speech for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Edge TTS is the default. OpenAI and ElevenLabs are used only when a key
is available. Those two providers do not return word timings, so timings
are estimated from the audio duration.
"""

from __future__ import annotations

import asyncio
import ssl
from pathlib import Path
from typing import Protocol

import httpx
import truststore

from demo_studio_mcp.binaries import probe_duration
from demo_studio_mcp.models import Settings, WordTiming

TLS_INSPECTION_HINT = (
    "TLS inspection / corporate proxy detected; a root certificate is not trusted. "
    "Ensure the proxy root CA is installed in the OS trust store."
)


def os_trust_ssl_context() -> ssl.SSLContext:
    """Build an SSLContext backed by the operating system trust store."""
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def use_os_trust_for_edge_tts() -> None:
    """Configure edge-tts modules to verify TLS using the OS certificate store."""
    import edge_tts.communicate
    import edge_tts.voices

    ctx = os_trust_ssl_context()
    edge_tts.communicate._SSL_CTX = ctx
    edge_tts.voices._SSL_CTX = ctx


def is_ssl_error(exc: BaseException) -> bool:
    """Return True if *exc* or its cause chain represents a TLS verification failure."""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, ssl.SSLCertVerificationError):
            return True
        msg = str(cur)
        if "CERTIFICATE_VERIFY_FAILED" in msg or "SSLCertVerificationError" in msg:
            return True
        cur = cur.__cause__ or cur.__context__
    return False


class TTSProvider(Protocol):
    name: str

    async def synthesize(self, text: str, voice: str, out_path: Path, prosody: dict | None = None) -> list[WordTiming]: ...


class EdgeTTSProvider:
    """edge-tts WordBoundary offsets are 100-nanosecond ticks."""

    name = "edge"

    async def synthesize(self, text: str, voice: str, out_path: Path, prosody: dict | None = None) -> list[WordTiming]:
        import edge_tts

        use_os_trust_for_edge_tts()
        extra = {key: value for key, value in (prosody or {}).items() if key in ("rate", "pitch", "volume") and value}
        communicate = edge_tts.Communicate(text, voice or "en-US-AriaNeural", boundary="WordBoundary", **extra)
        words: list[WordTiming] = []
        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with out_path.open("wb") as audio:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio" and chunk.get("data"):
                        audio.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start = float(chunk["offset"]) / 10_000_000
                        end = start + float(chunk["duration"]) / 10_000_000
                        words.append(WordTiming(text=str(chunk.get("text") or ""), start_sec=start, end_sec=end))
        except Exception as exc:
            if is_ssl_error(exc):
                raise RuntimeError(f"edge-tts failed ({exc}). {TLS_INSPECTION_HINT}") from exc
            raise RuntimeError(
                f"edge-tts failed ({exc}). Retry, or set another provider with demo_set_tts_credentials."
            ) from exc
        if not out_path.is_file() or out_path.stat().st_size == 0:
            raise RuntimeError("edge-tts returned no audio. Retry, or use another provider.")
        return words


def _openai_speed(rate: str | None) -> float | None:
    """Convert an edge-tts style rate string like '+12.5%' or '-10%' to OpenAI speed."""
    if not rate:
        return None
    cleaned = rate.strip()
    if not cleaned or cleaned in ("+0%", "0%", "-0%"):
        return None
    try:
        pct = float(cleaned.rstrip("%"))
    except ValueError as exc:
        raise RuntimeError(f"Invalid voice_rate {rate!r} for OpenAI TTS (expected e.g. '+10%' or '-15%').") from exc
    return round(min(4.0, max(0.25, 1.0 + pct / 100.0)), 3)


class OpenAITTSProvider:
    name = "openai"

    def __init__(self, api_key: str):
        self._api_key = api_key

    async def synthesize(self, text: str, voice: str, out_path: Path, prosody: dict | None = None) -> list[WordTiming]:
        payload: dict[str, object] = {"model": "tts-1", "voice": voice or "alloy", "input": text}
        speed = _openai_speed((prosody or {}).get("rate"))
        if speed is not None:
            payload["speed"] = speed
        try:
            async with httpx.AsyncClient(timeout=120, verify=os_trust_ssl_context()) as client:
                response = await client.post(
                    "https://api.openai.com/v1/audio/speech",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            if is_ssl_error(exc):
                raise RuntimeError(f"OpenAI TTS TLS error ({exc}). {TLS_INSPECTION_HINT}") from exc
            raise RuntimeError(f"OpenAI TTS request failed: {exc}") from exc
        if response.status_code >= 400:
            raise RuntimeError(f"OpenAI TTS failed with HTTP {response.status_code}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(response.content)
        duration = probe_duration(out_path)
        return estimate_timings(text, duration)


class ElevenLabsProvider:
    name = "elevenlabs"

    def __init__(self, api_key: str):
        self._api_key = api_key

    async def synthesize(self, text: str, voice: str, out_path: Path, prosody: dict | None = None) -> list[WordTiming]:
        voice_id = voice or "21m00Tcm4TlvDq8ikWAM"
        try:
            async with httpx.AsyncClient(timeout=120, verify=os_trust_ssl_context()) as client:
                response = await client.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                    headers={"xi-api-key": self._api_key, "accept": "audio/mpeg"},
                    json={"text": text, "model_id": "eleven_multilingual_v2"},
                )
        except httpx.HTTPError as exc:
            if is_ssl_error(exc):
                raise RuntimeError(f"ElevenLabs TTS TLS error ({exc}). {TLS_INSPECTION_HINT}") from exc
            raise RuntimeError(f"ElevenLabs TTS request failed: {exc}") from exc
        if response.status_code >= 400:
            raise RuntimeError(f"ElevenLabs TTS failed with HTTP {response.status_code}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(response.content)
        duration = probe_duration(out_path)
        return estimate_timings(text, duration)


def get_provider(name: str | None, credentials) -> TTSProvider:
    provider = (name or "edge").strip().lower()
    if provider in ("edge", "edge-tts"):
        return EdgeTTSProvider()
    if provider == "openai":
        key = credentials.get_key("openai")
        if not key:
            raise RuntimeError("OpenAI key is not set. Call demo_set_tts_credentials first.")
        return OpenAITTSProvider(key)
    if provider == "elevenlabs":
        key = credentials.get_key("elevenlabs")
        if not key:
            raise RuntimeError("ElevenLabs key is not set. Call demo_set_tts_credentials first.")
        return ElevenLabsProvider(key)
    raise RuntimeError("tts_provider must be edge, openai, or elevenlabs")


def estimate_timings(text: str, duration: float) -> list[WordTiming]:
    words = [part for part in text.split() if part]
    if not words or duration <= 0:
        return []
    weights = [max(1, len(word)) for word in words]
    total = sum(weights)
    cursor = 0.0
    timings: list[WordTiming] = []
    for word, weight in zip(words, weights):
        span = duration * weight / total
        timings.append(WordTiming(text=word, start_sec=cursor, end_sec=cursor + span, estimated=True))
        cursor += span
    return timings


def shift_timings(words: list[WordTiming], padding: float) -> list[WordTiming]:
    return [
        WordTiming(
            text=word.text,
            start_sec=word.start_sec + padding,
            end_sec=word.end_sec + padding,
            estimated=word.estimated,
        )
        for word in words
    ]


def scene_duration(settings: Settings, audio_sec: float, last_step_sec: float = 0) -> float:
    padded = settings.scene_padding_before_sec + max(0.0, audio_sec) + settings.scene_padding_after_sec
    return max(settings.min_scene_duration_sec, padded, last_step_sec)


DEFAULT_PROSODY = {"rate": "+0%", "pitch": "+0Hz", "volume": "+0%"}


def synthesize_to_file(provider: TTSProvider, text: str, voice: str, out_path: Path, prosody: dict | None = None) -> list[WordTiming]:
    """prosody holds edge-tts style rate, pitch and volume; it is only passed when it differs from the defaults."""
    if prosody and {key: prosody.get(key, value) for key, value in DEFAULT_PROSODY.items()} != DEFAULT_PROSODY:
        return asyncio.run(provider.synthesize(text, voice, out_path, prosody=prosody))  # type: ignore[call-arg]
    return asyncio.run(provider.synthesize(text, voice, out_path))
