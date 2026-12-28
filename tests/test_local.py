import os
from pathlib import Path
import unittest

from agent_eval_lab.metrics import compare_batches
from agent_eval_lab.parser import parse_trace
from agent_eval_lab.report import render_html


class LocalEvaluation(unittest.TestCase):
    def test_local_trace(self):
        trace = os.environ.get("LOCAL_TRACE")
        if not trace:
            self.skipTest("Set LOCAL_TRACE to a real Codex JSONL file")
        path = Path(trace)
        run = parse_trace(path, path.stem, strict=True)
        self.assertGreater(run.events, 0)
        self.assertLessEqual(run.tool_failures, run.tool_calls)
        report = render_html(compare_batches("Before", [run], "After", [run], anonymize=True))
        self.assertNotIn(str(path.resolve()), report)
        self.assertNotIn(path.name, report)
        self.assertIn("<svg", report)
