"""Online translation using the free, keyless MyMemory API.

No API key or account is required. Requests are cached in SQLite and executed on
a background worker so the UI never blocks on the network. If the provider
fails, an error result is returned; the application never silently switches to a
paid provider.
"""

from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

import requests
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from core import MYMEMORY_ENDPOINT, CAPITALIZE, LANGUAGES
from database import normalize

PROVIDERS = ("google", "mymemory", "deepl")
PROVIDER_NAMES = {"google": "Google Translate", "mymemory": "MyMemory", "deepl": "DeepL"}
GOOGLE_URL = "https://translate.googleapis.com/translate_a/single"
DEEPL_URLS = ("https://api-free.deepl.com/v2/translate", "https://api.deepl.com/v2/translate")

# Internal language identifiers remain stable. Each provider gets its own codes.
GOOGLE_CODES = {key: lang.code for key, lang in LANGUAGES.items()}
GOOGLE_CODES.update(HEB="he", FIL="fil", CMN="zh-CN")
MYMEMORY_CODES = {key: lang.code for key, lang in LANGUAGES.items()}
DEEPL_CODES = dict(ARA="AR", BUL="BG", CES="CS", DAN="DA", NLD="NL", ENG="EN",
                   FIN="FI", FRE="FR", GER="DE", ELL="EL", HEB="HE", HUN="HU",
                   IND="ID", ITA="IT", JPN="JA", KOR="KO", NOR="NB", POL="PL",
                   POR="PT", RON="RO", RUS="RU", SLK="SK", SPA="ES", SWE="SV",
                   THA="TH", TUR="TR", UKR="UK", VIE="VI", CMN="ZH")
PROVIDER_CODES = {"google": GOOGLE_CODES, "mymemory": MYMEMORY_CODES, "deepl": DEEPL_CODES}

# Maximum characters accepted by a single MyMemory request.
MAX_QUERY_LENGTH = 480

# A start/end tag as returned by XLIFF-like providers, e.g. <g id="1">…</g>.
_TEXT_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>")
# A named or numeric HTML/XML entity, e.g. &amp; &#39; &#x27;
_ENTITY_RE = re.compile(r"&(?:#[0-9]+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);")
# Tags whose (usually non-translatable) contents must be dropped entirely.
_IGNORED_TAGS = {"script", "style"}


