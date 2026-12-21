import re
from groq import Groq
from config import Config

ALLOWED_AUDIO_EXTENSIONS = {
    ".ogg", ".webm", ".mp3", ".wav", ".m4a", ".mp4", ".mpeg", ".mpga", ".flac"
}

MIN_AUDIO_BYTES = 500

WHISPER_PROMPT = (
    "Pakistani personal finance voice note in English, Urdu, or Roman Urdu. "
    "Rs. 500, 1500, 2500, 10000, petrol, bijli ka bill, gas bill, internet, "
    "biryani, chai, samosa, nashta, Uber, InDrive, Careem, Daraz, salary, "
    "freelance, pocket money, dukan, kiraya, dawai, grocery, sabzi, "
    "روپے، پیٹرول، بجلی کا بل، تنخواہ، کرایہ، دکان، دوائی، سبزی، بریانی، چائے، "
    "پانچ سو، ڈیڑھ ہزار، ڈھائی ہزار، پانچ ہزار، ایک لاکھ"
)

URDU_DIGIT_TABLE = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)

HALLUCINATION_PHRASES = {
    "thank you",
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "subtitles by",
    "you",
    "bye",
    "شکریہ",
    "دیکھنے کا شکریہ",
}


def _get_groq_client() -> Groq:
    api_key = Config.GROQ_API_KEY
    if not api_key or api_key.startswith("gsk_your_"):
        raise ValueError("GROQ_API_KEY is missing or still set to the placeholder value in backend/.env")
    return Groq(api_key=api_key)


def _is_hallucination(text: str) -> bool:
    cleaned = re.sub(r"[.!?,،۔\s]+", " ", text.lower()).strip()
    return not cleaned or cleaned in HALLUCINATION_PHRASES


def transcribe_audio(audio_bytes: bytes, filename: str = "audio.ogg") -> str:
    """Stage 1 (ASR): Transcribes raw audio bytes to text using Groq Whisper."""
    if not audio_bytes or len(audio_bytes) < MIN_AUDIO_BYTES:
        raise ValueError("Audio clip is empty or too short. Please speak clearly and try again.")

    client = _get_groq_client()

    params = {
        "file": (filename, audio_bytes),
        "model": Config.ASR_MODEL,
        "response_format": "text",
        "temperature": 0.0,
        "prompt": WHISPER_PROMPT,
    }
    if Config.ASR_LANGUAGE:
        params["language"] = Config.ASR_LANGUAGE

    transcription = client.audio.transcriptions.create(**params)

    transcript = str(transcription).strip().translate(URDU_DIGIT_TABLE)
    if _is_hallucination(transcript):
        raise ValueError("Could not hear speech clearly. Please record again.")

    return transcript