import io
import json
import unittest
from contextlib import redirect_stdout

from logslim.cli import main
from logslim.core import slim_logs


class LogSlimTests(unittest.TestCase):
    def test_strips_ansi_and_deduplicates_noisy_lines(self):
        lines = [
            "\x1b[31m2026-12-08T10:00:01Z ERROR Connection refused to 0x7fffa12345\x1b[0m",
            "\x1b[31m2026-12-08T10:00:02Z ERROR Connection refused to 0x7fffa99999\x1b[0m",
            "\x1b[31m2026-12-08T10:00:03Z ERROR Connection refused to 0x7fffb00001\x1b[0m",
        ]
        res = slim_logs(lines)
        self.assertEqual(len(res.lines), 1)
        self.assertIn("[x3]", res.lines[0])
        self.assertNotIn("\x1b[", res.lines[0])
        self.assertEqual(res.deduped_lines, 2)
        self.assertEqual(res.error_count, 3)

    def test_collapses_vendor_stack_frames(self):
        lines = [
            "Traceback (most recent call last):",
            '  File "/app/main.py", line 42, in run',
            '  File "/usr/lib/python3.12/site-packages/requests/api.py", line 10, in get',
            '  File "/usr/lib/python3.12/site-packages/urllib3/pool.py", line 88, in urlopen',
            "RuntimeError: boom",
        ]
        res = slim_logs(lines)
        joined = "\n".join(res.lines)
        self.assertIn("2 vendor frames collapsed", joined)
        self.assertIn("/app/main.py", joined)
        self.assertIn("RuntimeError: boom", joined)
        self.assertEqual(res.collapsed_vendor_frames, 2)

    def test_compacts_json_logs(self):
        lines = [
            json.dumps({"level": "error", "msg": "db timeout", "service": "api", "status": 504}),
            json.dumps({"level": "error", "msg": "db timeout", "service": "api", "status": 504}),
        ]
        res = slim_logs(lines)
        self.assertEqual(len(res.lines), 1)
        self.assertIn("[ERROR] db timeout", res.lines[0])
        self.assertIn("status=504", res.lines[0])
        self.assertIn("[x2]", res.lines[0])

    def test_errors_only_extracts_context(self):
        lines = [f"INFO boot step {i}" for i in range(20)]
        lines.append("ERROR failed to bind port 8080")
        lines.extend([f"INFO cleanup {i}" for i in range(10)])
        res = slim_logs(lines, errors_only=True, context=1)
        self.assertLess(len(res.lines), 10)
        self.assertTrue(any("ERROR failed to bind port 8080" in l for l in res.lines))

    def test_cli_json_output(self):
        import tempfile

        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".log") as tmp:
            tmp.write("INFO start\nERROR crash\nERROR crash\n")
            path = tmp.name

        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main([path, "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["summary"]["error_count"], 2)
        self.assertEqual(payload["summary"]["deduped_lines"], 1)


if __name__ == "__main__":
    unittest.main()
