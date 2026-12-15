import os
import sqlite3
import tempfile
import time
import unittest

import db


class TestDbConcurrencyAndSchema(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.orig_db_path = db.DB_PATH
        self.orig_legacy_path = db.LEGACY_JSON_PATH
        db.DB_PATH = self.tmp.name
        db.LEGACY_JSON_PATH = self.tmp.name + ".missing.json"
        db._INITIALIZED = False
        db._MEM_CACHE = None
        db.init_db(initial_venues=[{"id": "v1", "name": "Test Cafe"}])

    def tearDown(self):
        db.DB_PATH = self.orig_db_path
        db.LEGACY_JSON_PATH = self.orig_legacy_path
        db._INITIALIZED = False
        db._MEM_CACHE = None
        try:
            os.unlink(self.tmp.name)
        except OSError:
            pass

    def test_unique_slot_prevents_double_active_hold(self):
        future = time.time() + 300
        slot_ts = int(time.time()) + 3600
        data = db.load_data()
        data["reservations"] = [
            {
                "id": "res-1",
                "venueId": "v1",
                "tableId": "T-01",
                "scheduledAt": slot_ts,
                "status": "held",
                "holdExpiresAt": future,
            },
            {
                "id": "res-2",
                "venueId": "v1",
                "tableId": "T-01",
                "scheduledAt": slot_ts,
                "status": "held",
                "holdExpiresAt": future,
            },
        ]
        with self.assertRaises(sqlite3.IntegrityError):
            db.save_data(data)

    def test_expired_hold_releases_unique_slot(self):
        past = time.time() - 60
        future = time.time() + 300
        slot_ts = int(time.time()) + 3600
        data = db.load_data()
        data["reservations"] = [
            {
                "id": "res-old",
                "venueId": "v1",
                "tableId": "T-01",
                "scheduledAt": slot_ts,
                "status": "held",
                "holdExpiresAt": past,
            },
            {
                "id": "res-new",
                "venueId": "v1",
                "tableId": "T-01",
                "scheduledAt": slot_ts,
                "status": "held",
                "holdExpiresAt": future,
            },
        ]
        db.save_data(data)
        status = db.get_db_status()
        self.assertEqual(status["backend"], "sqlite")
        self.assertTrue(status["uniqueSlotIndex"])
        self.assertEqual(status["activeReservationsIndexed"], 1)


if __name__ == "__main__":
    unittest.main()
