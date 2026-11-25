"""
Text to speech for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Edge TTS is the default. OpenAI and ElevenLabs are used only when a key
is available. Those two providers do not return word timings, so timings
are estimated from the audio duration.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Protocol

import httpx

from demo_studio_mcp.binaries import probe_duration
from demo_studio_mcp.models import Settings, WordTiming


class TTSProvider(Protocol):
    name: str

    async def synthesize(self, text: str, voice: str, out_path: Path) -> list[WordTiming]: ...


class EdgeTTSProvider:
    """edge-tts WordBoundary offsets are 100-nanosecond ticks."""

    name = "edge"

    async def synthesize(self, text: str, voice: str, out_path: Path) -> list[WordTiming]:
        import edge_tts

        communicate = edge_tts.Communicate(text, voice or "en-US-AriaNeural", boundary="WordBoundary")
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
            raise RuntimeError(
                f"edge-tts failed ({exc}). Retry, or set another provider with demo_set_tts_credentials."
            ) from exc
        if not out_path.is_file() or out_path.stat().st_size == 0:
            raise RuntimeError("edge-tts returned no audio. Retry, or use another provider.")
        return words


class OpenAITTSProvider:
    name = "openai"

    def __init__(self, api_key: str):
        self._api_key = api_key

    async def synthesize(self, text: str, voice: str, out_path: Path) -> list[WordTiming]:
        payload = {"model": "tts-1", "voice": voice or "alloy", "input": text}
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                "https://api.openai.com/v1/audio/speech",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
            )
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

    async def synthesize(self, text: str, voice: str, out_path: Path) -> list[WordTiming]:
        voice_id = voice or "21m00Tcm4TlvDq8ikWAM"
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                headers={"xi-api-key": self._api_key, "accept": "audio/mpeg"},
                json={"text": text, "model_id": "eleven_multilingual_v2"},
            )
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


def synthesize_to_file(provider: TTSProvider, text: str, voice: str, out_path: Path) -> list[WordTiming]:
    return asyncio.run(provider.synthesize(text, voice, out_path))
