"""Regression tests for scheduling, persistence and Qt pages.

Run with python -m unittest test_wordpocket.
"""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import srs
from database import Database, _SCHEMA, local_day_bounds, today_cutoff, utcnow


class SchedulerTests(unittest.TestCase):
    def test_grades_and_growth(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        card = {"review_count": 4, "ease_factor": 2.5, "interval_days": 10,
                "correct_count": 4, "last_reviewed": None, "next_review": None}
        results = {grade: srs.apply_grade(card, grade, now) for grade in srs.GRADES}
        # Easy multiplies by ease x 1.5, Good by ease alone, Hard by ease x 0.5,
        # and Again (could not recall) snaps the interval back to a single day.
        self.assertEqual(results["easy"]["interval_days"], int(10 * 2.5 * 1.5))
        self.assertEqual(results["good"]["interval_days"], int(10 * 2.5))
        self.assertEqual(results["hard"]["interval_days"], int(10 * 2.5 * 0.5))
        self.assertEqual(results["again"]["interval_days"], 1)
        self.assertLess(results["again"]["interval_days"], results["hard"]["interval_days"])
        self.assertLess(results["hard"]["interval_days"], results["good"]["interval_days"])
        self.assertLess(results["good"]["interval_days"], results["easy"]["interval_days"])
        self.assertGreater(results["easy"]["ease_factor"], results["again"]["ease_factor"])

        growth = {}
        for grade in ("hard", "easy"):
            state = None
            for _ in range(8):
                state = srs.apply_grade(state, grade, now)
            growth[grade] = state
        self.assertEqual(growth["hard"]["interval_days"], 1)
        self.assertGreater(growth["easy"]["interval_days"], growth["hard"]["interval_days"] * 5)
        self.assertGreaterEqual(growth["hard"]["ease_factor"], srs.MIN_EASE)
        self.assertLessEqual(growth["easy"]["ease_factor"], srs.MAX_EASE)

        with self.assertRaises(ValueError):
            srs.apply_grade(card, "invalid", now)

    def test_same_day_regrade_leaves_schedule(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        card = {"review_count": 3, "ease_factor": 2.2, "interval_days": 12,
                "correct_count": 2}
        good = srs.regrade(card, "good", now)
        self.assertEqual(good["interval_days"], 12)
        self.assertEqual(good["ease_factor"], 2.2)
        self.assertEqual(good["review_count"], 3)
        self.assertEqual(srs.regrade(card, "again", now)["interval_days"], 1)
        self.assertEqual(srs.regrade(card, "hard", now)["interval_days"], 12)
        self.assertEqual(srs.regrade(card, "easy", now)["interval_days"], 12)

    def test_status_promotion_never_demotes(self):
        self.assertEqual(srs.status_from_progress(0, 0), srs.STATUS_NEW)
        self.assertEqual(srs.status_from_progress(3, 1), srs.STATUS_REVIEWING)
        self.assertEqual(srs.status_from_progress(3, srs.LEARNING_INTERVAL_DAYS),
                         srs.STATUS_LEARNING)
        self.assertEqual(srs.status_from_progress(3, srs.MASTERED_INTERVAL_DAYS),
                         srs.STATUS_MASTERED)
        self.assertIsNone(srs.promotion_target(srs.STATUS_MASTERED, srs.STATUS_LEARNING))
        self.assertEqual(srs.promotion_target(srs.STATUS_NEW, srs.STATUS_LEARNING),
                         srs.STATUS_LEARNING)
        self.assertTrue(srs.lapses_on_grade(srs.STATUS_MASTERED, "again"))
        self.assertFalse(srs.lapses_on_grade(srs.STATUS_REVIEWING, "again"))
        self.assertFalse(srs.lapses_on_grade(srs.STATUS_MASTERED, "hard"))


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp.name, "test.db")
        self.db = Database(self.path)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def stats(self):
        start, end = local_day_bounds()
        return self.db.dashboard_stats(start, end, start, end, utcnow())

    def test_review_persistence_and_daily_counts(self):
        first, _ = self.db.save_word("apple", "ENG", "TUR", ["elma"])
        second, _ = self.db.save_word("pear", "ENG", "TUR", ["armut"])
        self.assertEqual(self.stats()["due"], 2)
        now = datetime.now(timezone.utc)
        state = srs.apply_grade(None, "easy", now)
        self.db.record_grade(first, state, srs.STATUS_REVIEWING,
                             now.isoformat(timespec="seconds"), grade="easy")
        self.assertEqual(self.stats()["done"], 1)
        self.assertEqual(self.stats()["due"], 1)
        state = srs.apply_grade(None, "easy", now)
        self.db.record_grade(second, state, srs.STATUS_REVIEWING,
                             now.isoformat(timespec="seconds"), grade="easy")
        self.assertEqual(self.stats()["due"], 0)
        self.assertEqual(self.stats()["streak"], 1)
        self.db.close()
        self.db = Database(self.path)
        self.assertEqual(self.db.get_progress(first)["review_count"], 1)
        self.assertEqual(len(self.db.list_reviews(first)), 1)
        self.db.delete_word(first)
        self.db.delete_word(second)
        self.assertEqual(self.stats()["streak"], 1)

    def test_legacy_migration_preserves_data(self):
        self.db.close()
        os.remove(self.path)
        conn = sqlite3.connect(self.path)
        conn.executescript(_SCHEMA)
        conn.execute("INSERT INTO words(id,text,normalized,source_lang,target_lang,status,created_at,updated_at) "
                     "VALUES(1,'old','old','ENG','TUR','mastered',?,?)",
                     (utcnow(), utcnow()))
        conn.execute("INSERT INTO meanings VALUES(1,1,'eski','user',0,?)", (utcnow(),))
        conn.execute("INSERT INTO progress VALUES(1,?,30,2.5,5,1,?)",
                     ((datetime.now(timezone.utc) + timedelta(days=30)).isoformat(), utcnow()))
        conn.commit()
        conn.close()
        self.db = Database(self.path)
        self.assertEqual(self.db.get_word(1)["meanings"][0]["text"], "eski")
        self.assertEqual(self.db.get_word(1)["status"], "Mastered")
        self.assertEqual(self.db.get_progress(1)["review_count"], 5)
        self.assertEqual(self.db.get_progress(1)["interval_days"], 30)
        self.assertEqual(self.stats()["total"], 1)

    def test_streak_gaps_and_periods(self):
        today = datetime.now().date()
        for offset in (0, 2):
            self.db._execute("INSERT INTO added_days(day) VALUES(?)",
                             ((today - timedelta(days=offset)).isoformat(),))
        self.assertEqual(self.stats()["streak"], 1)
        self.db._execute("INSERT INTO added_days(day) VALUES(?)",
                         ((today - timedelta(days=1)).isoformat(),))
        self.assertEqual(self.stats()["streak"], 3)
        word, _ = self.db.save_word("today", "ENG", "TUR", ["bugün"])
        noon = datetime.combine(today, datetime.min.time()).astimezone() + timedelta(hours=12)
        state = srs.apply_grade(None, "hard", noon)
        self.db.record_grade(word, state, srs.STATUS_REVIEWING,
                             noon.isoformat(timespec="seconds"), grade="hard")
        start, end = local_day_bounds()
        stats = self.db.dashboard_stats(start, end, start, end, noon.isoformat())
        self.assertEqual(stats["added"], 1)
        self.assertEqual(stats["reviews"], 1)
        # Hard reschedules a day out, so the word is done for today and no
        # longer due or ready.
        self.assertEqual(stats["done"], 1)
        self.assertEqual(stats["ready"], 0)
        self.assertEqual(stats["due"], 0)

    def test_dictionary_favorites_details_and_legacy_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "words.db")
            db = Database(path)
            first, _ = db.save_word("book", "ENG", "TUR", ["kitap", "cilt"])
            second, _ = db.save_word("tree", "ENG", "TUR", ["ağaç"])
            db.save_details(first, "Yazılı eser", ["Read the book.", "The book is open."])
            db.set_words_favorite([first], True)
            self.assertEqual(db.list_words("ENG", "TUR", favorites_only=True)[0]["id"], first)
            self.assertEqual(db.list_words("ENG", "TUR", search="open")[0]["id"], first)
            self.assertEqual(len(db.get_word(first)["meanings"]), 2)
            db._conn().execute("ALTER TABLE words DROP COLUMN favorite")
            db._conn().commit()
            db.close()
            db = Database(path)
            self.assertEqual(db.get_word(first)["favorite"], 0)
            self.assertEqual(db.get_word(first)["definition"], "Yazılı eser")
            self.assertEqual(db.get_word(second)["text"], "tree")
            db.close()


