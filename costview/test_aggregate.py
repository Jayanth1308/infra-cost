import unittest

from aggregate import summarize


class SummarizeTest(unittest.TestCase):
    def test_groups_the_whole_set(self) -> None:
        report = summarize(
            [
                {"service": "rpc", "environment": "prod", "amount": 40},
                {"service": "rpc", "environment": "staging", "amount": 10},
                {"service": "ci", "environment": "prod", "amount": 5},
            ]
        )
        self.assertEqual(report["total"], 55)
        self.assertEqual(report["services"]["rpc"], 50)
        self.assertEqual(report["environments"]["prod"], 45)


if __name__ == "__main__":
    unittest.main()
