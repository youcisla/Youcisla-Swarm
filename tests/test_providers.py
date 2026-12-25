"""Every way of reaching a model, checked against a local fake provider.

The server speaks the OpenAI, Anthropic and Ollama formats, so the real LiteLLM
request is asserted: address, credential, model name and cost.
"""

import dataclasses
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from click.testing import CliRunner

from youcisla_swarm import providers
from youcisla_swarm.cli import cli
from youcisla_swarm.config import Config
from youcisla_swarm.eval import estimate_run, run_eval
from youcisla_swarm.executor import _cost_status, complete
from youcisla_swarm.local_auth import config_fingerprint
from youcisla_swarm.model_catalog import DEFAULT_MODEL
from youcisla_swarm.providers import missing_credentials, provider_model, session_model

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "evals" / "behaviour" / "tasks.json"
DEEPSEEK_CLAUDE_CODE = {
    "ANTHROPIC_BASE_URL": "https://api.deepseek.com/anthropic",
    "ANTHROPIC_AUTH_TOKEN": "stub",
    "ANTHROPIC_MODEL": "deepseek-flash[1m]",
}


class _Server(BaseHTTPRequestHandler):
    seen: dict = {}  # noqa: RUF012
    stop_reason = "stop"

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen = {
            "path": self.path,
            "model": body["model"],
            "credential": self.headers.get("x-api-key")
            or (self.headers.get("Authorization") or "").removeprefix("Bearer "),
        }
        text = "" if self.stop_reason == "length" else "pong"
        if self.path.endswith("/v1/messages"):
            reply = {
                "id": "m",
                "type": "message",
                "role": "assistant",
                "model": "served-name",
                "content": [{"type": "text", "text": text}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 1000, "output_tokens": 1000},
            }
        elif self.path == "/api/chat":
            reply = {
                "model": "served-name",
                "message": {"role": "assistant", "content": text},
                "done": True,
                "prompt_eval_count": 1000,
                "eval_count": 1000,
            }
        else:
            message = {"role": "assistant", "content": text}
            reply = {
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": "served-name",
                "choices": [{"index": 0, "finish_reason": self.stop_reason, "message": message}],
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 1000,
                    "total_tokens": 2000,
                },
            }
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class ProviderMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Server)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _complete(self, model, env):
        env = {k: v.replace("BASE", self.base) for k, v in env.items()}
        env |= {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        with patch.dict(os.environ, env):
            return complete(
                [{"role": "user", "content": "ping"}], model=model, retries=0, timeout_seconds=20
            )

    def test_each_provider_gets_its_own_address_name_and_key(self):
        gateway = {"ANTHROPIC_BASE_URL": "BASE/anthropic", "ANTHROPIC_AUTH_TOKEN": "k"}
        openai = {"OPENAI_API_BASE": "BASE/v1", "OPENAI_API_KEY": "k"}
        messages, chat = "/anthropic/v1/messages", "/chat/completions"
        # model, environment, path, model name sent, credential, price known
        matrix = [
            ("claude-sonnet-5-5", gateway, messages, "claude-sonnet-5-5", "k", True),
            (
                "claude-3-7-sonnet-20250219",
                gateway,
                messages,
                "claude-3-7-sonnet-20250219",
                "k",
                None,
            ),
            ("anthropic/deepseek-chat[1m]", gateway, messages, "deepseek-chat", "k", None),
            ("some-gateway-model", gateway, messages, "some-gateway-model", "k", False),
            (
                "deepseek/deepseek-chat",
                {"DEEPSEEK_API_BASE": "BASE", "DEEPSEEK_API_KEY": "k"},
                chat,
                "deepseek-chat",
                "k",
                None,
            ),
            (
                "openrouter/vendor/new-model",
                {"OPENROUTER_API_BASE": "BASE", "OPENROUTER_API_KEY": "k"},
                chat,
                "vendor/new-model",
                "k",
                False,
            ),
            ("openai/self-hosted", openai, "/v1/chat/completions", "self-hosted", "k", False),
            (
                "lm_studio/local",
                {"LM_STUDIO_API_BASE": "BASE/v1"},
                "/v1/chat/completions",
                "local",
                None,
                True,
            ),
            ("ollama_chat/llama3", {"OLLAMA_API_BASE": "BASE"}, "/api/chat", "llama3", None, True),
        ]
        for model, env, path, sent, credential, priced in matrix:
            with self.subTest(model=model):
                text, tokens, cost, usage = self._complete(model, env)
                self.assertEqual((text, tokens), ("pong", 2000))
                self.assertEqual(_Server.seen["path"], path)
                self.assertEqual(_Server.seen["model"], sent)
                if credential:
                    self.assertEqual(_Server.seen["credential"], credential)
                # None: the price list is downloaded, so its content can change.
                if priced is not None:
                    self.assertEqual(usage["priced"], priced)
                    self.assertEqual(_cost_status(usage, cost), "reported" if priced else "unknown")

    def test_served_name_is_kept(self):
        env = {"OPENAI_API_BASE": "BASE/v1", "OPENAI_API_KEY": "k"}
        self.assertEqual(self._complete("openai/x", env)[3]["served_model"], "served-name")

    def test_given_price_is_used(self):
        env = {"OPENAI_API_BASE": "BASE/v1", "OPENAI_API_KEY": "k"}
        with patch.dict(providers.PRICES, {"openai/x": (1e-6, 2e-6)}):
            _, _, cost, usage = self._complete("openai/x", env)
        self.assertAlmostEqual(cost, 0.003)
        self.assertTrue(usage["priced"])

    def test_reply_cut_off_while_thinking_is_an_error(self):
        env = {"OPENAI_API_BASE": "BASE/v1", "OPENAI_API_KEY": "k"}
        with (
            patch.object(_Server, "stop_reason", "length"),
            self.assertRaisesRegex(RuntimeError, "executor_max_tokens"),
        ):
            self._complete("openai/x", env)


class ModelNameTests(unittest.TestCase):
    def test_name_without_a_provider_says_how_to_write_it(self):
        with self.assertRaisesRegex(ValueError, "deepseek/deepseek-flash"):
            provider_model("deepseek-flash")

    def test_claude_code_settings_choose_the_default(self):
        gateway = {"ANTHROPIC_BASE_URL": "https://gateway.example/anthropic"}
        cases = [
            ({}, DEFAULT_MODEL),
            ({"ANTHROPIC_BASE_URL": "https://api.anthropic.com"}, DEFAULT_MODEL),
            (DEEPSEEK_CLAUDE_CODE, "anthropic/deepseek-flash"),
            (gateway | {"ANTHROPIC_MODEL": "vendor/model"}, "anthropic/vendor/model"),
            (gateway | {"ANTHROPIC_DEFAULT_SONNET_MODEL": "glm-x"}, "anthropic/glm-x"),
            (gateway, DEFAULT_MODEL),
            (
                gateway | {"ANTHROPIC_MODEL": "opus", "ANTHROPIC_DEFAULT_OPUS_MODEL": "big[1m]"},
                "anthropic/big",
            ),
            ({"ANTHROPIC_MODEL": "opus"}, "claude-opus-5-5"),
            ({"ANTHROPIC_MODEL": "opusplan"}, DEFAULT_MODEL),
            ({"ANTHROPIC_MODEL": "claude-new-1"}, "anthropic/claude-new-1"),
            ({"CLAUDE_CODE_USE_BEDROCK": "1", "ANTHROPIC_MODEL": "eu.x"}, "bedrock/eu.x"),
            ({"CLAUDE_CODE_USE_VERTEX": "1", "ANTHROPIC_MODEL": "m@1"}, "vertex_ai/m@1"),
        ]
        for env, expected in cases:
            with self.subTest(env=env):
                self.assertEqual(session_model(DEFAULT_MODEL, env), expected)

    def test_a_configured_model_wins(self):
        self.assertEqual(
            session_model("deepseek/deepseek-v4-pro", DEEPSEEK_CLAUDE_CODE),
            "deepseek/deepseek-v4-pro",
        )

    def test_missing_credentials(self):
        self.assertEqual(missing_credentials("deepseek/deepseek-chat"), ["DEEPSEEK_API_KEY"])
        self.assertEqual(missing_credentials("ollama/llama3"), [])
        with patch.dict(os.environ, DEEPSEEK_CLAUDE_CODE):
            self.assertEqual(missing_credentials("anthropic/deepseek-flash"), [])


class ConfigTests(unittest.TestCase):
    def test_retired_built_in_default_is_upgraded(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "config.toml"
            path.write_text('[core]\ndefault_llm = "claude-3-7-sonnet-20250219"\n')
            self.assertEqual(Config.load(path).core.default_llm, DEFAULT_MODEL)

    def test_environment_model_is_neither_saved_nor_part_of_the_identity(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "config.toml"
            plain = config_fingerprint(Config.load(path))
            with patch.dict(os.environ, DEEPSEEK_CLAUDE_CODE):
                cfg = Config.load(path)
                self.assertEqual(cfg.core.default_llm, "anthropic/deepseek-flash")
                self.assertEqual(config_fingerprint(cfg), plain)
                cfg.save()
            self.assertEqual(Config.load(path).core.default_llm, DEFAULT_MODEL)


class EvalProviderTests(unittest.TestCase):
    def _run(self, model, cost, usage, **kwargs):
        def reply(messages, **_):
            return ("x", 2, cost, {"prompt_tokens": 1, "completion_tokens": 1} | usage)

        with TemporaryDirectory() as d, patch("youcisla_swarm.executor.complete", reply):
            base = Config()
            core = dataclasses.replace(base.core, index_path=str(Path(d) / "none.json"))
            return run_eval(
                TASKS,
                cfg=dataclasses.replace(base, core=core),
                model=model,
                write_artifact=False,
                skills_dir=ROOT / "skills",
                **kwargs,
            )

    def test_free_local_model_may_run_under_a_cap(self):
        result = self._run("ollama/llama3", 0.0, {"priced": True}, max_cost_usd=1.0)
        tasks = json.loads(Path(TASKS).read_text(encoding="utf-8"))
        self.assertEqual(len(result["tasks"]), len(tasks))

    def test_result_records_who_answered(self):
        with patch.dict(os.environ, DEEPSEEK_CLAUDE_CODE):
            result = self._run("claude-sonnet-5-5", 0.1, {"served_model": "deepseek-flash"})
        self.assertEqual(result["settings"]["endpoint"], "api.deepseek.com")
        self.assertEqual(result["tasks"][0]["with_skill"]["served_model"], "deepseek-flash")

    def test_estimate_uses_a_given_price(self):
        with patch.dict(providers.PRICES, {"openai/x": (1e-6, 1e-6)}):
            sized = estimate_run(TASKS, cfg=Config(), model="openai/x", skills_dir=ROOT / "skills")
        self.assertAlmostEqual(
            sized["cost_usd"], (sized["prompt_tokens"] + sized["output_tokens"]) / 1e6, places=4
        )


class InstallTests(unittest.TestCase):
    def test_old_packages_stop_a_study_before_any_call(self):
        with (
            patch("youcisla_swarm.providers.importlib.metadata.version", return_value="0.1.0"),
            patch("youcisla_swarm.executor.complete", side_effect=AssertionError("called")),
        ):
            result = CliRunner().invoke(
                cli, ["eval", "--tasks", str(TASKS), "--skills-dir", str(ROOT / "skills")]
            )
        self.assertEqual(result.exit_code, 6)
        self.assertIn("-m pip install -e", result.output)

    def test_missing_provider_key_does_not_fail_doctor(self):
        report = json.loads(CliRunner().invoke(cli, ["doctor", "--json"]).stdout)
        check = next(c for c in report["checks"] if c["name"] == "provider")
        self.assertEqual((check["status"], check["required"]), ("warn", False))
        self.assertIn("ANTHROPIC_API_KEY", check["detail"])


if __name__ == "__main__":
    unittest.main()
