"""Speech in and out.

STT: Groq-hosted Whisper. A vocabulary prompt nudges it toward Indian market
company names and tickers, which it otherwise tends to mangle.

TTS: ElevenLabs when a key is configured. Without one the endpoint reports
itself unavailable and the frontend speaks with the browser's own voice.
"""

from collections.abc import Iterator

import httpx

from app.config import get_settings

GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
ELEVENLABS_TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"

_STT_VOCAB_PROMPT = (
    "Stock market question. Nifty, Sensex, NSE, BSE, SEBI, SIP, mutual fund, NAV, "
    "P/E ratio, EPS, Reliance, TCS, Infosys, HDFC Bank, ICICI Bank, Bajaj Finance, "
    "Bajaj Finserv, Kotak, Axis Bank, Tata Motors, Tata Steel, Maruti, Wipro, "
    "HCL Tech, Larsen, ITC, Hindustan Unilever, Adani, Sun Pharma, Asian Paints."
)

# Whisper tends to emit these on silence or a mic click.
_SILENCE_HALLUCINATIONS = {"", "you", "thank you.", "thanks for watching!", "bye.", "."}


class VoiceUnavailable(RuntimeError):
    pass


def transcribe(audio: bytes, filename: str, content_type: str) -> str:
    settings = get_settings()
    if not settings.groq_api_key:
        raise VoiceUnavailable("speech-to-text is not configured (GROQ_API_KEY)")

    response = httpx.post(
        GROQ_STT_URL,
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        files={"file": (filename, audio, content_type)},
        data={
            "model": settings.groq_stt_model,
            "prompt": _STT_VOCAB_PROMPT,
            "response_format": "json",
            "temperature": "0",
        },
        timeout=30,
    )
    response.raise_for_status()
    text = response.json().get("text", "").strip()
    return "" if text.lower() in _SILENCE_HALLUCINATIONS else text


def tts_available() -> bool:
    return bool(get_settings().elevenlabs_api_key)


def synthesize(text: str) -> bytes:
    settings = get_settings()
    if not settings.elevenlabs_api_key:
        raise VoiceUnavailable("text-to-speech is not configured (ELEVENLABS_API_KEY)")

    response = httpx.post(
        ELEVENLABS_TTS_URL.format(voice_id=settings.elevenlabs_voice_id),
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": settings.elevenlabs_api_key},
        # Flash is ElevenLabs' low-latency model — the right trade for a
        # back-and-forth conversation.
        json={"text": text, "model_id": "eleven_flash_v2_5"},
        timeout=60,
    )
    response.raise_for_status()
    return response.content


_tts_http = httpx.Client(timeout=httpx.Timeout(30, connect=5))


def open_speech_stream(text: str) -> Iterator[bytes]:
    """ElevenLabs' streaming endpoint: MP3 bytes arrive while the audio is
    still being generated, so playback can start within a few hundred ms.

    Raises before yielding anything if the provider rejects the request, so
    the caller can still answer with a proper error status.
    """
    settings = get_settings()
    if not settings.elevenlabs_api_key:
        raise VoiceUnavailable("text-to-speech is not configured (ELEVENLABS_API_KEY)")

    request = _tts_http.build_request(
        "POST",
        ELEVENLABS_TTS_URL.format(voice_id=settings.elevenlabs_voice_id) + "/stream",
        params={"output_format": "mp3_44100_64"},
        headers={"xi-api-key": settings.elevenlabs_api_key},
        json={"text": text, "model_id": "eleven_flash_v2_5"},
    )
    response = _tts_http.send(request, stream=True)
    if response.status_code != 200:
        response.read()
        response.close()
        raise httpx.HTTPStatusError(
            f"TTS provider error {response.status_code}: {response.text[:300]}", request=request, response=response
        )

    def chunks() -> Iterator[bytes]:
        try:
            yield from response.iter_bytes()
        finally:
            response.close()

    return chunks()
