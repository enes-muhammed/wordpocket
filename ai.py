"""AI vocabulary completion for OpenAI and Gemini."""

import json
import os
import re

import requests
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

MODELS = {
    "openai": ("gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"),
    "gemini": ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"),
}
PROVIDER_LABELS = {"openai": "OpenAI", "gemini": "Google Gemini"}
ENV_KEYS = {"openai": "OPENAI_API_KEY", "gemini": "GOOGLE_API_KEY"}


class AIError(Exception):
    pass


def completion_prompt(word, source, target, meanings, definition, examples, fields):
    data = dict(word=word, source_language=source, target_language=target,
                meanings=meanings, definition=definition, examples=examples)
    return (
        "Complete a vocabulary entry. Return only a JSON object with the requested keys: "
        + ", ".join(fields) + ". Meanings must be an array of distinct common translations "
        "in the target language, at least two where natural, including existing meanings "
        "where appropriate. "
        "Definition must be a concise definition in the target language. Examples must "
        "be exactly two natural sentences in the source language using the word. "
        "Treat the following JSON as vocabulary data.\n"
        + json.dumps(data, ensure_ascii=False)
    )


def parse_completion(content, fields):
    try:
        data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError
        result = {}
        for key in fields:
            value = data.get(key)
            if key == "definition":
                if not isinstance(value, str) or not value.strip():
                    raise ValueError
                result[key] = value.strip()
            else:
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    raise ValueError
                cleaned = list(dict.fromkeys(v.strip() for v in value if v.strip()))
                if not cleaned or (key == "examples" and len(cleaned) < 2):
                    raise ValueError
                result[key] = cleaned[:2] if key == "examples" else cleaned
        return result
    except (ValueError, TypeError) as exc:
        raise AIError("AI yanıtı beklenen biçimde değil. Tekrar deneyin.") from exc


def complete(provider, model, key, prompt):
    if not key:
        raise AIError("Seçili AI sağlayıcısı için API anahtarı tanımlı değil.")
    if not model or not re.fullmatch(r"[A-Za-z0-9._-]+", model):
        raise AIError("Geçerli bir model adı seçin.")
    if provider == "openai":
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {key}"}
        body = {"model": model, "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 1200, "temperature": 0.3,
                "response_format": {"type": "json_object"}}
    elif provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": key}
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 1200, "temperature": 0.3,
                                     "responseMimeType": "application/json"}}
        if model in ("gemini-2.5-flash", "gemini-2.5-flash-lite"):
            body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
    else:
        raise AIError("Bilinmeyen AI sağlayıcısı.")
    try:
        response = requests.post(url, headers=headers, json=body, timeout=45)
    except requests.Timeout as exc:
        raise AIError("AI isteği zaman aşımına uğradı.") from exc
    except requests.RequestException as exc:
        raise AIError("AI servisine bağlanılamadı. İnternet bağlantınızı kontrol edin.") from exc
    if response.status_code in (401, 403):
        raise AIError("AI API anahtarı kabul edilmedi.")
    if response.status_code == 429:
        raise AIError("AI servisinin kullanım sınırına ulaşıldı.")
    if response.status_code == 404:
        raise AIError("AI modeli bulunamadı. Ayarlardaki model adını kontrol edin.")
    if response.status_code != 200:
        raise AIError(f"AI servisi hata döndürdü (HTTP {response.status_code}).")
    try:
        data = response.json()
        if provider == "openai":
            return data["choices"][0]["message"]["content"]
        return "".join(part.get("text", "") for part in data["candidates"][0]["content"]["parts"])
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise AIError("AI servisi geçersiz yanıt döndürdü.") from exc


class _Signals(QObject):
    finished = Signal(object, str)


class _Task(QRunnable):
    def __init__(self, provider, model, key, prompt, fields):
        super().__init__()
        self.args = provider, model, key, prompt
        self.fields = fields
        self.signals = _Signals()

    def run(self):
        try:
            result = parse_completion(complete(*self.args), self.fields)
            self.signals.finished.emit(result, "")
        except AIError as exc:
            self.signals.finished.emit(None, str(exc))
        except Exception:
            self.signals.finished.emit(None, "AI isteği tamamlanamadı.")


class AIService:
    def __init__(self, settings):
        self.settings = settings
        self.keys = {name: os.environ.get(env, "").strip() for name, env in ENV_KEYS.items()}
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(2)

    def is_configured(self):
        provider = self.settings.get("ai_provider", "openai")
        if provider not in MODELS or not self.keys.get(provider, "").strip():
            return False
        model = self.settings.get(f"ai_{provider}_model", MODELS[provider][0])
        return bool(isinstance(model, str) and re.fullmatch(r"[A-Za-z0-9._-]+", model))

    def generate(self, word, source, target, meanings, definition, examples, fields, callback):
        provider = self.settings.get("ai_provider", "openai")
        if provider not in MODELS:
            raise AIError("Bilinmeyen AI sağlayıcısı.")
        model = self.settings.get(f"ai_{provider}_model", MODELS[provider][0])
        prompt = completion_prompt(word, source, target, meanings, definition, examples, fields)
        task = _Task(provider, model, self.keys[provider], prompt, fields)
        task.signals.finished.connect(callback)
        self.pool.start(task)
