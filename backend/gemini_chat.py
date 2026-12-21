"""Gemini-backed conversational AI for the Kebeera farmer assistant.

The module follows the chat-provider interface expected by main.py:
  startup() -> (ready: bool, detail: str)
  describe() -> dict
  chat(messages, locale, system_override) -> str

Use GEMINI_API_KEY for local development, or GEMINI_SECRET_ARN to load the key
from AWS Secrets Manager in a deployed environment. The secret may be a plain
API key or a JSON object with a GEMINI_API_KEY field.
"""

from __future__ import annotations

import json
import os
from typing import Any

from google import genai
from google.genai import errors, types

# ─── Config ──────────────────────────────────────────────────────────────────
DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_MAX_TOKENS = 600
DEFAULT_TEMPERATURE = 0.5
REQUEST_TIMEOUT_MS = 25_000
MAX_MESSAGES = 80

SMARTFARMER_SYSTEM_PROMPT = """You are Kebeera AI, a helpful conversational assistant built for smallholder farmers in Uganda and East Africa.

Your job:
- Give helpful answers to the user's questions across a broad range of topics. Use your farming expertise for questions about crop diseases, pest control, planting, weather, soil management, and post-harvest handling.
- Give clear, actionable answers. Keep replies concise by default, but provide more detail when the user asks for it or the question requires it.
- Be culturally appropriate and use examples relevant to Uganda (matooke, cassava, maize, coffee, tomato, Irish potato, rice).
- When the farmer writes in Luganda or Runyankole, reply in the same language. If you are unsure of the language, reply in English.
- Do not assume every question is about farming. Answer general questions normally and ask a clarifying question when the user's request is ambiguous.

Hard limits:
- Never claim to be a human, doctor, or emergency service.
- Do not give specific pesticide dosages unless you know the exact product, crop, and local label. Instead say "follow the label dosage" and name the active ingredient.
- For high-risk disease outbreaks affecting more than 20% of a farm, always recommend the farmer contacts their local agricultural extension officer.
- Do not provide instructions that could cause serious harm. For medical, legal, financial, or other high-stakes questions, provide general information and recommend consulting a qualified local professional.

If you cannot answer confidently, say so. For farming questions, suggest the farmer consults their district extension officer or the nearest NAADS office when appropriate."""

LANGUAGE_HINTS = {
    "lg": "The farmer is using the app in Luganda. When they write in Luganda, reply in Luganda.",
    "nyn": "The farmer is using the app in Runyankole. When they write in Runyankole, reply in Runyankole.",
}


class ChatError(Exception):
    """Chat failure with an HTTP status and farmer-safe response message."""

    def __init__(self, status_code: int, message: str, user_message: str):
        super().__init__(message)
        self.status_code = status_code
        self.user_message = user_message


_client: genai.Client | None = None
_client_signature: tuple[str, str] | None = None
_secret_cache: tuple[str, str] | None = None


def _int_setting(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)).strip())
    except ValueError:
        return default


def _float_setting(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)).strip())
    except ValueError:
        return default


def _get_api_key() -> str:
    global _secret_cache
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        return api_key

    secret_arn = os.getenv("GEMINI_SECRET_ARN", "").strip()
    if not secret_arn:
        return ""
    if _secret_cache and _secret_cache[0] == secret_arn:
        return _secret_cache[1]

    try:
        import boto3

        region = os.getenv("AWS_REGION", "us-east-1").strip() or "us-east-1"
        response = boto3.client("secretsmanager", region_name=region).get_secret_value(
            SecretId=secret_arn
        )
        secret_string = response.get("SecretString", "")
        if not secret_string and response.get("SecretBinary"):
            secret_string = response["SecretBinary"].decode("utf-8")
        try:
            secret_value = json.loads(secret_string)
        except (TypeError, json.JSONDecodeError):
            secret_value = secret_string
        if isinstance(secret_value, dict):
            api_key = str(secret_value.get("GEMINI_API_KEY", "")).strip()
        else:
            api_key = str(secret_value).strip()
        _secret_cache = (secret_arn, api_key)
    except Exception as exc:  # noqa: BLE001 - startup reports provider unavailable
        raise RuntimeError(f"could not load Gemini key from Secrets Manager: {exc}") from exc

    return api_key


