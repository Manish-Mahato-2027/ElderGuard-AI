import unittest
import tempfile
from pathlib import Path
import app
from app import check_vitals, handle, get_history, feather_answer
from model import fall_probability
from model import _sigmoid

class Tests(unittest.TestCase):
    def test_fall(self): self.assertGreater(fall_probability(4, 20, 85), 0.7)
    def test_walking(self): self.assertLess(fall_probability(1.2, 0, 10), 0.3)
    def test_vitals(self):
        self.assertEqual(check_vitals(75, 98, 36.7), [])
        self.assertEqual(len(check_vitals(140, 85, 39)), 3)
    def test_detection_count(self):
        self.assertEqual(handle("/api/detection", {"person_count": 2}), {"person_count": 2})
    def test_history_recording(self):
        item = handle("/api/record", {"level": "info", "event_type": "test", "text": "Test event"})
        self.assertTrue(item["ok"])
        self.assertTrue(any(row["text"] == "Test event" for row in get_history()))
    def test_feather_assistant(self):
        self.assertIn("Hello", feather_answer("hello"))
        self.assertIn("demo model", feather_answer("Tell me about fall checks"))
    def test_assistant_falls_back_when_gemini_key_is_missing(self):
        original_groq_key = app.os.environ.pop("GROQ_API_KEY", None)
        original_gemini_key = app.os.environ.pop("GEMINI_API_KEY", None)
        try:
            reply = handle("/api/assistant", {"message": "hello"})
            self.assertIn("ElderGuard AI", reply["reply"])
        finally:
            if original_groq_key is not None:
                app.os.environ["GROQ_API_KEY"] = original_groq_key
            if original_gemini_key is not None:
                app.os.environ["GEMINI_API_KEY"] = original_gemini_key
    def test_presence_session_records_start_end_and_duration(self):
        original_db = app.DB
        try:
            with tempfile.TemporaryDirectory() as directory:
                app.DB = Path(directory) / "test.db"
                app.init_db()
                handle("/api/presence", {"person_count": 1})
                active = handle("/api/presence", {"person_count": 2})["sessions"][0]
                self.assertTrue(active["active"])
                self.assertEqual(active["max_people"], 2)
                ended = handle("/api/presence", {"person_count": 0})["sessions"][0]
                self.assertFalse(ended["active"])
                self.assertGreaterEqual(ended["duration_seconds"], 0)
        finally:
            app.DB = original_db
    def test_rejects_invalid_api_values(self):
        with self.assertRaises(ValueError):
            handle("/api/presence", {"person_count": -1})
        with self.assertRaises(ValueError):
            handle("/api/presence", {"person_count": 1.5})
        with self.assertRaises(ValueError):
            handle("/api/vitals", {"hr": float("nan"), "spo2": 97, "temp": 36.7})
        with self.assertRaises(ValueError):
            handle("/api/motion", {"peak_g": -1, "stillness_s": 15, "tilt_deg": 80})
    def test_sigmoid_handles_extreme_values(self):
        self.assertEqual(_sigmoid(1000), 1.0)
        self.assertEqual(_sigmoid(-1000), 0.0)

if __name__ == "__main__": unittest.main()
