"""T19/T20: every attempt is metered, costs carry provenance, budgets stop calls."""

import dataclasses
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from youcisla_swarm.config import Config
from youcisla_swarm.executor import (
    accounting_for,
    complete_chain,
    execute,
    summarize_calls,
)
from youcisla_swarm.logging_db import get_execution_accounting
from youcisla_swarm.models import CallRecord, ExecuteRequest, LoopRequest


def _fake_index():
    skill = type(
        "Skill",
        (),
        {
            "id": "generic-reasoning",
            "name": "Generic",
            "description": "generic",
            "location": "",
            "sha256": "",
            "estimated_token_cost": {"input": 1, "output": 1},
        },
    )()
    return type("Idx", (), {"skills": [skill], "skill_paths": {}})()


def _loop_cfg(tmp: str) -> Config:
    cfg = Config.load(Path(tmp) / "missing.toml")
    return dataclasses.replace(
        cfg,
        core=dataclasses.replace(cfg.core, spill_enabled=False, policy_mode="off"),
    )


class CallMeterTests(unittest.TestCase):
    def test_failed_fallback_is_recorded_once_per_attempt(self):
        calls: list[CallRecord] = []

        def fake(messages, *, model, **kwargs):
            if model == "primary-model":
                raise ValueError("boom")
            return ("ok", 10, 0.5, {"prompt_tokens": 6, "completion_tokens": 4})

        with patch("youcisla_swarm.executor.complete", side_effect=fake):
            text, _tokens, _cost, used, _attempts, _usage = complete_chain(
                [{"role": "user", "content": "hi"}],
                models=["primary-model", "fallback-model"],
                calls=calls,
            )
        self.assertEqual(text, "ok")
        self.assertEqual(used, "fallback-model")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0].role, "primary")
        self.assertEqual(calls[0].status, "error")
        self.assertEqual(calls[1].role, "fallback")
        self.assertEqual(calls[1].status, "ok")
        self.assertEqual(calls[1].prompt_tokens, 6)
        self.assertEqual(calls[1].completion_tokens, 4)
        self.assertEqual(calls[1].cost_status, "reported")

    def test_missing_usage_is_not_reported_and_not_free(self):
        calls: list[CallRecord] = []
        with patch("youcisla_swarm.executor.complete", return_value=("ok", 10, 0.005)):
            complete_chain([{"role": "user", "content": "hi"}], models=["m"], calls=calls)
        # A cost without usage is a price-derived estimate, never "reported".
        self.assertEqual(calls[0].cost_status, "estimated")
        total, status = accounting_for(calls, 0.0, {})
        self.assertAlmostEqual(total, 0.005)
        self.assertEqual(status, "estimated")

    def test_no_usage_and_no_cost_is_unknown(self):
        calls: list[CallRecord] = []
        with patch("youcisla_swarm.executor.complete", return_value=("ok", 0, 0.0)):
            complete_chain([{"role": "user", "content": "hi"}], models=["m"], calls=calls)
        self.assertEqual(calls[0].cost_status, "unknown")
        total, status = accounting_for(calls, 0.0, {})
        self.assertEqual(total, 0.0)
        self.assertEqual(status, "unknown")

    def test_aggregate_stays_conservative_across_provenance(self):
        reported = CallRecord(cost_usd=0.2, cost_status="reported")
        unknown = CallRecord(cost_usd=0.0, cost_status="unknown")
        self.assertEqual(summarize_calls([reported])["cost_status"], "reported")
        self.assertEqual(summarize_calls([reported, unknown])["cost_status"], "unknown")
        self.assertAlmostEqual(summarize_calls([reported, unknown])["cost_usd"], 0.2)