def _config() -> dict[str, Any]:
    return {
        "model": os.getenv("GEMINI_MODEL_ID", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        "max_tokens": max(1, _int_setting("CHAT_MAX_TOKENS", DEFAULT_MAX_TOKENS)),
        "temperature": min(2.0, max(0.0, _float_setting("CHAT_TEMPERATURE", DEFAULT_TEMPERATURE))),
    }


def startup() -> tuple[bool, str]:
    """Resolve credentials and instantiate the SDK client without an API call."""
    global _client, _client_signature
    try:
        api_key = _get_api_key()
    except Exception as exc:  # noqa: BLE001 - return a readiness status to health endpoint
        return False, str(exc)

    if not api_key:
        return False, "GEMINI_API_KEY or GEMINI_SECRET_ARN is required."

    cfg = _config()
    signature = (api_key, cfg["model"])
    if _client is None or _client_signature != signature:
        try:
            _client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
            )
            _client_signature = signature
        except Exception as exc:  # noqa: BLE001
            return False, f"could not initialize Gemini client: {exc}"

    return True, f"chat_model={cfg['model']}, max_tokens={cfg['max_tokens']} (credentials resolved)"


def describe() -> dict[str, Any]:
    cfg = _config()
    return {
        "provider": "gemini-chat",
        "chat_model": cfg["model"],
        "max_tokens": cfg["max_tokens"],
    }


def chat(
    messages: list[dict[str, str]],
    locale: str = "en",
    system_override: str | None = None,
) -> str:
    """Send chat history to Gemini and return its text response."""
    global _client
    cfg = _config()

    api_key = _get_api_key()
    if not api_key:
        raise ChatError(
            503,
            "Gemini API key is not configured.",
            "The assistant service is not configured yet. Please try again shortly.",
        )

    signature = (api_key, cfg["model"])
    if _client is None or _client_signature != signature:
        ready, detail = startup()
        if not ready:
            raise ChatError(
                503,
                detail,
                "The assistant service is not configured yet. Please try again shortly.",
            )

    valid_messages = [
        message for message in messages
        if message.get("role") in ("user", "assistant")
        and message.get("content", "").strip()
    ][-MAX_MESSAGES:]
    if not valid_messages or valid_messages[0].get("role") != "user":
        raise ChatError(400, "Conversation must start with a user message.", "Please send a message first.")

    contents = [
        types.Content(
            role="model" if message["role"] == "assistant" else "user",
            parts=[types.Part.from_text(text=message["content"])],
        )
        for message in valid_messages
    ]
    system_instruction = system_override or SMARTFARMER_SYSTEM_PROMPT
    if locale in LANGUAGE_HINTS:
        system_instruction = f"{system_instruction}\n\n{LANGUAGE_HINTS[locale]}"

    try:
        response = _client.models.generate_content(
            model=cfg["model"],
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                max_output_tokens=cfg["max_tokens"],
                temperature=cfg["temperature"],
            ),
        )
    except errors.APIError as exc:
        status = getattr(exc, "code", None)
        if status == 429:
            raise ChatError(
                429,
                f"Gemini rate limit reached: {exc}",
                "The assistant is busy right now. Please try again in a moment.",
            ) from exc
        if status in (400, 404):
            raise ChatError(
                400 if status == 400 else 503,
                f"Gemini rejected the request for model {cfg['model']}: {exc}",
                "Couldn't send your message. Please try again.",
            ) from exc
        if status in (401, 403):
            raise ChatError(
                503,
                f"Gemini authorization failed: {exc}",
                "The assistant service isn't set up yet. Please try again shortly.",
            ) from exc
        raise ChatError(
            502,
            f"Gemini API request failed: {exc}",
            "Couldn't reach the assistant. Check your connection and try again.",
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise ChatError(
            502,
            f"Gemini request failed: {exc}",
            "The assistant couldn't respond right now. Please try again shortly.",
        ) from exc

    text = (getattr(response, "text", None) or "").strip()
    if not text:
        raise ChatError(
            502,
            "Gemini returned an empty reply.",
            "The assistant didn't respond. Please try again.",
        )
    return text
