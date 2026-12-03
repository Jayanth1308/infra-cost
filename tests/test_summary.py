"""The AI summary is tested with a stand-in client: no network, no API key."""

import unittest
from types import SimpleNamespace

from costview import report, rightsize, summary
from costview.allocate import allocate
from tests.test_sources_allocate import CONFIG, SAMPLE, sample_lines


def sample_facts() -> dict:
    lines = allocate(sample_lines(), CONFIG)
    r = report.build(lines, CONFIG)
    advice = rightsize.as_dicts(rightsize.advise(rightsize.load_utilisation(SAMPLE / "utilisation-2026-11.csv"), lines, r["month"]))
    return summary.facts(r, advice)


class FakeClient:
    """Mimics client.beta.messages.create and records the request."""

    def __init__(self, text: str, stop_reason: str = "end_turn"):
        self.text, self.stop_reason, self.request = text, stop_reason, None
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.request = kwargs
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            model=kwargs["model"],
            content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=self.text)],
        )


class Template(unittest.TestCase):
    def test_template_mentions_the_key_figures(self):
        text = summary.template(sample_facts())
        self.assertIn("USD 9,032.60", text)
        self.assertIn("up 23.4%", text)
        self.assertIn("rpc +USD 904.20 (+25.0%)", text)
        self.assertIn("USD 326.00 (3.6%)", text)
        self.assertIn("1 machine is running hot: val-sol-ash-01", text)

    def test_template_numbers_pass_the_guard(self):
        f = sample_facts()
        self.assertEqual(summary.unsupported_numbers(summary.template(f), f), [])


class Guard(unittest.TestCase):
    def setUp(self):
        self.f = sample_facts()

    def test_accepts_figures_from_the_facts_and_rounding(self):
        text = "November came to USD 9,033, up 23.4% on October's 7,317. RPC grew 904.20 as rpc-eth-archive-03 came online."
        self.assertEqual(summary.unsupported_numbers(text, self.f), [])

    def test_rejects_invented_figures(self):
        text = "Total spend was USD 9,032.60, and moving to committed use would save about 1,800 a month (20%)."
        self.assertEqual(summary.unsupported_numbers(text, self.f), ["1,800", "20"])

    def test_rejects_arithmetic_the_facts_do_not_contain(self):
        # 904.20 + 690.00 is true but not a fact, so it is not trusted.
        self.assertEqual(summary.unsupported_numbers("rpc and validators added 1,594.20 between them", self.f), ["1,594.20"])


class Narrate(unittest.TestCase):
    def setUp(self):
        self.f = sample_facts()

    def test_uses_claude_text_when_it_checks_out(self):
        client = FakeClient("Infrastructure cost for 2026-11 was USD 9,032.60, up 23.4%. 3.6% of it still needs an owner.")
        text, source = summary.narrate(self.f, client)
        self.assertTrue(text.startswith("Infrastructure cost for 2026-11"))
        self.assertEqual(source, f"claude ({summary.MODEL})")

    def test_request_shape(self):
        client = FakeClient("ok")
        summary.narrate(self.f, client)
        req = client.request
        self.assertEqual(req["model"], summary.MODEL)
        self.assertEqual(req["output_config"], {"effort": "low"})
        self.assertEqual(req["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", req["betas"])
        self.assertNotIn("temperature", req)
        self.assertNotIn("thinking", req)
        self.assertEqual(req["messages"][0]["role"], "user")
        self.assertIn('"total": 9032.6', req["messages"][0]["content"])

    def test_falls_back_on_invented_number(self):
        text, source = summary.narrate(self.f, FakeClient("Spend was USD 12,400 this month."))
        self.assertEqual(text, summary.template(self.f))
        self.assertIn("12,400", source)

    def test_falls_back_on_refusal_and_truncation(self):
        for stop in ("refusal", "max_tokens"):
            text, source = summary.narrate(self.f, FakeClient("", stop))
            self.assertEqual(text, summary.template(self.f))
            self.assertTrue(source.startswith("template"))

    def test_falls_back_without_credentials(self):
        class NoCredentials:
            beta = SimpleNamespace(messages=SimpleNamespace(create=self.raise_type_error))

        text, source = summary.narrate(self.f, NoCredentials())
        self.assertEqual(text, summary.template(self.f))
        self.assertIn("Could not resolve authentication method", source)

    @staticmethod
    def raise_type_error(**_):
        raise TypeError("Could not resolve authentication method.")


if __name__ == "__main__":
    unittest.main()
