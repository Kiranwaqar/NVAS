"""Missing records answer 404, not a 200 with a "not found" message."""

import unittest
from types import SimpleNamespace

from fastapi import HTTPException

from app.models.asset import Asset
from app.models.scan_log import ScanLog
from app.routes.assets import delete_asset, get_asset
from app.routes.scan_logs import get_scan_status

from tests.db_helpers import make_test_session

ADMIN = SimpleNamespace(id=1, username="admin", role="admin")


class NotFoundTests(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()
        self.addCleanup(self.db.close)

    def assert_404(self, func, *args, **kwargs):
        with self.assertRaises(HTTPException) as error:
            func(*args, **kwargs)
        self.assertEqual(error.exception.status_code, 404)

    def test_missing_asset(self):
        self.assert_404(get_asset, 999, db=self.db)

    def test_deleting_a_missing_asset(self):
        self.assert_404(delete_asset, 999, db=self.db, current_user=ADMIN)

    def test_missing_scan(self):
        self.assert_404(get_scan_status, 999, db=self.db)

    def test_existing_records_still_load_and_delete(self):
        asset = Asset(ip_address="10.0.0.1", hostname="web")
        scan = ScanLog(target="10.0.0.1", status="completed (1 hosts)")
        self.db.add_all([asset, scan])
        self.db.commit()

        self.assertEqual(get_asset(asset.id, db=self.db)["ip_address"], "10.0.0.1")
        self.assertEqual(get_scan_status(scan.id, db=self.db).status, "completed (1 hosts)")
        self.assertEqual(delete_asset(asset.id, db=self.db, current_user=ADMIN), {"message": "Asset deleted"})
        self.assertEqual(self.db.query(Asset).count(), 0)


if __name__ == "__main__":
    unittest.main()
