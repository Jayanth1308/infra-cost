import json
import tempfile
import unittest
from pathlib import Path

from costview.allocate import ConfigError, allocate, load_config
from costview.model import UNALLOCATED, CostLine, SourceError
from costview.sources import baremetal, digitalocean, gcp, load_all

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "sample"
CONFIG = load_config(ROOT / "allocation.yaml")


def sample_lines() -> list[CostLine]:
    return load_all(
        {
            "gcp": [SAMPLE / "gcp-billing.jsonl"],
            "digitalocean": [SAMPLE / "do-invoice-2026-10.csv", SAMPLE / "do-invoice-2026-11.csv"],
            "baremetal": [SAMPLE / "baremetal.csv"],
        },
        "USD",
    )


class Sources(unittest.TestCase):
    def tmp(self, name: str, text: str) -> Path:
        directory = Path(tempfile.mkdtemp())
        path = directory / name
        path.write_text(text)
        return path

    def test_gcp_nested_export_row_with_credits(self):
        lines = [line for line in gcp.load(SAMPLE / "gcp-billing.jsonl", "USD") if line.resource == "rpc-arb-full-01" and line.month == "2026-11"]
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual((line.account, line.gross, line.credits, line.net), ("chain-prod", 288.0, -22.0, 266.0))
        self.assertEqual(line.sku, "Compute Engine: N2 Instance Core running in Americas")
        self.assertEqual(line.labels["service"], "rpc")

    def test_gcp_flat_bigquery_columns(self):
        row = {"invoice_month": "202611", "project_id": "p", "service": "Cloud Storage", "sku": "Standard", "cost": 10, "currency": "USD", "labels": []}
        (line,) = gcp.load(self.tmp("flat.jsonl", json.dumps(row)), "USD")
        self.assertEqual((line.month, line.account, line.sku, line.net), ("2026-11", "p", "Cloud Storage: Standard", 10.0))

    def test_gcp_rejects_other_currency(self):
        row = {"invoice_month": "202611", "project_id": "p", "service": "x", "sku": "y", "cost": 10, "currency": "INR"}
        with self.assertRaisesRegex(SourceError, "currency INR"):
            gcp.load(self.tmp("inr.jsonl", json.dumps(row)), "USD")

    def test_digitalocean_name_and_amount(self):
        lines = digitalocean.load(SAMPLE / "do-invoice-2026-11.csv", "USD")
        lb = next(line for line in lines if line.sku == "Load Balancers")
        self.assertEqual((lb.resource, lb.month, lb.gross, lb.account), ("lb-rpc-blr1", "2026-11", 12.0, "rpc-edge"))

    def test_digitalocean_missing_column(self):
        with self.assertRaisesRegex(SourceError, "missing columns"):
            digitalocean.load(self.tmp("bad.csv", "product,description\nDroplets,x\n"), "USD")

    def test_digitalocean_credit_line_is_a_credit(self):
        text = "product,description,start,USD,project_name\nCredit,promo,2026-11-01 00:00:00 +0000,-$25.00,\n"
        (line,) = digitalocean.load(self.tmp("credit.csv", text), "USD")
        self.assertEqual((line.gross, line.credits, line.account), (0.0, -25.0, "(no project)"))

    def test_baremetal_tags(self):
        lines = baremetal.load(SAMPLE / "baremetal.csv", "USD")
        new = next(line for line in lines if line.resource == "val-eth-ash-01")
        self.assertEqual(new.labels, {"service": "validator", "env": "prod", "component": "ethereum"})

    def test_bad_month(self):
        text = "month,provider,server,plan,amount_usd,tags\n2026-13,latitude,a,b,1,\n"
        with self.assertRaisesRegex(SourceError, "not YYYY-MM"):
            baremetal.load(self.tmp("bm.csv", text), "USD")


class Allocation(unittest.TestCase):
    def setUp(self):
        self.lines = allocate(sample_lines(), CONFIG)

    def find(self, resource: str, month: str = "2026-11") -> CostLine:
        return next(line for line in self.lines if line.resource == resource and line.month == month)

    def test_labels_win(self):
        line = self.find("rpc-eth-full-stg-01")
        self.assertEqual((line.service, line.environment, line.component), ("rpc", "staging", "full-node"))
        self.assertNotIn("chain-staging project", line.allocated_by)

    def test_rule_fills_only_missing_dimensions(self):
        line = self.find("test-node-jd")
        self.assertEqual((line.service, line.environment), (UNALLOCATED, "staging"))
        egress = next(line for line in self.lines if "Egress" in line.sku and line.month == "2026-11")
        self.assertEqual((egress.service, egress.environment, egress.component), (UNALLOCATED, "prod", "egress"))

    def test_name_rules_for_untagged_provider(self):
        self.assertEqual(self.find("lb-rpc-blr1").component, "load-balancer")
        self.assertEqual(self.find("rpc-arb-blr1-01").component, "full-node")
        self.assertEqual(self.find("val-cosmos-fra1-02").service, "validator")

    def test_unmatched_stays_unallocated(self):
        line = self.find("old-bastion", "2026-10")
        self.assertEqual((line.service, line.environment, line.component), (UNALLOCATED,) * 3)


class Config(unittest.TestCase):
    def write(self, text: str) -> Path:
        path = Path(tempfile.mkdtemp()) / "a.yaml"
        path.write_text(text)
        return path

    def test_rejects_unknown_match_key(self):
        with self.assertRaisesRegex(ConfigError, "match keys"):
            load_config(self.write("rules:\n  - {name: x, match: {region: a}, set: {service: b}}\n"))

    def test_rejects_unknown_dimension(self):
        with self.assertRaisesRegex(ConfigError, "set keys"):
            load_config(self.write("rules:\n  - {name: x, match: {resource: a}, set: {team: b}}\n"))

    def test_rejects_bad_regex(self):
        with self.assertRaisesRegex(ConfigError, "bad pattern"):
            load_config(self.write("rules:\n  - {name: x, match: {resource: '('}, set: {service: b}}\n"))


if __name__ == "__main__":
    unittest.main()
