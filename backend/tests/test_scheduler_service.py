"""Recurring scheduled scans (app/services/scheduler_service.py).

Each test gets its own APScheduler instance, started *paused* so jobs are
registered and get a next run time but never actually fire.
"""

import unittest
from datetime import datetime
from unittest.mock import patch

from apscheduler.schedulers.background import BackgroundScheduler

from app.models.scan_log import ScanLog
from app.models.scheduled_scan import ScheduledScan
from app.services import scheduler_service as svc

from tests.db_helpers import make_test_sessionmaker


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.Session = make_test_sessionmaker()
        self.scheduler = BackgroundScheduler()
        self.scans_run = []

        for name, replacement in [
            ("SessionLocal", self.Session),
            ("scheduler", self.scheduler),
            ("scan_target", lambda scan_id, target, scan_type: self.scans_run.append((scan_id, target, scan_type))),
        ]:
            patcher = patch.object(svc, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.db = self.Session()
        self.addCleanup(self.db.close)

    def tearDown(self):
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def _add_schedule(self, enabled=True, interval=60, target="192.168.1.0/28", scan_type="quick"):
        scheduled = ScheduledScan(target=target, scan_type=scan_type, interval_minutes=interval, enabled=enabled)
        self.db.add(scheduled)
        self.db.commit()
        return scheduled.id

    def test_running_a_schedule_logs_and_starts_a_scan(self):
        schedule_id = self._add_schedule()
        before = datetime.utcnow()

        svc._run_scheduled_scan(schedule_id)

        self.db.expire_all()
        log = self.db.query(ScanLog).one()
        self.assertEqual((log.target, log.status), ("192.168.1.0/28", "pending"))
        self.assertEqual(self.scans_run, [(log.id, "192.168.1.0/28", "quick")])
        self.assertGreaterEqual(self.db.get(ScheduledScan, schedule_id).last_run_at, before)

    def test_disabled_or_deleted_schedules_do_nothing(self):
        disabled_id = self._add_schedule(enabled=False)
        svc._run_scheduled_scan(disabled_id)
        svc._run_scheduled_scan(9999)
        self.assertEqual(self.scans_run, [])
        self.assertEqual(self.db.query(ScanLog).count(), 0)

    def test_register_and_unregister_jobs(self):
        self.scheduler.start(paused=True)

        svc.register_job(7, 15)
        job = self.scheduler.get_job("scheduled_scan_7")
        self.assertEqual(job.trigger.interval.total_seconds(), 15 * 60)
        self.assertEqual(job.args, (7,))
        self.assertIsNotNone(svc.get_next_run_time(7))

        # Re-registering replaces the job instead of failing on a duplicate id.
        svc.register_job(7, 30)
        self.assertEqual(len(self.scheduler.get_jobs()), 1)
        self.assertEqual(self.scheduler.get_job("scheduled_scan_7").trigger.interval.total_seconds(), 30 * 60)

        svc.unregister_job(7)
        self.assertIsNone(self.scheduler.get_job("scheduled_scan_7"))
        self.assertIsNone(svc.get_next_run_time(7))
        svc.unregister_job(7)  # removing a missing job is harmless

    def test_startup_loads_only_enabled_schedules(self):
        enabled_id = self._add_schedule(enabled=True, interval=60)
        self._add_schedule(enabled=False, interval=60)

        svc.start_scheduler()
        self.scheduler.pause()

        self.assertTrue(self.scheduler.running)
        self.assertEqual([job.id for job in self.scheduler.get_jobs()], [f"scheduled_scan_{enabled_id}"])

        svc.start_scheduler()  # calling it twice must not start a second scheduler
        self.assertEqual(len(self.scheduler.get_jobs()), 1)


if __name__ == "__main__":
    unittest.main()
