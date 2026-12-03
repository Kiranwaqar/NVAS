"""Scan and scheduled-scan endpoints: admin-only, allowlisted, rate-limited.

The route functions are called directly with a test database session and a
user object, so no web server, Nmap or network access is needed.
"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import BackgroundTasks, HTTPException

from app.models.scan_log import ScanLog
from app.models.scheduled_scan import ScheduledScan
from app.routes import scheduled_scans as scheduled_routes
from app.routes.scan import start_scan
from app.services import rate_limit
from app.services.scanner import scan_target

from tests.db_helpers import make_test_session

ADMIN = SimpleNamespace(id=1, username="admin", role="admin")
USER = SimpleNamespace(id=2, username="viewer", role="user")


class ScanRouteTestCase(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()
        self.addCleanup(self.db.close)

        saved_env = os.environ.copy()
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved_env)))
        os.environ["ALLOWED_SCAN_NETWORKS"] = "192.168.1.0/24"
        os.environ["MAX_SCAN_HOSTS"] = "256"

        rate_limit.user_requests.clear()
        self.addCleanup(rate_limit.user_requests.clear)

    def assert_status(self, status_code, func, *args, **kwargs):
        with self.assertRaises(HTTPException) as error:
            func(*args, **kwargs)
        self.assertEqual(error.exception.status_code, status_code)


class StartScanTests(ScanRouteTestCase):
    def _start(self, target="192.168.1.10", scan_type="quick", user=ADMIN, tasks=None):
        return start_scan(target, tasks or BackgroundTasks(), scan_type=scan_type, db=self.db, current_user=user)

    def test_admin_scan_is_logged_and_queued(self):
        tasks = BackgroundTasks()
        response = self._start(tasks=tasks)

        log = self.db.query(ScanLog).one()
        self.assertEqual(response, {"message": "Scan started", "scan_id": log.id,
                                    "target": "192.168.1.10", "scan_type": "quick"})
        self.assertEqual(log.status, "pending")
        self.assertEqual(len(tasks.tasks), 1)
        self.assertIs(tasks.tasks[0].func, scan_target)
        self.assertEqual(tasks.tasks[0].args, (log.id, "192.168.1.10", "quick"))

    def test_normal_users_cannot_scan(self):
        self.assert_status(403, self._start, user=USER)
        self.assertEqual(self.db.query(ScanLog).count(), 0)

    def test_targets_outside_the_allowlist_are_rejected(self):
        self.assert_status(403, self._start, target="8.8.8.8")
        self.assertEqual(self.db.query(ScanLog).count(), 0)

    def test_invalid_scan_type_is_rejected(self):
        self.assert_status(400, self._start, scan_type="nuclear")

    def test_scanning_disabled_without_an_allowlist(self):
        del os.environ["ALLOWED_SCAN_NETWORKS"]
        self.assert_status(503, self._start)

    def test_more_than_five_scans_a_minute_is_rate_limited(self):
        for _ in range(5):
            self._start()
        self.assert_status(429, self._start)
        self.assertEqual(self.db.query(ScanLog).count(), 5)


class ScheduledScanRouteTests(ScanRouteTestCase):
    def setUp(self):
        super().setUp()
        self.registered, self.unregistered = [], []
        for name, replacement in [
            ("register_job", lambda scan_id, minutes: self.registered.append((scan_id, minutes))),
            ("unregister_job", self.unregistered.append),
            ("get_next_run_time", lambda scan_id: None),
        ]:
            patcher = patch.object(scheduled_routes, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _create(self, target="192.168.1.0/28", interval=60, scan_type="quick", user=ADMIN):
        return scheduled_routes.create_scheduled_scan(
            target=target, interval_minutes=interval, scan_type=scan_type, db=self.db, current_user=user
        )

    def test_admin_can_create_list_and_delete_a_schedule(self):
        created = self._create()
        schedule_id = created["id"]
        self.assertEqual(self.registered, [(schedule_id, 60)])

        stored = self.db.get(ScheduledScan, schedule_id)
        self.assertEqual((stored.target, stored.scan_type, stored.enabled, stored.created_by),
                         ("192.168.1.0/28", "quick", True, ADMIN.id))

        listed = scheduled_routes.list_scheduled_scans(db=self.db)
        self.assertEqual([s["id"] for s in listed], [schedule_id])

        scheduled_routes.delete_scheduled_scan(schedule_id, db=self.db, current_user=ADMIN)
        self.assertEqual(self.unregistered, [schedule_id])
        self.assertEqual(self.db.query(ScheduledScan).count(), 0)

    def test_normal_users_cannot_manage_schedules(self):
        self.assert_status(403, self._create, user=USER)
        schedule_id = self._create()["id"]
        self.assert_status(403, scheduled_routes.delete_scheduled_scan, schedule_id, db=self.db, current_user=USER)

    def test_schedule_target_must_be_allowlisted(self):
        self.assert_status(403, self._create, target="10.0.0.0/24")
        self.assertEqual(self.registered, [])

    def test_schedule_rejects_invalid_scan_type(self):
        self.assert_status(400, self._create, scan_type="nuclear")

    def test_deleting_a_missing_schedule_is_404(self):
        self.assert_status(404, scheduled_routes.delete_scheduled_scan, 9999, db=self.db, current_user=ADMIN)


if __name__ == "__main__":
    unittest.main()
