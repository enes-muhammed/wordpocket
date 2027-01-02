"""CSV vocabulary interchange. Review metadata is exported for reference only."""
import csv
import io
import json
from pathlib import Path

from core import LANGUAGES
from database import ALL_STATUSES, ORIGIN_USER, normalize


FIELDS = ("word", "meaning", "additional_meanings", "source", "target", "status",
          "created_at", "next_review", "interval_days", "ease_factor",
          "review_count", "correct_count", "last_reviewed")
MAPPABLE = ("word", "meaning", "additional_meanings", "source", "target", "status")
_STATUS_BY_LOWER = {name.lower(): name for name in ALL_STATUSES}
ALIASES = {
    "word": ("word", "source_word", "text", "kelime"),
    "meaning": ("meaning", "translation", "primary_translation", "anlam", "çeviri"),
    "additional_meanings": ("additional_meanings", "meanings", "ek_anlamlar"),
    "source": ("source", "source_lang", "source_language", "kaynak_dil"),
    "target": ("target", "target_lang", "target_language", "hedef_dil"),
    "status": ("status", "learning_status", "durum"),
}
def read_table(path, encoding="auto", delimiter="auto"):
    raw = Path(path).read_bytes()
    if encoding == "auto":
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                content = raw.decode("cp1254")
            except UnicodeDecodeError:
                content = raw.decode("cp1252")
    else:
        content = raw.decode(encoding)
    if delimiter == "auto":
        try:
            delimiter = csv.Sniffer().sniff(content[:16384], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    reader = csv.reader(io.StringIO(content, newline=""), delimiter=delimiter, strict=True)
    headers = next(reader, None)
    if not headers or not any(h.strip() for h in headers):
        raise ValueError("CSV sütun başlıkları bulunamadı.")
    return [h.strip() for h in headers], list(reader)


def suggested_mapping(headers):
    lowered = [h.strip().casefold().replace(" ", "_") for h in headers]
    return {field: next((i for i, h in enumerate(lowered) if h in ALIASES[field]), None)
            for field in MAPPABLE}


def canonical_status(value):
    """Map a CSV status cell to its canonical form.

    Returns ``""`` for an empty cell (the app default applies), the canonical
    Title-case status when recognised case-insensitively, or ``None`` when the
    value is not a known status.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    return _STATUS_BY_LOWER.get(text.lower())


def language_key(value):
    value = str(value or "").strip().casefold()
    return next((key for key, lang in LANGUAGES.items()
                 if value in (key.casefold(), lang.code.casefold(), lang.name.casefold())), None)


def preview_rows(rows, mapping, default_source, default_target, database, column_count=None,
                 allow_empty_meaning=False):
    if mapping.get("word") is None or mapping.get("meaning") is None:
        raise ValueError("Kelime ve çeviri sütunlarını eşleyin.")
    mapped = [index for index in mapping.values() if index is not None]
    if len(mapped) != len(set(mapped)):
        raise ValueError("Her CSV sütununu yalnızca bir alana eşleyin.")
    seen = set()
    result = []
    for number, cells in enumerate(rows, 2):
        def cell(field):
            index = mapping.get(field)
            return cells[index].strip() if index is not None and index < len(cells) else ""

        word, meaning = cell("word"), cell("meaning")
        source = language_key(cell("source")) if mapping.get("source") is not None else default_source
        target = language_key(cell("target")) if mapping.get("target") is not None else default_target
        status = canonical_status(cell("status"))
        item = dict(row=number, word=word, meanings=[meaning] if meaning else [],
                    source=source, target=target, status=status or "", kind="invalid",
                    action="skip", reason="", existing_id=None)
        result.append(item)
        if column_count is not None and len(cells) != column_count:
            item["reason"] = "Sütun sayısı başlıkla uyuşmuyor"
            continue
        if not word or (not meaning and not allow_empty_meaning):
            item["reason"] = "Kelime veya çeviri eksik"
            continue
        if source not in LANGUAGES or target not in LANGUAGES:
            item["reason"] = "Dil eksik veya tanınmıyor"
            continue
        if status is None:
            item["reason"] = "Öğrenme durumu tanınmıyor"
            continue
        extra = cell("additional_meanings")
        if extra:
            try:
                values = json.loads(extra)
                if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                    raise ValueError
            except (ValueError, TypeError):
                item["reason"] = "Ek anlamlar geçerli bir JSON metin listesi olmalı"
                continue
            item["meanings"].extend(v.strip() for v in values if v.strip())
        identity = (normalize(word), source, target)
        if identity in seen:
            item.update(kind="duplicate", reason="Dosya içinde yinelenen kayıt")
            continue
        seen.add(identity)
        existing = database.get_word_by_text(word, source, target)
        if existing:
            item.update(kind="existing", reason="Veritabanında mevcut", existing_id=existing["id"])
        else:
            item.update(kind="new", action="add", reason="Yeni kelime")
    return result


def apply_import(database, items):
    """Apply the reviewed snapshot atomically, rechecking identity under the write lock."""
    summary = dict(added=0, updated=0, skipped=0, invalid=0, failed=0)
    eligible = sum(i["action"] != "skip" and i["kind"] in ("new", "existing") for i in items)
    try:
        with database.transaction():
            for item in items:
                if item["kind"] == "invalid":
                    summary["invalid"] += 1
                    continue
                action = item["action"]
                if action == "skip" or item["kind"] == "duplicate":
                    summary["skipped"] += 1
                    continue
                current = database.get_word_by_text(item["word"], item["source"], item["target"])
                if item["kind"] == "new":
                    # A newly appeared duplicate needs another user decision.
                    if current:
                        summary["skipped"] += 1
                        continue
                    database.save_word(item["word"], item["source"], item["target"],
                                       item["meanings"], origin=ORIGIN_USER,
                                       status=item["status"] or None)
                    summary["added"] += 1
                elif not current or current["id"] != item["existing_id"]:
                    summary["skipped"] += 1
                elif action in ("merge", "update"):
                    database._merge_meanings(current["id"], item["meanings"], ORIGIN_USER)
                    # Explicit update changes status only. Scheduling and history stay intact.
                    if action == "update" and item["status"]:
                        database.update_word(current["id"], status=item["status"])
                    summary["updated"] += 1
                else:
                    summary["skipped"] += 1
    except Exception as exc:
        return dict(added=0, updated=0,
                    skipped=sum(i["kind"] != "invalid" and
                                (i["action"] == "skip" or i["kind"] == "duplicate") for i in items),
                    invalid=sum(i["kind"] == "invalid" for i in items),
                    failed=eligible, error=str(exc))
    return summary


def write_export(path, words, delimiter=","):
    """Spreadsheet-friendly UTF-8 BOM CSV with lossless additional-meaning lists."""
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, delimiter=delimiter)
        writer.writeheader()
        for word in words:
            meanings = [m["text"] for m in word.get("meanings", [])]
            writer.writerow(dict(word=word["text"], meaning=meanings[0] if meanings else "",
                additional_meanings=json.dumps(meanings[1:], ensure_ascii=False),
                source=word["source_lang"], target=word["target_lang"],
                **{key: word.get(key, "") for key in FIELDS[5:]}))
