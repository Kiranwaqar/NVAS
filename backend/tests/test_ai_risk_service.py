"""AI risk model serving (app/services/ai_risk_service.py).

These use the real trained model committed at app/ml/risk_model.pkl, so they
also catch a missing/corrupt model file or a scikit-learn version that can no
longer load it.
"""

import unittest
from pathlib import Path
from unittest.mock import patch

from app.models.asset import Asset
from app.models.vulnerability import Vulnerability
from app.services import ai_risk_service
from app.services.ai_risk_service import (
    get_ai_risk_summary,
    get_model_info,
    get_top_ai_risk_assets,
    get_top_ai_risk_vulnerabilities,
    predict_ai_risk,
)

from tests.db_helpers import make_test_session


class PredictionTests(unittest.TestCase):
    def test_scores_stay_within_0_to_100(self):
        for cvss, epss, pct, sev in [
            (0.0, 0.0, 0.0, "LOW"),
            (10.0, 1.0, 1.0, "CRITICAL"),
            (5.0, 0.3, 0.6, "MEDIUM"),
        ]:
            score = predict_ai_risk(cvss, epss, pct, sev)
            self.assertGreaterEqual(score, 0.0)
            self.assertLessEqual(score, 100.0)

    def test_severe_exploited_vulnerability_outscores_a_minor_one(self):
        severe = predict_ai_risk(9.8, 0.9, 0.99, "CRITICAL")
        minor = predict_ai_risk(2.0, 0.001, 0.05, "LOW")
        self.assertGreater(severe, minor + 30)

    def test_higher_cvss_never_lowers_the_score_much(self):
        # The model is a random forest, so it is not perfectly monotonic,
        # but a big CVSS jump with everything else equal should raise the score.
        low = predict_ai_risk(3.0, 0.1, 0.5, "HIGH")
        high = predict_ai_risk(9.0, 0.1, 0.5, "HIGH")
        self.assertGreater(high, low)

    def test_missing_inputs_and_unknown_severity_are_handled(self):
        score = predict_ai_risk(None, None, None, "NOT-A-SEVERITY")
        self.assertEqual(score, predict_ai_risk(0.0, 0.0, 0.0, "LOW"))

    def test_severity_is_case_insensitive(self):
        self.assertEqual(
            predict_ai_risk(7.5, 0.2, 0.7, "high"),
            predict_ai_risk(7.5, 0.2, 0.7, "HIGH"),
        )

    def test_missing_model_file_gives_a_clear_error(self):
        with patch.object(ai_risk_service, "_model", None), patch.object(
            ai_risk_service, "MODEL_PATH", Path("does/not/exist.pkl")
        ):
            with self.assertRaises(RuntimeError) as error:
                predict_ai_risk(5.0, 0.1, 0.5, "MEDIUM")
        self.assertIn("train_model", str(error.exception))


class AggregationTests(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()
        self.web = Asset(ip_address="10.0.0.1", hostname="web")
        self.db_server = Asset(ip_address="10.0.0.2", hostname="db")
        self.db.add_all([self.web, self.db_server])
        self.db.flush()
        self.db.add_all(
            [
                Vulnerability(asset_id=self.web.id, cve_id="CVE-A", cvss_score=9.8,
                              epss_score=0.9, epss_percentile=0.99, severity="CRITICAL"),
                Vulnerability(asset_id=self.web.id, cve_id="CVE-B", cvss_score=3.0,
                              epss_score=0.01, epss_percentile=0.1, severity="LOW"),
                Vulnerability(asset_id=self.db_server.id, cve_id="CVE-C", cvss_score=5.0,
                              epss_score=0.05, epss_percentile=0.4, severity="MEDIUM"),
                Vulnerability(asset_id=None, cve_id="CVE-ORPHAN", cvss_score=7.0, severity="HIGH"),
            ]
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_summary_on_an_empty_database(self):
        empty = make_test_session()
        self.assertEqual(
            get_ai_risk_summary(empty),
            {"composite_risk": 0.0, "security_score": 100.0,
             "vulnerabilities_scored": 0, "assets_at_risk": 0},
        )
        empty.close()

    def test_summary_averages_every_vulnerability(self):
        summary = get_ai_risk_summary(self.db)
        self.assertEqual(summary["vulnerabilities_scored"], 4)
        self.assertEqual(summary["assets_at_risk"], 2)  # the orphan has no asset
        self.assertAlmostEqual(summary["security_score"], 100.0 - summary["composite_risk"], places=2)

    def test_top_vulnerabilities_are_ranked_and_limited(self):
        top = get_top_ai_risk_vulnerabilities(self.db, limit=2)
        self.assertEqual(len(top), 2)
        self.assertEqual(top[0]["cve"], "CVE-A")
        self.assertGreaterEqual(top[0]["ai_risk_score"], top[1]["ai_risk_score"])

    def test_asset_score_is_its_worst_vulnerability(self):
        assets = get_top_ai_risk_assets(self.db)
        self.assertEqual([a["hostname"] for a in assets], ["web", "db"])
        web = assets[0]
        self.assertEqual(web["vulnerability_count"], 2)
        self.assertEqual(web["ai_risk_score"], predict_ai_risk(9.8, 0.9, 0.99, "CRITICAL"))
        self.assertIn(web["ai_risk_level"], {"LOW", "MEDIUM", "HIGH", "CRITICAL"})

    def test_batch_scores_match_one_at_a_time_scores(self):
        top = {v["cve"]: v["ai_risk_score"] for v in get_top_ai_risk_vulnerabilities(self.db, limit=10)}
        self.assertEqual(top["CVE-A"], predict_ai_risk(9.8, 0.9, 0.99, "CRITICAL"))
        self.assertEqual(top["CVE-B"], predict_ai_risk(3.0, 0.01, 0.1, "LOW"))
        self.assertEqual(top["CVE-ORPHAN"], predict_ai_risk(7.0, 0.0, 0.0, "HIGH"))

    def test_each_endpoint_calls_the_model_once_not_once_per_vulnerability(self):
        # Regression: per-row predict() calls made each AI endpoint take ~27 s
        # for 140 vulnerabilities in the lab, so the dashboard never loaded.
        model = ai_risk_service._get_model()
        with patch.object(model, "predict", wraps=model.predict) as predict:
            get_ai_risk_summary(self.db)
            get_top_ai_risk_vulnerabilities(self.db)
            get_top_ai_risk_assets(self.db)
        self.assertEqual(predict.call_count, 3)

    def test_served_model_runs_single_threaded(self):
        self.assertEqual(ai_risk_service._get_model().n_jobs, 1)

    def test_assets_list_is_empty_without_asset_linked_vulnerabilities(self):
        empty = make_test_session()
        self.assertEqual(get_top_ai_risk_assets(empty), [])
        empty.close()


class ModelInfoTests(unittest.TestCase):
    def test_committed_metrics_describe_the_model(self):
        info = get_model_info()
        self.assertEqual(info["algorithm"], "RandomForestRegressor")
        for key in ("r2", "accuracy", "feature_importances", "kev_ground_truth_validation"):
            self.assertIn(key, info)
        # Guard against a badly retrained model being committed by accident.
        self.assertGreater(info["r2"], 0.8)


if __name__ == "__main__":
    unittest.main()