class QtTests(unittest.TestCase):
    def test_window_pages_and_theme(self):
        from PySide6.QtWidgets import QApplication
        from main_window import DictionaryApp
        from dashboard import DashboardWindow
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"LOCALAPPDATA": directory}), \
             patch.object(DictionaryApp, "_restart_global_shortcut", lambda self: None), \
             patch.object(DictionaryApp, "show_first_run_wizard", lambda self: None):
            main = DictionaryApp()
            main.show()
            app.processEvents()
            positions = [w.geometry() for w in (main.word_entry, main.source_lang_button,
                         main.translation_entry, main.target_lang_button, main.pin_button,
                         main.dashboard_button, main.save_button, main.settings_button)]
            self.assertFalse(main.save_button.icon().isNull())
            main.theme_manager.set_theme_mode("dark")
            main.apply_new_theme()
            app.processEvents()
            self.assertEqual(positions, [w.geometry() for w in (
                main.word_entry, main.source_lang_button, main.translation_entry,
                main.target_lang_button, main.pin_button, main.dashboard_button,
                main.save_button, main.settings_button)])
            main.database.save_word("test", "ENG", "TUR", ["deneme"])
            dashboard = DashboardWindow(main)
            dashboard.show()
            for page in ("overview", "dictionary", "learning", "settings"):
                dashboard.show_page(page)
                app.processEvents()
            self.assertEqual(dashboard.settings_panel.category_list.count(), 7)
            for row in range(7):
                dashboard.settings_panel.category_list.setCurrentRow(row)
                app.processEvents()
            panel = dashboard.settings_panel
            panel.settings_saved.disconnect(dashboard._on_settings_saved)
            saved = []
            panel.settings_saved.connect(saved.append)
            for radio in panel.theme_buttons.buttons():
                if radio.property("theme_value") == "light":
                    radio.setChecked(True)
            panel.provider_combo.setCurrentIndex(panel.provider_combo.findData("mymemory"))
            panel.restore_clipboard_check.setChecked(False)
            panel._save()
            self.assertEqual(saved[0]["theme_mode"], "light")
            self.assertEqual(saved[0]["translation_provider"], "mymemory")
            self.assertFalse(saved[0]["restore_clipboard"])
            from learning import ReviewWindow
            review = ReviewWindow(dashboard, main.database, main.language_manager,
                                  main.localization_manager, main.theme_manager.colors, "ENG", "TUR")
            self.assertEqual(len(review.deck), 1)
            review.flip()
            self.assertEqual(review.card.side, 1)
            review._grade("easy")
            self.assertEqual(main.database.review_count("ENG", "TUR"), 1)
            review.close()
            dashboard.close()
            main.hide()
            main.database.close()
            main.deleteLater()
            dashboard.deleteLater()
            app.processEvents()

    def test_capture_translation_and_save(self):
        from PySide6.QtWidgets import QApplication
        from main_window import DictionaryApp
        from translator import TranslationResult
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"LOCALAPPDATA": directory}), \
             patch.object(DictionaryApp, "_restart_global_shortcut", lambda self: None), \
             patch.object(DictionaryApp, "show_first_run_wizard", lambda self: None), \
             patch.object(DictionaryApp, "detect_language", lambda self, text: False):
            main = DictionaryApp()
            with patch.object(main.translation_service, "translate_async") as translate:
                main.show_and_translate("hello")
                translate.assert_called_once_with("hello", "ENG", "TUR")
                main._on_translation_finished(TranslationResult("hello", "ENG", "TUR", text="Merhaba"))
                self.assertEqual(main.translation_entry.text(), "Merhaba")
                main.save_to_dictionary()
                word = main.database.get_word_by_text("hello", "ENG", "TUR")
                self.assertEqual(word["meanings"][0]["text"], "Merhaba")
            main.translation_timer.stop()
            main.hide()
            main.tray.hide()
            main.database.close()
            main.deleteLater()
            app.processEvents()

    def test_dictionary_multi_select_toolbar_and_actions(self):
        from PySide6.QtCore import QItemSelectionModel, Qt
        from PySide6.QtWidgets import QApplication
        from main_window import DictionaryApp
        from dictionary import DictionaryWindow
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"LOCALAPPDATA": directory}), \
             patch.object(DictionaryApp, "_restart_global_shortcut", lambda self: None), \
             patch.object(DictionaryApp, "show_first_run_wizard", lambda self: None):
            main = DictionaryApp()
            first, _ = main.database.save_word("book", "ENG", "TUR", ["kitap", "cilt"])
            second, _ = main.database.save_word("tree", "ENG", "TUR", ["ağaç"])
            main.database.save_details(first, "Yazılı eser", ["Read this book.", "The book is open."])
            dictionary = DictionaryWindow(main, embedded=True)
            first_row = next(row for row in range(dictionary.table.rowCount())
                             if dictionary.table.item(row, 0).data(Qt.UserRole) == first)
            second_row = next(row for row in range(dictionary.table.rowCount())
                              if dictionary.table.item(row, 0).data(Qt.UserRole) == second)
            dictionary.table.selectRow(first_row)
            app.processEvents()
            self.assertFalse(dictionary.action_bar.isHidden())
            self.assertIn("Yazılı eser", dictionary.details_definition.text())
            dictionary.table.selectionModel().select(
                dictionary.table.model().index(second_row, 0),
                QItemSelectionModel.Select | QItemSelectionModel.Rows)
            self.assertEqual(len(dictionary._selected_word_ids()), 2)
            dictionary.copy_selected()
            self.assertIn("book", QApplication.clipboard().text())
            dictionary.toggle_selected_favorite()
            self.assertEqual(main.database.get_word(first)["favorite"], 1)
            self.assertEqual(main.database.get_word(second)["favorite"], 1)
            dictionary.favorites_button.setChecked(True)
            self.assertEqual(dictionary.table.rowCount(), 2)
            with patch("dictionary.confirm", return_value=True):
                dictionary.delete_selected()
            self.assertEqual(main.database.count_words("ENG", "TUR"), 0)
            dictionary.close()
            main.tray.hide()
            main.database.close()
            main.deleteLater()
            app.processEvents()