class ExecuteAccountingTests(unittest.TestCase):
    def test_success_persists_cost_status_and_call_records(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            with patch(
                "youcisla_swarm.executor.complete",
                return_value=(
                    "answer",
                    10,
                    0.25,
                    {"prompt_tokens": 6, "completion_tokens": 4},
                ),
            ):
                resp = execute(
                    ExecuteRequest(skill_id="generic-reasoning", prompt="hi"),
                    model="test-model",
                    skill_paths={},
                    db_path=db,
                )
            self.assertTrue(resp.success)
            self.assertEqual(resp.cost_status, "reported")
            self.assertAlmostEqual(resp.cost_usd, 0.25)

            conn = sqlite3.connect(db)
            try:
                row = conn.execute("SELECT id, cost_status, calls_json FROM executions").fetchone()
            finally:
                conn.close()
            self.assertEqual(row[1], "reported")
            accounting = get_execution_accounting(db, row[0])
            self.assertEqual(accounting["cost_status"], "reported")
            self.assertEqual(len(accounting["calls"]), 1)
            self.assertEqual(accounting["calls"][0]["prompt_tokens"], 6)
            self.assertEqual(accounting["calls"][0]["status"], "ok")

    def test_missing_usage_is_estimated_not_reported(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            with patch("youcisla_swarm.executor.complete", return_value=("answer", 10, 0.005)):
                resp = execute(
                    ExecuteRequest(skill_id="generic-reasoning", prompt="hi"),
                    model="test-model",
                    skill_paths={},
                    db_path=db,
                )
            self.assertEqual(resp.cost_status, "estimated")
            self.assertAlmostEqual(resp.cost_usd, 0.005)

    def test_per_call_budget_blocks_before_dispatch(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            with patch("youcisla_swarm.executor.complete") as complete:
                resp = execute(
                    ExecuteRequest(skill_id="generic-reasoning", prompt="hi"),
                    model="test-model",
                    skill_paths={},
                    db_path=db,
                    max_tokens=50,
                    options={"per_call_token_budget": 1},
                )
            complete.assert_not_called()
            self.assertEqual(resp.failure_kind, "budget")
            self.assertEqual(resp.tokens_used, 0)
            self.assertEqual(resp.cost_status, "unknown")
            conn = sqlite3.connect(db)
            try:
                row = conn.execute("SELECT failure_kind, cost_status FROM executions").fetchone()
            finally:
                conn.close()
            self.assertEqual(row, ("budget", "unknown"))


class PersistContentTests(unittest.TestCase):
    def test_opt_out_stores_metadata_only_and_no_spill(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            spill = Path(d) / "spill"
            with patch(
                "youcisla_swarm.executor.complete",
                return_value=(
                    "0123456789",
                    10,
                    0.1,
                    {"prompt_tokens": 6, "completion_tokens": 4},
                ),
            ):
                resp = execute(
                    ExecuteRequest(skill_id="generic-reasoning", prompt="secret"),
                    model="test-model",
                    skill_paths={},
                    db_path=db,
                    options={
                        "persist_content": False,
                        "spill_enabled": True,
                        "spill_root": str(spill),
                        "output_preview_chars": 5,
                    },
                )
            self.assertTrue(resp.success)
            self.assertEqual(resp.output, "01234")
            self.assertIsNone(resp.output_ref)
            self.assertFalse(resp.full_output_available)
            self.assertFalse(spill.exists())
            conn = sqlite3.connect(db)
            try:
                row = conn.execute("SELECT prompt, output, output_ref FROM executions").fetchone()
            finally:
                conn.close()
            self.assertEqual(row, ("", "", None))


class LoopAccountingTests(unittest.TestCase):
    def test_loop_persists_actual_cost_and_model(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            cfg = _loop_cfg(d)
            with (
                patch("youcisla_swarm.loop.load_index") as get_index,
                patch("youcisla_swarm.loop._pick_skill") as pick,
                patch(
                    "youcisla_swarm.loop.complete_chain",
                    return_value=("answer", 5, 0.001, "used-model", 1, {}),
                ),
                patch("youcisla_swarm.logging_db.create_loop_session", return_value=1),
                patch("youcisla_swarm.logging_db.claim_loop_session", return_value=True),
                patch("youcisla_swarm.logging_db.start_attempt", return_value=None),
            ):
                get_index.return_value = _fake_index()
                pick.return_value = ("generic-reasoning", [], None)
                from youcisla_swarm.loop import run_loop

                resp = run_loop(LoopRequest(prompt="hi"), cfg=cfg, db_path=db)
            self.assertTrue(resp.success)
            self.assertEqual(resp.model, "used-model")
            self.assertAlmostEqual(resp.cost_usd, 0.001)
            self.assertEqual(resp.cost_status, "estimated")
            conn = sqlite3.connect(db)
            try:
                row = conn.execute("SELECT cost_usd, model, cost_status FROM executions").fetchone()
            finally:
                conn.close()
            self.assertAlmostEqual(row[0], 0.001)
            self.assertEqual(row[1], "used-model")
            self.assertEqual(row[2], "estimated")


class RerankAccountingTests(unittest.TestCase):
    def test_rerank_is_recorded_even_when_its_answer_is_unusable(self):
        import types

        from youcisla_swarm.config import PlannerConfig
        from youcisla_swarm.indexer import build_index
        from youcisla_swarm.planner import rank_skills

        response = types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=types.SimpleNamespace(content="not json"))],
            usage=types.SimpleNamespace(prompt_tokens=11, completion_tokens=3),
            model="openai/stub",
        )
        stub = types.SimpleNamespace(
            completion=lambda **_: response, completion_cost=lambda **_: 0.02
        )
        calls: list = []
        index = build_index(Path(__file__).resolve().parent.parent / "skills")
        with patch.dict("sys.modules", {"litellm": stub}):
            ranked = rank_skills(
                "design a REST api endpoint",
                index,
                PlannerConfig(rerank_enabled=True),
                rerank_model="openai/stub",
                calls=calls,
            )
        self.assertTrue(ranked)
        self.assertEqual(
            [(c.role, c.cost_usd, c.prompt_tokens) for c in calls], [("rerank", 0.02, 11)]
        )

    def test_rerank_adds_to_the_execution_total(self):
        from youcisla_swarm.executor import accounting_for
        from youcisla_swarm.models import CallRecord

        rerank = CallRecord(role="rerank", cost_usd=0.02, cost_status="reported")
        primary = CallRecord(cost_usd=0.10, cost_status="reported")
        usage = {"prompt_tokens": 1}
        self.assertAlmostEqual(accounting_for([rerank, primary], 0.10, usage)[0], 0.12)
        self.assertAlmostEqual(accounting_for([rerank], 0.10, usage)[0], 0.12)


if __name__ == "__main__":
    unittest.main()
