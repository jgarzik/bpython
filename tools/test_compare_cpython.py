"""Regression tests for per-case comparisons."""

import io
import json
import unittest

from compare_cpython import Outcomes, difference


class ComparisonTests(unittest.TestCase):
    def test_repeated_ids_and_order(self):
        passed = ("test.example", "pass", "")
        skip = ("test.other", "skip", "unavailable")
        self.assertEqual(difference([passed, skip], [skip, passed]), [[], []])
        self.assertEqual(
            difference([passed, passed], [passed, skip]),
            [[passed[:2]], [skip[:2]]],
        )

    def test_record_outcomes(self):
        class Example(unittest.TestCase):
            @unittest.expectedFailure
            def test_expected(self):
                self.fail()

            @unittest.expectedFailure
            def test_unexpected(self):
                pass

            def test_subtest(self):
                with self.subTest(value=1):
                    self.fail()

            def test_shadow(self):
                self.id = 42

            def test_skip(self):
                self.skipTest("optional")

            def test_error(self):
                raise ValueError("broken")

        stream = io.StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Example)
        suite.run(Outcomes(stream))
        rows = [json.loads(line) for line in stream.getvalue().splitlines()]
        self.assertCountEqual(
            [status for _, status, _ in rows],
            ["xfail", "xpass", "fail", "pass", "skip", "error"],
        )
        self.assertTrue(any("(value=1)" in row[0] for row in rows))
        self.assertTrue(any("ValueError: broken" in row[2] for row in rows))


if __name__ == "__main__":
    unittest.main()
