import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from costview import report, rightsize
from costview.__main__ import main
from costview.allocate import allocate
from costview.web import make_server
from tests.test_sources_allocate import CONFIG, SAMPLE, sample_lines


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = allocate(sample_lines(), CONFIG)
        cls.r = report.build(cls.lines, CONFIG)

    def test_latest_month_and_totals(self):
        r = self.r
        self.assertEqual((r["month"], r["previous_month"]), ("2026-11", "2026-10"))
        self.assertEqual(r["total"], 9032.60)
        self.assertEqual(r["previous_total"], 7317.40)
        self.assertEqual(r["total_change_pct"], 23.4)
        self.assertAlmostEqual(r["gross"] + r["credits"], r["total"], places=2)

    def test_every_dollar_is_in_exactly_one_service(self):
        self.assertAlmostEqual(sum(self.r["by_service"].values()), self.r["total"], places=2)
        self.assertAlmostEqual(sum(self.r["by_provider"].values()), self.r["total"], places=2)
        self.assertAlmostEqual(sum(self.r["by_service_environment"].values()), self.r["total"], places=2)

    def test_movers_respect_thresholds(self):
        movers = {m["service"]: m for m in self.r["movers"]}
        self.assertEqual(set(movers), {"rpc", "validator", "ci"})  # observability +7 and unallocated +34 are under min_amount
        self.assertEqual(movers["validator"]["change"], 690.0)
        self.assertEqual(self.r["movers"][0]["service"], "rpc")  # largest absolute change first

    def test_unallocated_lists_the_lines(self):
        gaps = self.r["unallocated"]
        self.assertEqual(gaps["total"], 326.0)
        self.assertEqual(gaps["share_pct"], 3.6)
        self.assertEqual([g["item"] for g in gaps["lines"]], ["Compute Engine: Network Internet Egress from Americas to Americas", "test-node-jd"])

    def test_first_month_has_no_comparison(self):
        r = report.build(self.lines, CONFIG, "2026-10")
        self.assertIsNone(r["previous_month"])
        self.assertIsNone(r["total_change_pct"])
        self.assertEqual(r["movers"], [])

    def test_unknown_month(self):
        with self.assertRaisesRegex(ValueError, "no cost lines for 2025-01"):
            report.build(self.lines, CONFIG, "2025-01")


class Rightsize(unittest.TestCase):
    def test_actions(self):
        lines = allocate(sample_lines(), CONFIG)
        advice = {a.resource: a for a in rightsize.advise(rightsize.load_utilisation(SAMPLE / "utilisation-2026-11.csv"), lines, "2026-11")}
        self.assertEqual(advice["rpc-arb-full-01"].action, "down")
        self.assertEqual(advice["rpc-arb-full-01"].monthly_cost, 266.0)  # net of credits
        self.assertEqual(advice["rpc-arb-full-01"].estimated_saving, 133.0)
        self.assertEqual(advice["val-sol-ash-01"].action, "up")
        self.assertEqual(advice["rpc-eth-archive-03"].action, "not enough data")
        self.assertEqual(advice["rpc-eth-archive-01"].action, "none")
        self.assertEqual(advice["rpc-eth-archive-01"].estimated_saving, 0.0)

    def test_up_is_listed_first(self):
        lines = allocate(sample_lines(), CONFIG)
        advice = rightsize.advise(rightsize.load_utilisation(SAMPLE / "utilisation-2026-11.csv"), lines, "2026-11")
        self.assertEqual(advice[0].action, "up")


class EndToEnd(unittest.TestCase):
    def run_cli(self, *extra: str) -> tuple[int, dict, str]:
        out = Path(tempfile.mkdtemp())
        code = main(
            [
                "report",
                "--config",
                str(SAMPLE.parent / "allocation.yaml"),
                "--gcp",
                str(SAMPLE / "gcp-billing.jsonl"),
                "--digitalocean",
                str(SAMPLE / "do-invoice-2026-10.csv"),
                "--digitalocean",
                str(SAMPLE / "do-invoice-2026-11.csv"),
                "--baremetal",
                str(SAMPLE / "baremetal.csv"),
                "--utilisation",
                str(SAMPLE / "utilisation-2026-11.csv"),
                "--out",
                str(out / "report.json"),
                "--markdown",
                str(out / "report.md"),
                *extra,
            ]
        )
        return code, json.loads((out / "report.json").read_text()), (out / "report.md").read_text()

    def test_cli_writes_json_and_markdown(self):
        code, doc, md = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual(doc["summary"]["source"], "template")
        self.assertIn("## Needs an owner", md)
        self.assertIn("test-node-jd", md)

    def test_unallocated_gate(self):
        code, _, _ = self.run_cli("--max-unallocated-pct", "2")
        self.assertEqual(code, 1)

    def test_dashboard(self):
        _, doc, _ = self.run_cli()
        path = Path(tempfile.mkdtemp()) / "report.json"
        path.write_text(json.dumps(doc))
        server = make_server(path, port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/") as resp:
                page = resp.read().decode()
            self.assertIn("Infrastructure cost, 2026-11", page)
            self.assertIn("val-sol-ash-01", page)
            with urllib.request.urlopen(base + "/api/report.json") as resp:
                data = json.loads(resp.read())
            self.assertEqual(data["report"]["total"], 9032.60)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
