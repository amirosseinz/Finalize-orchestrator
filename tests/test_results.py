import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/finalize/scripts"))
from checks import suite_counts


class SuiteResults(unittest.TestCase):
    def parse(self, fmt, xml):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.xml"
            path.write_text(xml)
            return suite_counts({"format": fmt}, io.BytesIO(), path)

    def test_junit_counts_real_cases_once(self):
        xml = ('<testsuites tests="2" skipped="1"><testsuite tests="2" skipped="1">'
               '<testcase name="a"/><testcase name="b"><skipped/></testcase></testsuite></testsuites>')
        self.assertEqual(self.parse("junit", xml), (1, 1))

    def test_incomplete_failing_and_retried_reports(self):
        for xml in ['<testsuite tests="2" skipped="1"><testcase/></testsuite>',
                    '<testsuite tests="10"><testcase/></testsuite>',
                    '<testsuite errors="1"><testcase/></testsuite>',
                    '<testsuite><testcase><failure/></testcase></testsuite>',
                    '<testsuite><testcase><flakyFailure/></testcase></testsuite>']:
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                self.parse("junit", xml)

    def test_trx(self):
        xml = ('<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010">'
               '<ResultSummary outcome="Completed"><Counters total="3" passed="2" notExecuted="1"/>'
               '</ResultSummary></TestRun>')
        self.assertEqual(self.parse("trx", xml), (2, 1))
        with self.assertRaises(ValueError):
            self.parse("trx", xml.replace('total="3"', 'total="4"'))

    def test_trx_rejects_nonpassing_counters_even_when_totals_agree(self):
        xml = ('<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010">'
               '<ResultSummary outcome="Completed"><Counters total="3" passed="2" notExecuted="1" {}/>'
               '</ResultSummary></TestRun>')
        self.assertEqual(self.parse("trx", xml.format('failed="0" aborted="0"')), (2, 1))
        for field in ("failed", "error", "timeout", "aborted", "inconclusive",
                      "passedButRunAborted", "notRunnable", "disconnected", "inProgress", "pending"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "nonpassing"):
                self.parse("trx", xml.format(f'{field}="1"'))

    def test_unittest_zero_exit_with_zero_cases(self):
        self.assertEqual(suite_counts({"format":"unittest"},
                                      io.BytesIO(b"Ran 0 tests in 0.0s\n\nOK\n"), None), (0, 0))

    def test_node_tap_counts_passes_skips_and_todos_with_nested_suites(self):
        body = (b"TAP version 13\n1..2\n# tests 4\n# suites 1\n# pass 2\n# fail 0\n"
                b"# cancelled 0\n# skipped 1\n# todo 1\n# duration_ms 23.45\n")
        gate = {"format": "node-tap"}
        self.assertEqual(suite_counts(gate, io.BytesIO(body), None), (2, 2))
        self.assertEqual(suite_counts(gate, io.BytesIO(body.replace(b"\n", b"\r\n")), None), (2, 2))
        for invalid in (
            body.replace(b"# tests 4", b"# tests 9"),
            body.replace(b"# tests 4", b"# tests 5").replace(b"# fail 0", b"# fail 1"),
            body.replace(b"# tests 4", b"# tests 5").replace(b"# cancelled 0", b"# cancelled 1"),
            body.split(b"# todo")[0],
        ):
            with self.subTest(output=invalid), self.assertRaises(ValueError):
                suite_counts(gate, io.BytesIO(invalid), None)