class AITests(unittest.TestCase):
    def test_provider_responses_and_errors(self):
        import requests
        from ai import AIError, complete
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": '{"definition":"test"}'}}]}
        with patch("ai.requests.post", return_value=response):
            self.assertEqual(complete("openai", "gpt-4o-mini", "test", "prompt"),
                             '{"definition":"test"}')
        response.json.return_value = {"candidates": [{"content": {"parts": [{"text": "result"}]}}]}
        with patch("ai.requests.post", return_value=response):
            self.assertEqual(complete("gemini", "gemini-2.5-flash", "test", "prompt"), "result")
        for status in (401, 429, 500):
            response.status_code = status
            with patch("ai.requests.post", return_value=response), self.assertRaises(AIError):
                complete("openai", "gpt-4o-mini", "test", "prompt")
        with patch("ai.requests.post", side_effect=requests.Timeout), self.assertRaises(AIError):
            complete("gemini", "gemini-2.5-flash", "test", "prompt")

    def test_existing_database_and_optional_details(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "old.db")
            db = Database(path)
            word_id, _ = db.save_word("book", "ENG", "TUR", ["kitap", "defter"])
            db._conn().execute("DROP TABLE word_details")
            db._conn().commit()
            db.close()
            db = Database(path)
            word = db.get_word(word_id)
            self.assertEqual([m["text"] for m in word["meanings"]], ["kitap", "defter"])
            self.assertEqual(word["definition"], "")
            self.assertEqual(word["examples"], [])
            db.save_details(word_id, "Yazılı eser", ["I read a book.", "The book is new."])
            db.close()
            db = Database(path)
            word = db.get_word(word_id)
            self.assertEqual(word["definition"], "Yazılı eser")
            self.assertEqual(len(word["examples"]), 2)
            db.close()

    def test_completion_and_provider_settings(self):
        from ai import AIError, completion_prompt, parse_completion
        from settings import SettingsManager
        prompt = completion_prompt("book", "English", "Türkçe", ["kitap"], "", [],
                                   ["definition", "examples"])
        self.assertIn("kitap", prompt)
        result = parse_completion('{"definition":"Yazılı eser","examples":["A.","B."],'
                                  '"meanings":["ignored"]}', ["definition", "examples"])
        self.assertNotIn("meanings", result)
        with self.assertRaises(AIError):
            parse_completion('{"examples":["only one"]}', ["examples"])
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "settings.db")
            db = Database(path)
            settings = SettingsManager(db)
            self.assertEqual(settings.get("ai_provider"), "openai")
            settings.update({"ai_provider": "gemini", "ai_gemini_model": "gemini-2.5-flash"})
            db.close()
            db = Database(path)
            self.assertEqual(SettingsManager(db).get("ai_provider"), "gemini")
            db.close()

    def test_editable_completion_preserves_existing_fields(self):
        from PySide6.QtWidgets import QApplication
        from core import LanguageManager, ThemeManager
        from dictionary import WordEditDialog
        from localization import LocalizationManager
        app = QApplication.instance() or QApplication([])
        service = Mock()
        seed = {"text": "book", "meanings": [{"text": "kitap"}],
                "definition": "Yazılı eser", "examples": ["A book."]}
        dialog = WordEditDialog(None, LocalizationManager(), ThemeManager("light").colors,
                                "ENG", "TUR", seed, service, LanguageManager())
        self.assertFalse(dialog.ai_checks["definition"].isChecked())
        service.generate.side_effect = lambda *args: args[-1](
            {"meanings": ["cilt"], "examples": ["A book.", "Read a book."]}, "")
        dialog._generate_ai()
        self.assertEqual(dialog.definition_edit.text(), "Yazılı eser")
        self.assertEqual(dialog.meaning_texts(), ["kitap", "cilt"])
        self.assertEqual(dialog.details()[1], ["A book.", "Read a book."])
        dialog.definition_edit.setText("Düzenlenmiş tanım")
        self.assertEqual(dialog.details()[0], "Düzenlenmiş tanım")
        dialog.close()


