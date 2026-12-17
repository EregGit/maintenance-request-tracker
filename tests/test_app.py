import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import Store, validate_new  # noqa: E402


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_seed_and_stats(self):
        stats = self.store.stats()
        self.assertEqual(stats["total"], 5)
        self.assertEqual(stats["by_status"]["Open"], 3)

    def test_create_and_filter(self):
        created = self.store.create({
            "property": "Ridgeview Apartments", "unit": "101",
            "resident": "Demo Resident F", "category": "Plumbing",
            "priority": "Urgent", "description": "Burst pipe in bathroom.",
        })
        self.assertEqual(created["status"], "Open")
        urgent = self.store.list({"priority": "Urgent"})
        self.assertTrue(all(r["priority"] == "Urgent" for r in urgent))
        self.assertEqual(urgent[0]["id"], created["id"])  # urgent first

    def test_validation(self):
        errors = validate_new({"category": "Nope", "priority": "Whenever"})
        self.assertGreaterEqual(len(errors), 4)

    def test_update_and_delete(self):
        item = self.store.list({})[0]
        updated = self.store.update(item["id"], {"status": "Completed"})
        self.assertEqual(updated["status"], "Completed")
        with self.assertRaises(ValueError):
            self.store.update(item["id"], {"status": "Banana"})
        self.assertTrue(self.store.delete(item["id"]))
        self.assertIsNone(self.store.get(item["id"]))

    def test_search(self):
        hits = self.store.list({"q": "gate"})
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["category"], "Safety")


if __name__ == "__main__":
    unittest.main()
