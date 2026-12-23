"""Finding names in code, and the optional MCP tools about a project."""

import dataclasses
import json
import os
import tempfile
import unittest
from pathlib import Path

from click.testing import CliRunner

from youcisla_swarm import codesearch, memory
from youcisla_swarm.cli import cli
from youcisla_swarm.config import Config, MemoryConfig
from youcisla_swarm.context import repo_map
from youcisla_swarm.indexer import build_index, write_index
from youcisla_swarm.logging_db import current_project_id
from youcisla_swarm.mcp_server import McpServer
from youcisla_swarm.project_tools import NAMES

ROOT = Path(__file__).resolve().parent.parent
CART = '''"""Prices in the shopping cart."""
import helpers
from helpers import tax

LIMIT = 3


class Cart:
    @property
    def total(self):
        # total of everything
        return tax(self.items)

    def show(self):
        def line(item):
            return "total"

        return [line(i) for i in self.items], self.total


def total(x):
    return helpers.tax(x)
'''
APP = """// drawCat is great
import { drawCat } from "./cat";
export class View extends Base {
  constructor({ a, b } = {}) {
    super(a);
  }
  async render(x) {
    if (x) { drawCat("drawCat"); }
    fetchAll(x, {
      done() { return 1; }
    });
  }
}
export const drawAll = () => { drawCat(); };
"""


