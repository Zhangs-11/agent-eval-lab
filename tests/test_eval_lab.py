import json
import tempfile
import unittest
from pathlib import Path

from agent_eval_lab.metrics import compare_batches
from agent_eval_lab.parser import apply_verdicts, load_verdicts, parse_trace
from agent_eval_lab.report import render_html


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")


class EvalLabDeterministicTests(unittest.TestCase):
    def test_parse_compare_verdicts_and_privacy(self):
        secret_prompt = "TOP_SECRET_USER_PROMPT_9981"
        secret_output = "SECRET_TOOL_STDOUT_7742"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            trace_a = root / "task-01.jsonl"
            trace_b = root / "task-01.jsonl.b"
            _write_jsonl(
                trace_a,
                [
                    {"timestamp": "2026-12-28T10:00:00Z", "type": "response_item", "payload": {"type": "message", "role": "user", "content": secret_prompt}},
                    {"timestamp": "2026-12-28T10:00:01Z", "type": "response_item", "payload": {"type": "function_call", "call_id": "c1", "name": "shell", "arguments": "{\"cmd\":\"pytest\"}"}},
                    {"timestamp": "2026-12-28T10:00:03Z", "type": "response_item", "payload": {"type": "function_call_output", "call_id": "c1", "output": f"Exit code: 1\n{secret_output}"}},
                    {"timestamp": "2026-12-28T10:00:04Z", "type": "response_item", "payload": {"type": "function_call", "call_id": "c2", "name": "shell", "arguments": "{\"cmd\":\"pytest\"}"}},
                    {"timestamp": "2026-12-28T10:00:06Z", "type": "response_item", "payload": {"type": "function_call_output", "call_id": "c2", "output": "Exit code: 0\nok"}},
                    {"timestamp": "2026-12-28T10:00:07Z", "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 1000, "cached_input_tokens": 600, "output_tokens": 200, "reasoning_output_tokens": 50, "total_tokens": 1200}}}},
                ],
            )
            _write_jsonl(
                trace_b,
                [
                    {"timestamp": "2026-12-28T11:00:00Z", "type": "response_item", "payload": {"type": "function_call", "call_id": "c1", "name": "shell", "arguments": "{\"cmd\":\"pytest\"}"}},
                    {"timestamp": "2026-12-28T11:00:02Z", "type": "response_item", "payload": {"type": "function_call_output", "call_id": "c1", "output": "Exit code: 0\nok"}},
                    {"timestamp": "2026-12-28T11:00:03Z", "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 800, "cached_input_tokens": 600, "output_tokens": 150, "reasoning_output_tokens": 20, "total_tokens": 950}}}},
                ],
            )

            verdicts_csv = root / "verdicts.csv"
            verdicts_csv.write_text("batch,task_id,passed\na,task-01,false\nb,task-01,true\n", encoding="utf-8")

            run_a = parse_trace(trace_a, "task-01", strict=True)
            run_b = parse_trace(trace_b, "task-01", strict=True)

            self.assertEqual(run_a.tool_calls, 2)
            self.assertEqual(run_a.tool_failures, 1)
            self.assertEqual(run_a.tool_repeats, 1)
            self.assertEqual(run_a.consecutive_repeats, 1)
            self.assertEqual(run_b.tool_calls, 1)
            self.assertEqual(run_b.tool_failures, 0)

            verdicts_a = load_verdicts(verdicts_csv, batch_filter={"a", "baseline"})
            verdicts_b = load_verdicts(verdicts_csv, batch_filter={"b", "candidate"})
            self.assertEqual(apply_verdicts([run_a], verdicts_a), 1)
            self.assertEqual(apply_verdicts([run_b], verdicts_b), 1)
            comparison = compare_batches(
                "Baseline",
                [run_a],
                "Candidate",
                [run_b],
                anonymize=True,
            )
            self.assertEqual(comparison.paired.improved, 1)
            html = render_html(comparison)

            self.assertIn("<svg", html)
            self.assertNotIn(secret_prompt, html)
            self.assertNotIn(secret_output, html)
            self.assertNotIn(str(root.resolve()), html)
            self.assertNotIn("task-01", html)


if __name__ == "__main__":
    unittest.main()