class AIButtonTests(unittest.TestCase):
    def test_unconfigured_buttons_do_nothing(self):
        from PySide6.QtWidgets import QApplication
        from main_window import DictionaryApp
        from dictionary import WordEditDialog
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"LOCALAPPDATA": directory, "OPENAI_API_KEY": "",
                                     "GOOGLE_API_KEY": ""}), \
             patch.object(DictionaryApp, "_restart_global_shortcut", lambda self: None), \
             patch.object(DictionaryApp, "show_first_run_wizard", lambda self: None):
            main = DictionaryApp()
            main.word_entry.setText("book")
            with patch("main_window.WordEditDialog") as dialog_class, \
                 patch.object(main.ai_service, "generate") as generate:
                main.open_ai_completion()
                dialog_class.assert_not_called()
                dialog = WordEditDialog(None, main.localization_manager, main.theme_manager.colors,
                                        "ENG", "TUR", {"text": "book", "meanings": []},
                                        main.ai_service, main.language_manager)
                dialog._generate_ai()
                generate.assert_not_called()
                self.assertEqual(dialog.ai_status.text(), "")
                dialog.close()
            main.tray.hide()
            main.database.close()
            main.deleteLater()
            app.processEvents()

    def test_configured_main_and_dictionary_share_completion(self):
        from PySide6.QtWidgets import QApplication, QDialog
        from main_window import DictionaryApp
        from dictionary import DictionaryWindow, WordEditDialog
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"LOCALAPPDATA": directory}), \
             patch.object(DictionaryApp, "_restart_global_shortcut", lambda self: None), \
             patch.object(DictionaryApp, "show_first_run_wizard", lambda self: None):
            main = DictionaryApp()
            main.ai_service.keys["openai"] = "test"
            def generate(word, source, target, meanings, definition, examples, fields, callback):
                values = {"meanings": ["ağaç"], "definition": "Odunsu bitki",
                          "examples": ["The tree is tall.", "A tree grows here."]}
                callback({key: values[key] for key in fields}, "")
            def accept_dialog(dialog):
                dialog._generate_ai()
                return QDialog.Accepted
            with patch.object(main.ai_service, "generate", side_effect=generate) as request, \
                 patch.object(WordEditDialog, "exec", accept_dialog), \
                 patch("main_window.QTimer.singleShot"), \
                 patch("dictionary.info"):
                main.word_entry.setText("tree")
                main.translation_timer.stop()
                main.open_ai_completion()
                word = main.database.get_word_by_text("tree", "ENG", "TUR")
                self.assertEqual(word["definition"], "Odunsu bitki")
                main.database.save_details(word["id"], "Mevcut tanım", [])
                dictionary = DictionaryWindow(main, embedded=True)
                dictionary.table.setCurrentCell(0, 0)
                dictionary.edit_word()
                word = main.database.get_word(word["id"])
                self.assertEqual(word["definition"], "Mevcut tanım")
                self.assertEqual(len(word["examples"]), 2)
                self.assertEqual(request.call_count, 2)
                dictionary.close()
            main.tray.hide()
            main.database.close()
            main.deleteLater()
            app.processEvents()