class _MarkupTextExtractor(HTMLParser):
    """Collects the visible text of a translation payload.

    The provider (MyMemory) occasionally returns XLIFF/HTML-like markup such as
    ``<g id="1">Çok Çabalamak</g>``. Instead of stripping angle-bracket
    substrings with a regular expression (which would corrupt legitimate text
    and lose inner content), this parser keeps every text run and treats tags
    only as boundaries.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._ignore_depth = 0

    def handle_starttag(self, tag, attrs):  # noqa: D401 (Qt/HTMLParser naming)
        if tag.lower() in _IGNORED_TAGS:
            self._ignore_depth += 1
        self._parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        self._parts.append(" ")

    def handle_endtag(self, tag):
        if tag.lower() in _IGNORED_TAGS and self._ignore_depth > 0:
            self._ignore_depth -= 1
        self._parts.append(" ")

    def handle_data(self, data):
        if self._ignore_depth == 0:
            self._parts.append(data)

    def text(self) -> str:
        return "".join(self._parts)


def normalize_translation_output(text: str) -> str:
    """Return the plain translated text hidden inside provider markup.

    Handles XLIFF/HTML-like tags (including nested and repeated elements),
    decodes HTML/XML entities and tolerates malformed or double-escaped
    payloads. Text without markup is returned unchanged (apart from trimming),
    so legitimate content is never altered or dropped.
    """
    if not text:
        return text
    text = text.strip()
    if not text:
        return text

    working = text
    # A fully HTML-escaped response (e.g. "&lt;g id=\"1\"&gt;…") is decoded
    # once so the tag parser can see the real structure.
    if not _TEXT_TAG_RE.search(working) and _ENTITY_RE.search(working):
        decoded = _html.unescape(working)
        if not _TEXT_TAG_RE.search(decoded):
            return decoded.strip()
        working = decoded

    if not _TEXT_TAG_RE.search(working):
        return working

    parser = _MarkupTextExtractor()
    try:
        parser.feed(working)
        parser.close()
        cleaned = parser.text()
    except Exception:
        cleaned = _TEXT_TAG_RE.sub(" ", working)

    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned:
        return cleaned

    # Nothing but markup/metadata was present; fall back to a defensive strip.
    fallback = re.sub(r"<[^>]*>", " ", working)
    fallback = _html.unescape(fallback)
    return re.sub(r"\s+", " ", fallback).strip()


class TranslationError(Exception):
    """Raised when a translation cannot be produced."""

    def __init__(self, kind: str, message: str = "") -> None:
        super().__init__(message or kind)
        self.kind = kind


@dataclass
class TranslationResult:
    source_text: str
    source_lang: str
    target_lang: str
    text: str = ""
    alternatives: list[str] = field(default_factory=list)
    provider: str = "google"
    cached: bool = False
    error: str | None = None
    fallback: bool = False

    @property
    def ok(self) -> bool:
        return bool(self.text) and self.error is None


def _capitalize(text: str) -> str:
    """Capitalise single-word results, leaving phrases untouched."""
    if not CAPITALIZE:
        return text
    text = text.strip()
    if not text:
        return text
    if " " in text or any(ch in text for ch in ".,!?;:"):
        return text
    return text[0].upper() + text[1:]


class MyMemoryTranslator:
    """Synchronous client for the MyMemory translation endpoint."""

    def __init__(self, timeout: int = 12) -> None:
        self.timeout = timeout
        self._session = requests.Session()

    def translate(self, text: str, source_code: str, target_code: str) -> tuple[str, list[str]]:
        text = text.strip()
        if not text:
            raise TranslationError("empty", "Empty query")
        if len(text) > MAX_QUERY_LENGTH:
            raise TranslationError("too_long", "Query too long")

        try:
            response = self._session.get(
                MYMEMORY_ENDPOINT,
                params={"q": text, "langpair": f"{source_code}|{target_code}"},
                timeout=self.timeout,
                headers={"User-Agent": "Wordpocket/2.0"},
            )
        except requests.exceptions.Timeout as exc:
            raise TranslationError("timeout", str(exc)) from exc
        except requests.exceptions.RequestException as exc:
            raise TranslationError("offline", str(exc)) from exc

        if response.status_code == 429:
            raise TranslationError("quota", "Rate limit reached")
        if response.status_code != 200:
            raise TranslationError("invalid", f"HTTP {response.status_code}")

        try:
            payload = response.json()
        except ValueError as exc:
            raise TranslationError("invalid", "Malformed response") from exc

        details = str(payload.get("responseDetails") or "")
        status = payload.get("responseStatus")
        if "MYMEMORY WARNING" in details.upper() or (status not in (200, "200", None)):
            raise TranslationError("quota", details or f"Status {status}")

        data = payload.get("responseData") or {}
        primary = normalize_translation_output(str(data.get("translatedText") or ""))
        if not primary or primary.upper() == text.upper():
            # Provider returned the source unchanged => no usable translation.
            if not primary:
                raise TranslationError("not_found", "No translation returned")

        alternatives = self._collect_alternatives(payload, primary)
        return _capitalize(primary), alternatives

    @staticmethod
    def _collect_alternatives(payload: dict, primary: str) -> list[str]:
        seen = {normalize(primary)}
        alternatives: list[str] = []
        for match in payload.get("matches") or []:
            candidate = normalize_translation_output(str(match.get("translation") or ""))
            if not candidate:
                continue
            key = normalize(candidate)
            if key in seen:
                continue
            seen.add(key)
            alternatives.append(candidate)
            if len(alternatives) >= 8:
                break
        return alternatives


def _check_response(response) -> None:
    if response.status_code in (401, 403):
        raise TranslationError("invalid_key")
    if response.status_code in (429, 456):
        raise TranslationError("quota")
    if response.status_code != 200:
        raise TranslationError("service")


class GoogleTranslator:
    """Google's keyless translation endpoint, as used by Lingueez."""

    def translate(self, text, source_code, target_code):
        try:
            response = requests.get(
                GOOGLE_URL, params={"client": "gtx", "sl": source_code or "auto",
                                    "tl": target_code, "dt": "t", "q": text},
                headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        except requests.Timeout as exc:
            raise TranslationError("timeout") from exc
        except requests.RequestException as exc:
            raise TranslationError("offline") from exc
        # Google does not use a DeepL API key. Its 403 response must not be
        # classified as an invalid key, and 429 may be a network restriction.
        if response.status_code == 429:
            raise TranslationError("google_limited")
        if response.status_code != 200:
            raise TranslationError("service")
        try:
            payload = response.json()
            translated = "".join(segment[0] for segment in payload[0]
                                 if segment and isinstance(segment[0], str))
        except (ValueError, TypeError, IndexError, KeyError) as exc:
            raise TranslationError("invalid") from exc
        if not translated.strip():
            raise TranslationError("not_found")
        return _capitalize(normalize_translation_output(translated)), []


class DeepLTranslator:
    def __init__(self, api_key, api_type="free"):
        self.api_key = api_key
        self.url = DEEPL_URLS[0 if api_type == "free" else 1]

    def translate(self, text, source_code, target_code):
        if not self.api_key:
            raise TranslationError("missing_key")
        data = {"text": text, "target_lang": target_code}
        if source_code:
            data["source_lang"] = source_code.split("-")[0]
        try:
            response = requests.post(self.url, data=data,
                                     headers={"Authorization": f"DeepL-Auth-Key {self.api_key}"},
                                     timeout=30)
        except requests.Timeout as exc:
            raise TranslationError("timeout") from exc
        except requests.RequestException as exc:
            raise TranslationError("offline") from exc
        _check_response(response)
        try:
            translated = response.json()["translations"][0]["text"]
            if not isinstance(translated, str) or not translated.strip():
                raise ValueError
        except (ValueError, TypeError, IndexError, KeyError) as exc:
            raise TranslationError("invalid") from exc
        return _capitalize(normalize_translation_output(translated)), []


def _cache_key(provider, text):
    # Existing unprefixed entries belong to the original MyMemory provider.
    return normalize(text) if provider == "mymemory" else f"{provider}:{normalize(text)}"


class _WorkerSignals(QObject):
    finished = Signal(object)


class _TranslateTask(QRunnable):
    def __init__(self, translator: MyMemoryTranslator, database, result: TranslationResult,
                 source_code: str, target_code: str, fallback_translator=None) -> None:
        super().__init__()
        self.translator = translator
        self.database = database
        self.result = result
        self.source_code = source_code
        self.target_code = target_code
        self.fallback_translator = fallback_translator
        self.signals = _WorkerSignals()

    def run(self) -> None:  # executes on a thread-pool thread
        try:
            cache_provider = self.result.provider
            try:
                primary, alternatives = self.translator.translate(
                    self.result.source_text, self.source_code, self.target_code
                )
            except TranslationError:
                if self.result.provider != "google" or self.fallback_translator is None:
                    raise
                self.result.fallback = True
                cache_provider = "mymemory"
                source = MYMEMORY_CODES.get(self.result.source_lang)
                target = MYMEMORY_CODES.get(self.result.target_lang)
                if not source or not target:
                    raise TranslationError("unsupported")
                cached = self.database.get_cached(self.result.source_lang, self.result.target_lang,
                                                  _cache_key(cache_provider, self.result.source_text))
                if cached and cached.get("translation"):
                    primary, alternatives = cached["translation"], cached["alternatives"]
                else:
                    primary, alternatives = self.fallback_translator.translate(
                        self.result.source_text, source, target)
            self.result.text = primary
            self.result.alternatives = alternatives
            self.database.set_cached(
                self.result.source_lang, self.result.target_lang,
                _cache_key(cache_provider, self.result.source_text), self.result.source_text,
                primary, alternatives, cache_provider,
            )
        except TranslationError as exc:
            self.result.error = exc.kind
        except Exception as exc:  # pragma: no cover - defensive
            self.result.error = "unknown"
            print(f"[TRANSLATOR] Unexpected error: {exc}")
        finally:
            self.signals.finished.emit(self.result)


class TranslationService(QObject):
    """Signal-based translation facade used by the UI."""

    finished = Signal(object)  # TranslationResult

    def __init__(self, database, language_manager, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.database = database
        self.language_manager = language_manager
        self.translator = MyMemoryTranslator()
        self.deepl_key = ""
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(4)

    def shutdown(self) -> None:
        self._pool.clear()
        self._pool.waitForDone(2000)

    def translate_async(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        """Start a translation. Emits :attr:`finished` with a result object."""
        result = TranslationResult(
            source_text=text, source_lang=source_lang, target_lang=target_lang
        )
        text = text.strip()
        if not text:
            result.error = "empty"
            self.finished.emit(result)
            return result

        provider = self.database.get_setting("translation_provider", "google")
        if provider not in PROVIDERS:
            provider = "google"
        result.provider = provider
        codes = PROVIDER_CODES[provider]
        source_code = codes.get(source_lang)
        target_code = codes.get(target_lang)
        if not source_code or not target_code:
            result.error = "unsupported"
            self.finished.emit(result)
            return result

        if provider == "deepl" and not self.deepl_key:
            result.error = "missing_key"
            self.finished.emit(result)
            return result

        cached = self.database.get_cached(source_lang, target_lang, _cache_key(provider, text))
        if cached and cached.get("translation"):
            result.text = _capitalize(normalize_translation_output(cached["translation"]))
            result.alternatives = [
                normalize_translation_output(a) for a in (cached.get("alternatives") or [])
            ]
            result.cached = True
            self.finished.emit(result)
            return result

        translator = self.translator
        if provider == "google":
            translator = GoogleTranslator()
        elif provider == "deepl":
            translator = DeepLTranslator(self.deepl_key, self.database.get_setting("deepl_api_type", "free"))
        task = _TranslateTask(translator, self.database, result, source_code, target_code,
                              self.translator if provider == "google" else None)
        task.signals.finished.connect(self.finished)
        self._pool.start(task)
        return result
