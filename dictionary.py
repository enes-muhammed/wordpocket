"""Personal dictionary window.

Supports adding, editing and deleting words, multiple meanings per word,
searching, filtering by learning status, sorting, language-pair separation and
optional PDF export.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QGridLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database import (
    ORIGIN_USER,
    STATUS_LEARNING,
    STATUS_MASTERED,
    STATUS_NEW,
    STATUS_REVIEW,
)
from learning import format_due
from ui_components import (
    EmptyState,
    configure_table,
    confirm,
    error,
    info,
    make_button,
    window_qss,
)

STATUS_KEYS = {
    STATUS_NEW: "STATUS_NEW",
    STATUS_LEARNING: "STATUS_LEARNING",
    STATUS_REVIEW: "STATUS_REVIEW",
    STATUS_MASTERED: "STATUS_MASTERED",
}

# Reuse the reportlab-based exporter from the original application when the
# optional dependency is installed.
try:  # pragma: no cover - optional dependency
    from reportlab.lib import colors as _rl_colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

    REPORTLAB_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency
    REPORTLAB_AVAILABLE = False

try:  # pragma: no cover - optional dependency
    from arabic_reshaper import ArabicReshaper
    from bidi.algorithm import get_display

    ARABIC_SHAPING_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency
    ARABIC_SHAPING_AVAILABLE = False


class WordEditDialog(QDialog):
    """Add or edit a word together with its meanings."""

    def __init__(self, parent, localization, colors: dict, source_lang: str,
                 target_lang: str, word: dict | None = None, ai_service=None,
                 language_manager=None) -> None:
        super().__init__(parent)
        self.loc = localization
        self.colors = colors
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.word = word
        self.ai_service = ai_service
        self.language_manager = language_manager

        self.setWindowTitle(self.loc.get("EDIT_WORD") if word else self.loc.get("ADD_WORD"))
        self.setMinimumWidth(440)
        self.setStyleSheet(window_qss(colors))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        layout.addWidget(QLabel(self.loc.get("WORD_LABEL")))
        self.word_edit = QLineEdit(word["text"] if word else "")
        layout.addWidget(self.word_edit)

        layout.addWidget(QLabel(self.loc.get("MEANINGS_LABEL")))
        self.meanings_list = QListWidget()
        self.meanings_list.setEditTriggers(QListWidget.DoubleClicked | QListWidget.EditKeyPressed)
        self.meanings_list.setMinimumHeight(160)
        layout.addWidget(self.meanings_list)

        if word:
            for meaning in word.get("meanings", []):
                self._add_item(meaning["text"])

        layout.addWidget(QLabel(self.loc.get("DEFINITION_LABEL")))
        self.definition_edit = QLineEdit((word or {}).get("definition", ""))
        layout.addWidget(self.definition_edit)
        layout.addWidget(QLabel(self.loc.get("EXAMPLES_LABEL")))
        examples = (word or {}).get("examples", [])
        self.example_edits = []
        for index in range(2):
            edit = QLineEdit(examples[index] if index < len(examples) else "")
            layout.addWidget(edit)
            self.example_edits.append(edit)

        if ai_service:
            self.ai_checks = {}
            for key, label, missing in (
                ("meanings", "MEANINGS_LABEL", self.meanings_list.count() < 2),
                ("definition", "DEFINITION_LABEL", not self.definition_edit.text()),
                ("examples", "EXAMPLES_LABEL", not all(e.text() for e in self.example_edits)),
            ):
                check = QCheckBox(self.loc.get(label))
                check.setChecked(missing)
                self.ai_checks[key] = check
            choices = QHBoxLayout()
            for check in self.ai_checks.values():
                choices.addWidget(check)
            layout.addLayout(choices)
            self.ai_button = QPushButton(self.loc.get("AI_GENERATE"))
            self.ai_button.clicked.connect(self._generate_ai)
            layout.addWidget(self.ai_button)
            self.ai_status = QLabel("")
            self.ai_status.setWordWrap(True)
            layout.addWidget(self.ai_status)

        button_row = QHBoxLayout()
        add_button = make_button(self.loc.get("MEANING_ADD"), colors, "ghost")
        remove_button = make_button(self.loc.get("MEANING_REMOVE"), colors, "ghost")
        add_button.clicked.connect(lambda: self._add_item(""))
        remove_button.clicked.connect(self._remove_selected)
        button_row.addWidget(add_button)
        button_row.addWidget(remove_button)
        button_row.addStretch()
        layout.addLayout(button_row)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons = buttons
        buttons.button(QDialogButtonBox.Ok).setText(self.loc.get("SAVE"))
        buttons.button(QDialogButtonBox.Cancel).setText(self.loc.get("CANCEL"))
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_item(self, text: str) -> None:
        item = QListWidgetItem(text)
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        self.meanings_list.addItem(item)
        if not text:
            self.meanings_list.setCurrentItem(item)
            self.meanings_list.editItem(item)

    def _remove_selected(self) -> None:
        for item in self.meanings_list.selectedItems():
            self.meanings_list.takeItem(self.meanings_list.row(item))

    def _on_accept(self) -> None:
        if not self.word_edit.text().strip():
            error(self, self.loc.get("ERROR"), self.loc.get("WORD_REQUIRED"))
            return
        if not self.meaning_texts():
            error(self, self.loc.get("ERROR"), self.loc.get("MEANING_REQUIRED"))
            return
        super().accept()

    def word_text(self) -> str:
        return self.word_edit.text().strip()

    def meaning_texts(self) -> list[str]:
        result = []
        for index in range(self.meanings_list.count()):
            text = self.meanings_list.item(index).text().strip()
            if text:
                result.append(text)
        return result

    def details(self):
        return self.definition_edit.text().strip(), [
            edit.text().strip() for edit in self.example_edits if edit.text().strip()
        ]

    def _generate_ai(self):
        if not self.ai_service or not self.ai_service.is_configured():
            return
        fields = [key for key, check in self.ai_checks.items() if check.isChecked()]
        word = self.word_text()
        if not word or not fields:
            self.ai_status.setText(self.loc.get("AI_SELECT_FIELDS"))
            return
        definition, examples = self.details()
        self._ai_original_examples = examples
        self.ai_button.setEnabled(False)
        self.word_edit.setEnabled(False)
        self.meanings_list.setEnabled(False)
        self.definition_edit.setEnabled(False)
        for edit in self.example_edits:
            edit.setEnabled(False)
        for check in self.ai_checks.values():
            check.setEnabled(False)
        self.buttons.setEnabled(False)
        self.ai_status.setText(self.loc.get("AI_WORKING"))
        self._ai_fields = fields
        try:
            self.ai_service.generate(
                word, self.language_manager.name(self.source_lang),
                self.language_manager.name(self.target_lang), self.meaning_texts(),
                definition, examples, fields, self._ai_finished)
        except Exception as exc:
            from ai import AIError
            self._ai_finished(None, str(exc) if isinstance(exc, AIError) else self.loc.get("AI_FAILED"))

    def _ai_finished(self, result, error):
        self.ai_button.setEnabled(True)
        self.word_edit.setEnabled(True)
        self.meanings_list.setEnabled(True)
        self.definition_edit.setEnabled(True)
        for edit in self.example_edits:
            edit.setEnabled(True)
        for check in self.ai_checks.values():
            check.setEnabled(True)
        self.buttons.setEnabled(True)
        if error:
            self.ai_status.setText(error)
            return
        if "meanings" in self._ai_fields and "meanings" in result:
            from database import normalize
            seen = {normalize(m) for m in self.meaning_texts()}
            for meaning in result["meanings"]:
                if normalize(meaning) not in seen:
                    self._add_item(meaning)
                    seen.add(normalize(meaning))
        if "definition" in self._ai_fields and "definition" in result:
            self.definition_edit.setText(result["definition"])
        if "examples" in self._ai_fields and "examples" in result:
            examples = result["examples"]
            if len(self._ai_original_examples) < 2:
                examples = list(dict.fromkeys(self._ai_original_examples + examples))[:2]
            for index, edit in enumerate(self.example_edits):
                edit.setText(examples[index] if index < len(examples) else "")
        self.ai_status.setText(self.loc.get("AI_REVIEW"))


class DictionaryWindow(QWidget):
    """Personal dictionary.

    Shown as a standalone window by default, or embedded as a Dashboard page
    (``embedded=True``) where the parent supplies the page header and the
    window chrome is skipped.
    """

    def __init__(self, app, embedded: bool = False) -> None:
        super().__init__()
        self.app = app
        self.embedded = embedded
        self.database = app.database
        self.language_manager = app.language_manager
        self.loc = app.localization_manager
        self.colors = app.theme_manager.colors

        if not embedded:
            self.setWindowTitle(self.loc.get("DICTIONARY_TITLE"))
            self.setWindowIcon(app.windowIcon())
            self.resize(880, 600)
            self.setStyleSheet(window_qss(self.colors))

        self._build_ui()
        self.reload()

    # -- construction ---------------------------------------------------- #

    def _build_ui(self) -> None:
        margin = 0 if self.embedded else 18
        layout = QVBoxLayout(self)
        layout.setContentsMargins(margin, margin, margin, margin)
        layout.setSpacing(14)

        if not self.embedded:
            title = QLabel(self.loc.get("DICTIONARY_TITLE"))
            font = title.font()
            font.setPointSize(font.pointSize() + 5)
            font.setBold(True)
            title.setFont(font)
            layout.addWidget(title)

        filters = QGridLayout()
        filters.setSpacing(8)

        self.source_combo = QComboBox()
        self.target_combo = QComboBox()
        self._populate_language_combos()

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(self.loc.get("SEARCH_PLACEHOLDER"))
        self.search_edit.textChanged.connect(self.reload)

        self.status_combo = QComboBox()
        self.status_combo.addItem(self.loc.get("FILTER_ALL"), "")
        for status, key in STATUS_KEYS.items():
            self.status_combo.addItem(self.loc.get(key), status)
        self.status_combo.currentIndexChanged.connect(self.reload)

        self.sort_combo = QComboBox()
        for key, value in (("SORT_ADDED_NEW", "added_desc"),
                           ("SORT_ADDED_OLD", "added_asc"),
                           ("SORT_ALPHA_AZ", "alpha_asc"),
                           ("SORT_ALPHA_ZA", "alpha_desc")):
            self.sort_combo.addItem(self.loc.get(key), value)
        self.sort_combo.currentIndexChanged.connect(self.reload)

        filters.addWidget(QLabel(self.loc.get("LANGUAGE_PAIR")), 0, 0)
        filters.addWidget(self.source_combo, 0, 1)
        filters.addWidget(self.target_combo, 0, 2)
        filters.addWidget(self.search_edit, 0, 3, 1, 3)
        filters.addWidget(QLabel(self.loc.get("FILTER_STATUS")), 1, 0)
        filters.addWidget(self.status_combo, 1, 1, 1, 2)
        filters.addWidget(QLabel(self.loc.get("SORT_BY")), 1, 3)
        filters.addWidget(self.sort_combo, 1, 4, 1, 2)
        filters.setColumnStretch(5, 1)
        layout.addLayout(filters)

        self.stack = QStackedWidget()
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([
            self.loc.get("COL_WORD"), self.loc.get("COL_MEANING"),
            self.loc.get("COL_STATUS"), self.loc.get("COL_DUE"), self.loc.get("COL_ADDED"),
        ])
        configure_table(self.table)
        self.table.doubleClicked.connect(lambda _: self.edit_word())
        self.table.horizontalHeader().setStretchLastSection(False)
        header = self.table.horizontalHeader()
        for column in range(4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)

        self.empty_state = EmptyState(self.colors, self.loc.get("EMPTY_DICTIONARY_TITLE"),
                                      self.loc.get("EMPTY_DICTIONARY_TEXT"))
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty_state)
        layout.addWidget(self.stack, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        add_button = make_button(self.loc.get("ADD_WORD"), self.colors)
        edit_button = make_button(self.loc.get("EDIT"), self.colors, "ghost")
        delete_button = make_button(self.loc.get("DELETE"), self.colors, "danger")
        export_button = make_button(self.loc.get("EXPORT_PDF"), self.colors, "ghost")
        refresh_button = make_button(self.loc.get("REFRESH"), self.colors, "ghost")

        add_button.clicked.connect(self.add_word)
        edit_button.clicked.connect(self.edit_word)
        delete_button.clicked.connect(self.delete_word)
        export_button.clicked.connect(self.export_pdf)
        refresh_button.clicked.connect(self.reload)
        if not REPORTLAB_AVAILABLE:
            export_button.setEnabled(False)
            export_button.setToolTip(self.loc.get("PDF_EXPORT_REQUIRES_LIBS"))

        actions.addWidget(add_button)
        actions.addWidget(edit_button)
        actions.addWidget(delete_button)
        actions.addStretch()
        actions.addWidget(refresh_button)
        actions.addWidget(export_button)
        layout.addLayout(actions)

    def _populate_language_combos(self) -> None:
        for combo, setting_key, current_key in (
            (self.source_combo, "source_favorite_languages", "current_source_lang"),
            (self.target_combo, "target_favorite_languages", "current_target_lang"),
        ):
            combo.clear()
            favorites = self.app.settings_manager.get(setting_key, [])
            for lang_key in favorites:
                if self.language_manager.exists(lang_key):
                    combo.addItem(self.language_manager.name(lang_key), lang_key)
            current = self.app.settings_manager.get(current_key)
            index = combo.findData(current)
            if index >= 0:
                combo.setCurrentIndex(index)
            combo.currentIndexChanged.connect(self.reload)

    # -- data ------------------------------------------------------------ #

    def _current_pair(self) -> tuple[str, str]:
        source = self.source_combo.currentData()
        target = self.target_combo.currentData()
        return source or "ENG", target or "TUR"

    def reload(self) -> None:
        source, target = self._current_pair()
        search = self.search_edit.text().strip() or None
        status = self.status_combo.currentData() or None
        sort = self.sort_combo.currentData() or "added_desc"

        words = self.database.list_words(source, target, search=search,
                                         status=status, sort=sort)
        self._populate_table(words)

    def _populate_table(self, words: list[dict]) -> None:
        self.table.setRowCount(0)
        if not words:
            self.stack.setCurrentWidget(self.empty_state)
            return
        self.stack.setCurrentWidget(self.table)

        self.table.setRowCount(len(words))
        for row, word in enumerate(words):
            meanings = ", ".join(m["text"] for m in word.get("meanings", []))
            status_key = STATUS_KEYS.get(word.get("status", STATUS_NEW), "STATUS_NEW")
            due_text = format_due(word.get("due_at"), self.loc)

            cells = [word["text"], meanings, self.loc.get(status_key), due_text,
                     self._format_date(word.get("created_at"))]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, word["id"])
                self.table.setItem(row, column, item)

    @staticmethod
    def _format_date(value: str | None) -> str:
        if not value:
            return "—"
        try:
            return datetime.fromisoformat(value).strftime("%d.%m.%Y")
        except Exception:
            return "—"

    def _selected_word_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    # -- actions --------------------------------------------------------- #

    def add_word(self) -> None:
        source, target = self._current_pair()
        dialog = WordEditDialog(self, self.loc, self.colors, source, target)
        if dialog.exec() != QDialog.Accepted:
            return
        word_id, created = self.database.save_word(
            dialog.word_text(), source, target, dialog.meaning_texts(), origin=ORIGIN_USER
        )
        if created:
            self.database.save_details(word_id, *dialog.details())
        if not created:
            info(self, self.loc.get("INFO"), self.loc.get("WORD_ALREADY_EXISTS"))
        self.reload()

    def edit_word(self) -> None:
        word_id = self._selected_word_id()
        if word_id is None:
            return
        word = self.database.get_word(word_id)
        if not word:
            return
        dialog = WordEditDialog(self, self.loc, self.colors,
                                word["source_lang"], word["target_lang"], word=word,
                                ai_service=self.app.ai_service, language_manager=self.language_manager)
        if dialog.exec() != QDialog.Accepted:
            return

        self.database.update_word(word_id, text=dialog.word_text())
        # Rebuild meanings from the editor (explicit user edit).
        for meaning in self.database.get_meanings(word_id):
            self.database.delete_meaning(meaning["id"])
        for index, text in enumerate(dialog.meaning_texts()):
            self.database.add_meaning(word_id, text, origin=ORIGIN_USER)
        self.database.save_details(word_id, *dialog.details())
        info(self, self.loc.get("SUCCESS"), self.loc.get("WORD_SAVED"))
        self.reload()

    def delete_word(self) -> None:
        word_id = self._selected_word_id()
        if word_id is None:
            return
        word = self.database.get_word(word_id)
        if not word:
            return
        if not confirm(self, self.loc.get("DELETE_WORD"),
                       self.loc.get("DELETE_WORD_CONFIRM", word=word["text"])):
            return
        self.database.delete_word(word_id)
        self.reload()

    def export_pdf(self) -> None:
        source, target = self._current_pair()
        words = self.database.list_words(source, target)
        if not words:
            info(self, self.loc.get("INFO"), self.loc.get("PDF_EXPORT_EMPTY"))
            return

        default_name = f"Wordpocket {source} - {target}.pdf"
        path, _ = QFileDialog.getSaveFileName(
            self, self.loc.get("PDF_DIALOG_TITLE"),
            os.path.join(os.path.expanduser("~"), "Documents", default_name),
            "PDF (*.pdf)",
        )
        if not path:
            return

        success, message = PDFExporter(self.app).export(words, source, target, path)
        if success:
            info(self, self.loc.get("SUCCESS"), self.loc.get("PDF_EXPORT_SUCCESS"))
        else:
            error(self, self.loc.get("PDF_EXPORT_ERROR"), message)


class PDFExporter:
    """Exports the dictionary to PDF (optional dependency)."""

    def __init__(self, app) -> None:
        self.app = app
        self.path_manager = app.path_manager
        self.language_manager = app.language_manager
        self.available = REPORTLAB_AVAILABLE

    def export(self, words: list[dict], source_lang: str, target_lang: str,
               file_path: str) -> tuple[bool, str]:
        if not self.available:
            return False, "reportlab bulunamadı"

        try:
            source_info = self.language_manager.get(source_lang)
            target_info = self.language_manager.get(target_lang)
            source_font = self._register_font(source_info, source_lang)
            target_font = self._register_font(target_info, target_lang)

            styles = getSampleStyleSheet()
            source_style = styles["Normal"].clone("SourceStyle")
            source_style.fontName = source_font
            source_style.alignment = TA_CENTER
            source_style.fontSize = 12
            target_style = styles["Normal"].clone("TargetStyle")
            target_style.fontName = target_font
            target_style.alignment = TA_CENTER
            target_style.fontSize = 12

            header_style = styles["Heading2"].clone("HeaderStyle")
            header_style.alignment = TA_CENTER

            data = [[
                Paragraph(self._process(source_info.name, source_lang), header_style),
                Paragraph(self._process(target_info.name, target_lang), header_style),
            ]]
            for word in words:
                meanings = ", ".join(m["text"] for m in word.get("meanings", []))
                data.append([
                    Paragraph(self._process(word["text"], source_lang),
                              self._style_for(source_style, source_lang)),
                    Paragraph(self._process(meanings, target_lang),
                              self._style_for(target_style, target_lang)),
                ])

            table = Table(data, colWidths=[3 * inch, 3 * inch])
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), _rl_colors.grey),
                ("TEXTCOLOR", (0, 0), (-1, 0), _rl_colors.whitesmoke),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 1, _rl_colors.black),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            SimpleDocTemplate(file_path, pagesize=A4).build([table])
            return True, "ok"
        except Exception as exc:  # pragma: no cover - defensive
            return False, str(exc)

    def _register_font(self, language, lang_key: str) -> str:
        if not language:
            return "Helvetica"
        font_name = f"Font-{lang_key}"
        if font_name in pdfmetrics.getRegisteredFontNames():
            return font_name
        path = self.path_manager.font_path(language.font)
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont(font_name, path))
                return font_name
            except Exception:
                return "Helvetica"
        return "Helvetica"

    @staticmethod
    def _style_for(base_style, lang_key: str):
        # Font already applied; kept for clarity / future per-language tweaks.
        return base_style

    def _process(self, text: str, lang_key: str) -> str:
        if not text:
            return ""
        if not ARABIC_SHAPING_AVAILABLE:
            return text
        if lang_key in ("ARA", "FAS", "URD") or self._looks_arabic(text):
            reshaper = ArabicReshaper(configuration={"support_ligatures": True})
            return get_display(reshaper.reshape(text))
        return text

    @staticmethod
    def _looks_arabic(text: str) -> bool:
        return any("\u0600" <= ch <= "\u06FF" for ch in text)