class FallbackTests(unittest.TestCase):
    def test_google_fallback_and_manual_providers(self):
        from core import LanguageManager
        from translator import TranslationError, TranslationService
        with tempfile.TemporaryDirectory() as directory:
            db = Database(os.path.join(directory, "test.db"))
            service = TranslationService(db, LanguageManager())
            results = []
            service.finished.connect(results.append)
            with patch.object(service._pool, "start", side_effect=lambda task: task.run()), \
                 patch("translator.GoogleTranslator.translate") as google, \
                 patch.object(service.translator, "translate") as memory, \
                 patch("translator.DeepLTranslator.translate") as deepl:
                google.return_value = ("Merhaba", [])
                service.translate_async("hello", "ENG", "TUR")
                self.assertTrue(results[-1].ok)
                self.assertFalse(results[-1].fallback)
                memory.assert_not_called()
                google.side_effect = TranslationError("google_limited")
                memory.return_value = ("Kitap", ["Cilt"])
                service.translate_async("book", "ENG", "TUR")
                self.assertTrue(results[-1].ok)
                self.assertTrue(results[-1].fallback)
                self.assertEqual(results[-1].text, "Kitap")
                memory.side_effect = TranslationError("offline")
                service.translate_async("tree", "ENG", "TUR")
                self.assertEqual(results[-1].error, "offline")
                db.set_setting("translation_provider", "mymemory")
                service.translate_async("water", "ENG", "TUR")
                self.assertFalse(results[-1].fallback)
                db.set_setting("translation_provider", "deepl")
                service.deepl_key = "test"
                deepl.side_effect = TranslationError("quota")
                service.translate_async("house", "ENG", "TUR")
                self.assertEqual(results[-1].error, "quota")
                self.assertFalse(results[-1].fallback)
            db.close()

    def test_notice_once_across_restart(self):
        from PySide6.QtWidgets import QApplication
        from main_window import DictionaryApp
        from translator import TranslationResult
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"LOCALAPPDATA": directory}), \
             patch.object(DictionaryApp, "_restart_global_shortcut", lambda self: None), \
             patch.object(DictionaryApp, "show_first_run_wizard", lambda self: None), \
             patch.object(DictionaryApp, "translate_word", lambda self: None):
            for iteration in range(2):
                main = DictionaryApp()
                main.word_entry.setText("hello")
                main.translation_timer.stop()
                result = TranslationResult("hello", "ENG", "TUR", text="Merhaba", fallback=True)
                with patch.object(main.tray.icon, "showMessage") as notice:
                    main._on_translation_finished(result)
                    main._on_translation_finished(result)
                    self.assertEqual(notice.call_count, 1 if iteration == 0 else 0)
                main.translation_timer.stop()
                main.hide()
                main.tray.hide()
                main.database.close()
                main.deleteLater()
            app.processEvents()