class _Project(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for name, text in {
            "cart.py": CART,
            "helpers.py": "def tax(items):\n    return 0\n",
            "other.py": "def tax_free(tax):\n    return tax + 1\n",
            "app.ts": APP,
            "main.go": "func Start(a int) {\n\tfor {\n\t}\n}\n\nfunc main() { Start(1) }\n",
            "lib.rs": "pub fn keep<'a>(x: &'a str) -> &'a str {\n    x\n}\n",
            "job.rb": "class Job\n  def run\n    1\n  end\nend\n",
            "broken.py": "def (:\n",
            ".env": "tax=1\n",
        }.items():
            (self.root / name).write_text(text, encoding="utf-8")

    def lines(self, name):
        return [(use.path, use.line) for use in codesearch.uses(self.root, name)]


class SearchTests(_Project):
    def test_definitions_by_name_and_by_class(self):
        both = codesearch.find(self.root, "total")
        self.assertEqual(
            [(d.name, d.kind) for d in both], [("total", "function"), ("Cart.total", "method")]
        )
        only = codesearch.find(self.root, "Cart.total()")
        self.assertEqual([(d.line, d.end) for d in only], [(10, 12)])

    def test_uses_follow_how_the_name_is_defined(self):
        # A function: imports and calls, not the parameter `tax` of another file.
        self.assertEqual(self.lines("tax"), [("cart.py", 3), ("cart.py", 12), ("cart.py", 22)])
        # A method is reached through a dot. Comments and strings do not count.
        self.assertEqual(self.lines("Cart.total"), [("cart.py", 18)])
        # A function inside a function is only visible there.
        self.assertEqual(self.lines("Cart.show.line"), [("cart.py", 18)])
        self.assertEqual(codesearch.uses(self.root, "Cart.total")[0].inside, "Cart.show")

    def test_other_languages(self):
        names = {
            name: [(d.name, d.line, d.end) for d in codesearch.definitions(self.root, Path(name))]
            for name in ("app.ts", "main.go", "lib.rs", "job.rb")
        }
        self.assertEqual(
            names["app.ts"][:3],
            [("View", 3, 13), ("View.constructor", 4, 6), ("View.render", 7, 12)],
        )
        self.assertNotIn("fetchAll", str(names["app.ts"]))
        self.assertEqual(names["main.go"], [("Start", 1, 4), ("main", 6, 6)])
        self.assertEqual(names["lib.rs"], [("keep", 1, 3)])
        self.assertEqual(names["job.rb"], [("Job", 1, 5), ("Job.run", 2, 4)])
        self.assertEqual(self.lines("drawCat"), [("app.ts", 2), ("app.ts", 8), ("app.ts", 14)])

    def test_answers_are_short_and_say_what_is_missing(self):
        self.assertIn("Similar names: tax", codesearch.find_text(self.root, "taxx"))
        text = codesearch.find_text(self.root, "Cart.show", source=True)
        self.assertIn("18          return [line(i)", text)
        many = "\n".join(f"total({n})" for n in range(500))
        (self.root / "many.py").write_text(f"from cart import total\n{many}\n", encoding="utf-8")
        cut = codesearch.uses_text(self.root, "total", max_tokens=200)
        self.assertLess(len(cut), 1000)
        self.assertRegex(cut, r"\(\d+ more uses not shown\)")

    def test_files_outside_or_hidden_are_refused(self):
        for file in ("../x.py", "/etc/passwd", ".env", "missing.py"):
            with self.assertRaises(codesearch.SearchRefused):
                codesearch.outline_text(self.root, file)
        with self.assertRaises(codesearch.SearchRefused):
            codesearch.find(self.root, "a b(")

    def test_commands(self):
        run = CliRunner().invoke
        path = ["--path", str(self.root)]
        self.assertIn("cart.py:21", run(cli, ["code", "find", "total", *path]).output)
        self.assertIn("in Cart.show", run(cli, ["code", "uses", "Cart.total", *path]).output)
        self.assertIn(
            "  4-6 function constructor", run(cli, ["code", "outline", "app.ts", *path]).output
        )
        self.assertNotEqual(run(cli, ["code", "outline", ".env", *path]).exit_code, 0)


class MapTests(_Project):
    def test_tests_and_common_words_count_less(self):
        (self.root / "test_cart.py").write_text("def test_cart_prices(): ...\n", encoding="utf-8")
        self.assertTrue(repo_map(self.root, "cart prices").startswith("cart.py"))
        self.assertTrue(repo_map(self.root, "test cart prices").startswith("test_cart.py"))

    def test_questions_about_this_repository(self):
        """Right file among the first five. Raise the floor after a gain, never lower it."""
        rows = (ROOT / "evals" / "retrieval" / "questions.jsonl").read_text(encoding="utf-8")
        hits = 0
        for row in map(json.loads, rows.splitlines()):
            found = repo_map(ROOT, row["query"], 3000).splitlines()[:5]
            hits += row["file"] in [line.split(":")[0] for line in found]
        self.assertGreaterEqual(hits, 15)


class ProjectToolTests(_Project):
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        index = self.root / "index.json"
        write_index(build_index(ROOT / "skills"), index)
        base = Config()
        self.cfg = dataclasses.replace(
            base,
            core=dataclasses.replace(base.core, index_path=str(index), mcp_project_tools=True),
            memory=MemoryConfig(enabled=True),
        )
        self.db = self.root / "log.db"

    def call(self, name, cfg=None, **arguments):
        server = McpServer(cfg or self.cfg, self.db)
        params = {"name": name, "arguments": arguments}
        return server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})

    def answer(self, name, **arguments):
        result = self.call(name, **arguments)["result"]
        self.assertFalse(result.get("isError"), result)
        return json.loads(result["content"][0]["text"])

    def test_off_by_default_and_listed_by_name(self):
        offered = {tool["name"] for tool in McpServer(Config(), self.db).tools()}
        self.assertEqual(len(offered), 10)
        self.assertFalse(offered & NAMES)
        self.assertIn("error", self.call("code_search", Config(), action="find", query="total"))
        core = dataclasses.replace(Config().core, mcp_tools=["code_search"])
        only = McpServer(dataclasses.replace(Config(), core=core), self.db).tools()
        self.assertEqual([tool["name"] for tool in only], ["code_search"])

    def test_answers(self):
        self.assertIn(
            "cart.py:21", self.answer("code_search", action="find", query="total")["answer"]
        )
        self.assertIn("cart.py", self.answer("code_search", action="map", query="cart")["answer"])
        refused = self.call("code_search", action="outline", query="../secret")["result"]
        self.assertTrue(refused["isError"])
        advice = self.answer(
            "task_advice", prompt="Delete the production database and migrate users"
        )
        self.assertEqual((advice["risk"], advice["strategy"]), ("high", "plan_execute"))

    def test_only_approved_notes_are_returned(self):
        project = current_project_id(None)
        note = memory.add(self.db, project, "Prices are stored in cents", source="review")
        self.assertEqual(self.answer("project_notes", prompt="how are prices stored")["notes"], [])
        memory.approve(self.db, note["id"])
        notes = self.answer("project_notes", prompt="how are prices stored")["notes"]
        self.assertEqual([n["text"] for n in notes], ["Prices are stored in cents"])


if __name__ == "__main__":
    unittest.main()
