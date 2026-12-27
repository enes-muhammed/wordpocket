"""Regression tests for scheduling, persistence and Qt pages.

Run with python -m unittest test_wordpocket.
"""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from database import Database, _SCHEMA, local_day_bounds, today_cutoff, utcnow
from learning import CardState, SM2Scheduler, RATINGS


class SchedulerTests(unittest.TestCase):
    def test_grades_and_growth(self):
        scheduler = SM2Scheduler()
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        state = CardState(interval_days=10, ease=2.5, reps=4)
        results = {r: scheduler.schedule(state, r, now) for r in RATINGS}
        self.assertLess(results["forgot"].interval_days, 0.01)
        self.assertLess(results["hard"].interval_days, results["remembered"].interval_days)
        self.assertLess(results["remembered"].interval_days, results["easy"].interval_days)
        for rating in ("hard", "easy"):
            card = CardState()
            for _ in range(8):
                result = scheduler.schedule(card, rating, now)
                card = CardState(result.due_at, result.interval_days, result.ease,
                                 result.reps, result.lapses)
            if rating == "hard":
                hard_interval = card.interval_days
            else:
                self.assertGreater(card.interval_days, hard_interval * 5)
        for _ in range(20):
            previous = state.interval_days
            result = scheduler.schedule(state, "forgot", now)
            if state.lapses and state.reps == 0:
                self.assertLessEqual(result.interval_days, previous)
            state = CardState(result.due_at, result.interval_days, result.ease,
                              result.reps, result.lapses)
        self.assertEqual(state.lapses, 20)
        self.assertGreaterEqual(state.ease, scheduler.MIN_EASE)
        with self.assertRaises(ValueError):
            scheduler.schedule(state, "invalid", now)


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
        scheduler = SM2Scheduler()
        result = scheduler.schedule(CardState(), "easy")
        self.db.record_review(first, "easy", None, result, utcnow())
        self.assertEqual(self.stats()["done"], 1)
        self.assertEqual(self.stats()["due"], 1)
        result = scheduler.schedule(CardState(), "easy")
        self.db.record_review(second, "easy", None, result, utcnow())
        self.assertEqual(self.stats()["due"], 0)
        self.assertEqual(self.stats()["streak"], 1)
        self.db.close()
        self.db = Database(self.path)
        self.assertEqual(self.db.get_progress(first)["reps"], 1)
        self.assertEqual(len(self.db.list_reviews(first)), 1)
        self.db.delete_word(first)
        self.db.delete_word(second)
        self.assertEqual(self.stats()["streak"], 1)

    def test_legacy_migration_preserves_data(self):
        self.db.close()
        os.remove(self.path)
        conn = sqlite3.connect(self.path)
        conn.executescript(_SCHEMA)
        conn.execute("INSERT INTO words VALUES(1,'old','old','ENG','TUR','mastered',?,?)",
                     (utcnow(), utcnow()))
        conn.execute("INSERT INTO meanings VALUES(1,1,'eski','user',0,?)", (utcnow(),))
        conn.execute("INSERT INTO progress VALUES(1,?,30,2.5,5,1,?)",
                     ((datetime.now(timezone.utc) + timedelta(days=30)).isoformat(), utcnow()))
        conn.commit()
        conn.close()
        self.db = Database(self.path)
        self.assertEqual(self.db.get_word(1)["meanings"][0]["text"], "eski")
        self.assertEqual(self.db.get_progress(1)["reps"], 5)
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
        result = SM2Scheduler().schedule(CardState(), "forgot", noon)
        self.db.record_review(word, "forgot", None, result, noon.isoformat())
        start, end = local_day_bounds()
        stats = self.db.dashboard_stats(start, end, start, end, noon.isoformat())
        self.assertEqual(stats["added"], 1)
        self.assertEqual(stats["reviews"], 1)
        self.assertEqual(stats["done"], 0)
        self.assertEqual(stats["ready"], 0)
        self.assertEqual(stats["due"], 1)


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
            self.assertEqual(dashboard.settings_panel.category_list.count(), 5)
            for row in range(5):
                dashboard.settings_panel.category_list.setCurrentRow(row)
                app.processEvents()
            panel = dashboard.settings_panel
            panel.settings_saved.disconnect(dashboard._on_settings_saved)
            saved = []
            panel.settings_saved.connect(saved.append)
            for radio in panel.theme_buttons.buttons():
                if radio.property("theme_value") == "light":
                    radio.setChecked(True)
            panel.restore_clipboard_check.setChecked(False)
            panel._save()
            self.assertEqual(saved[0]["theme_mode"], "light")
            self.assertFalse(saved[0]["restore_clipboard"])
            from learning import ReviewWindow
            review = ReviewWindow(dashboard, main.database, main.language_manager,
                                  main.localization_manager, main.theme_manager.colors, "ENG", "TUR")
            review._reveal_answer()
            self.assertTrue(review.answered)
            review._rate("easy")
            self.assertEqual(main.database.review_count("ENG", "TUR"), 1)
            review.close()
            dashboard.close()
            main.hide()
            main.database.close()
            main.deleteLater()
            dashboard.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