class TranslationTests(unittest.TestCase):
    def test_provider_requests_and_errors(self):
        import requests
        from translator import GoogleTranslator, DeepLTranslator, TranslationError
        response = Mock(status_code=200)
        response.json.return_value = [[["Mer", "Hello"], ["haba", " world"]], None, "en"]
        with patch("translator.requests.get", return_value=response) as request:
            self.assertEqual(GoogleTranslator().translate("Hello world", "en", "tr")[0],
                             "Merhaba")
            self.assertEqual(request.call_args.kwargs["params"]["sl"], "en")
        response.status_code = 403
        with patch("translator.requests.post", return_value=response):
            with self.assertRaises(TranslationError) as error:
                DeepLTranslator("test").translate("Hello", "EN", "TR")
            self.assertEqual(error.exception.kind, "invalid_key")
        with self.assertRaises(TranslationError) as error:
            DeepLTranslator("").translate("Hello", "EN", "TR")
        self.assertEqual(error.exception.kind, "missing_key")
        with patch("translator.requests.get", side_effect=requests.Timeout):
            with self.assertRaises(TranslationError) as error:
                GoogleTranslator().translate("Hello", "en", "tr")
            self.assertEqual(error.exception.kind, "timeout")
        response.status_code = 429
        with patch("translator.requests.get", return_value=response):
            with self.assertRaises(TranslationError) as error:
                GoogleTranslator().translate("Hello", "en", "tr")
            self.assertEqual(error.exception.kind, "google_limited")
        response.status_code = 403
        with patch("translator.requests.get", return_value=response):
            with self.assertRaises(TranslationError) as error:
                GoogleTranslator().translate("Hello", "en", "tr")
            self.assertEqual(error.exception.kind, "service")

    def test_provider_default_persistence_and_cache(self):
        from core import LanguageManager
        from settings import SettingsManager
        from translator import TranslationService, _cache_key
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.db")
            db = Database(path)
            self.assertEqual(SettingsManager(db).get("translation_provider"), "google")
            db.set_setting("translation_provider", "deepl")
            db.close()
            db = Database(path)
            self.assertEqual(SettingsManager(db).get("translation_provider"), "deepl")
            service = TranslationService(db, LanguageManager())
            self.assertEqual(service.translate_async("hello", "ENG", "TUR").error, "missing_key")
            self.assertNotEqual(_cache_key("google", "hello"), _cache_key("mymemory", "hello"))
            db.close()


if __name__ == "__main__":
    unittest.main()
