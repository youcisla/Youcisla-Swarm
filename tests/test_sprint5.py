"""Sprint 5 tests: context budget, retrieval, cache/compression, tool exposure."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from agent_foundry import cache_policy as CP
from agent_foundry import context_budget as CB
from agent_foundry import retrieval as RET
from agent_foundry import tool_exposure as TE


class ContextBudgetTests(unittest.TestCase):
    def test_measure_tokens_labels_unicode_and_custom(self):
        text = "hello world"
        approx = CB.measure_tokens(text, allow_tiktoken=False)
        self.assertEqual(approx.tokens, (len(text.encode("utf-8")) + 3) // 4)
        self.assertEqual(approx.method, "bytes/4 (APPROXIMATE)")
        unicode_measure = CB.measure_tokens("é😀" * 10, allow_tiktoken=False)
        self.assertEqual(
            unicode_measure.tokens,
            (len(("é😀" * 10).encode("utf-8")) + 3) // 4,
        )
        self.assertEqual(CB.measure_tokens("", allow_tiktoken=False).tokens, 0)
        custom = CB.measure_tokens("one two three", tokenizer=lambda value: value.split())
        self.assertEqual(custom.tokens, 3)
        self.assertEqual(custom.method, "custom (APPROXIMATE)")
        auto = CB.measure_tokens(text)
        self.assertIn(auto.method, {"bytes/4 (APPROXIMATE)", CB.TIKTOKEN_METHOD})

    def test_components_dedup_provenance_and_lazy_disclosure(self):
        kinds = [
            ("host", "host_metadata", "host metadata"),
            ("skill", "skill_body", "skill body"),
            ("mcp", "mcp_schema", "tool schema"),
            ("sys", "system_instructions", "critical policy"),
            ("proj", "project_instructions", "project rules"),
            ("mem", "memory", "remembered fact"),
            ("out", "tool_output", "tool output text"),
            ("calls", "additional_calls", "one extra call summary"),
        ]
        items = [
            CB.ContextItem(id, kind, content, provenance=(f"src-{id}",))
            for id, kind, content in kinds
        ]
        plan = CB.plan_context(items, budget_tokens=10_000, allow_tiktoken=False)
        self.assertEqual(plan.status, "ok")
        self.assertFalse(plan.blocked)
        self.assertEqual(len(plan.selected), len(kinds))
        self.assertEqual(set(plan.component_tokens), {kind for _, kind, _ in kinds})
        self.assertEqual(plan.original_component_tokens["memory"], plan.component_tokens["memory"])
        self.assertEqual(plan.used_tokens, sum(item.tokens for item in plan.selected))
        self.assertLessEqual(plan.used_tokens, plan.budget_tokens)
        self.assertEqual(plan.remaining_tokens, plan.budget_tokens - plan.used_tokens)

        duplicate = CB.plan_context(
            [
                CB.ContextItem(
                    "a", "system_instructions", "same", provenance=("one",), critical=True
                ),
                CB.ContextItem("b", "memory", "same", provenance=("two",)),
            ],
            budget_tokens=100,
            allow_tiktoken=False,
        )
        self.assertEqual(len(duplicate.selected), 1)
        selected = duplicate.selected[0]
        self.assertEqual(selected.merged_ids, ("a", "b"))
        self.assertEqual(selected.provenance, ("one", "two"))
        self.assertEqual(len(duplicate.duplicates), 1)
        self.assertEqual(duplicate.duplicates[0].duplicate_of, "a")
        self.assertIn("DUPLICATES_DEDUPED:1", duplicate.diagnostics)

        lazy = CB.plan_context(
            [
                CB.ContextItem(
                    "big",
                    "tool_output",
                    "x" * 20_000,
                    provenance=("spill",),
                    source_ref="spill://big",
                ),
                CB.ContextItem("lazy-flag", "skill_body", "small", lazy=True),
            ],
            budget_tokens=100,
            allow_tiktoken=False,
            lazy_threshold_tokens=500,
        )
        self.assertEqual(lazy.selected, ())
        references = {item.reference for item in lazy.lazy_references}
        self.assertEqual(references, {"spill://big", "context://" + CB._digest("small")[:16]})
        big = next(item for item in lazy.lazy_references if item.id == "big")
        self.assertGreater(big.original_tokens, 100)
        self.assertEqual(big.provenance, ("spill",))

    def test_critical_preserved_and_budget_exhaustion_fails_closed(self):
        partial = CB.plan_context(
            [
                CB.ContextItem("fat", "additional_calls", "a" * 4000),
                CB.ContextItem("crit", "system_instructions", "policy" * 10, critical=True),
            ],
            budget_tokens=20,
            allow_tiktoken=False,
        )
        self.assertEqual(partial.status, "ok")
        self.assertEqual([item.id for item in partial.selected], ["crit"])
        self.assertIn("BUDGET_TRIM:fat", partial.diagnostics)
        self.assertIn("PARTIAL_CONTEXT", partial.diagnostics)
        self.assertLessEqual(partial.used_tokens, partial.budget_tokens)

        blocked = CB.plan_context(
            [
                CB.ContextItem("crit1", "system_instructions", "a" * 100, critical=True),
                CB.ContextItem("crit2", "project_instructions", "b" * 100, critical=True),
            ],
            budget_tokens=5,
            allow_tiktoken=False,
        )
        self.assertEqual(blocked.status, "budget_exhausted")
        self.assertTrue(blocked.blocked)
        self.assertEqual(blocked.selected, ())
        self.assertEqual(blocked.used_tokens, 0)
        self.assertIn("BUDGET_EXHAUSTED_CRITICAL", blocked.diagnostics)
        self.assertGreater(blocked.original_component_tokens["system_instructions"], 0)

        zero = CB.plan_context(
            [CB.ContextItem("x", "memory", "something")],
            budget_tokens=0,
            allow_tiktoken=False,
        )
        self.assertEqual(zero.status, "ok")
        self.assertEqual(zero.selected, ())
        self.assertIn("BUDGET_TRIM:x", zero.diagnostics)

        with self.assertRaises(ValueError):
            CB.ContextItem("x", "unknown", "value")
        with self.assertRaises(ValueError):
            CB.plan_context([CB.ContextItem("x", "memory", "a")], budget_tokens=-1)

    def test_bound_output_unicode_pointer_and_serialization(self):
        text = "é😀" * 200
        bounded = CB.bound_output(
            text, max_tokens=25, reference="spill://unicode", allow_tiktoken=False
        )
        self.assertTrue(bounded.truncated)
        self.assertFalse(bounded.complete)
        self.assertEqual(bounded.reference, "spill://unicode")
        self.assertLessEqual(bounded.returned_tokens, 25)
        self.assertIn("spill://unicode", bounded.text)
        self.assertGreater(bounded.original_tokens, bounded.returned_tokens)
        fits = CB.bound_output("short", max_tokens=100, allow_tiktoken=False)
        self.assertTrue(fits.complete)
        self.assertEqual(fits.text, "short")
        empty = CB.bound_output("longer text", max_tokens=0, allow_tiktoken=False)
        self.assertEqual(empty.text, "")
        self.assertEqual(empty.returned_tokens, 0)
        self.assertTrue(empty.truncated)
        tiny = CB.bound_output(
            "abcdefghij",
            max_tokens=2,
            reference="spill://" + "x" * 100,
            allow_tiktoken=False,
        )
        self.assertTrue(tiny.truncated)
        self.assertIn("…", tiny.text)
        self.assertLessEqual(tiny.returned_tokens, 2)
        self.assertEqual(tiny.retention_status, "not_requested")
        partial_plan = CB.plan_context(
            [
                CB.ContextItem("crit", "system_instructions", "rule" * 5, critical=True),
                CB.ContextItem("lazy", "tool_output", "x" * 8000),
            ],
            budget_tokens=100,
            allow_tiktoken=False,
            lazy_threshold_tokens=10,
        )
        self.assertEqual(
            partial_plan.used_tokens,
            sum(partial_plan.component_tokens.values()) + partial_plan.lazy_tokens_reserved,
        )
        plan = CB.plan_context(
            [CB.ContextItem("x", "memory", "hello")], budget_tokens=100, allow_tiktoken=False
        )
        serialized = plan.to_dict()
        self.assertEqual(serialized["status"], "ok")
        self.assertEqual(serialized["selected"][0]["id"], "x")


class ContextRetentionTests(unittest.TestCase):
    def test_spill_reference_store_recovers_and_refuses_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            store = CB.SpillReferenceStore(d, session_id="s5")
            original = "recoverable body " * 100
            bounded = CB.bound_output(
                original,
                max_tokens=20,
                reference="spill://s5-body",
                allow_tiktoken=False,
                reference_store=store,
            )
            self.assertTrue(bounded.retained)
            self.assertEqual(bounded.retention_status, "retained")
            self.assertEqual(store.get("spill://s5-body"), original)

            plan = CB.plan_context(
                [CB.ContextItem("big", "tool_output", original)],
                budget_tokens=100,
                allow_tiktoken=False,
                lazy_threshold_tokens=10,
                reference_store=store,
            )
            self.assertEqual(len(plan.lazy_references), 1)
            self.assertTrue(plan.lazy_references[0].retained)
            self.assertEqual(store.get(plan.lazy_references[0].reference), original)
            self.assertFalse(
                any(code.startswith("REFERENCE_NOT_RETAINED") for code in plan.diagnostics)
            )

            secret = "sk-ant-SYNTHETIC_SECRET_VALUE_1234567890"
            refused = CB.bound_output(
                secret * 20,
                max_tokens=10,
                reference="spill://secret",
                allow_tiktoken=False,
                reference_store=store,
            )
            self.assertFalse(refused.retained)
            self.assertEqual(refused.retention_status, "refused_secret")
            self.assertIsNone(store.get("spill://secret"))
            secret_plan = CB.plan_context(
                [CB.ContextItem("sec", "tool_output", secret * 20)],
                budget_tokens=100,
                allow_tiktoken=False,
                lazy_threshold_tokens=1,
                reference_store=store,
            )
            self.assertFalse(secret_plan.lazy_references[0].retained)
            self.assertIn("RETENTION_REFUSED_SECRET:sec", secret_plan.diagnostics)


class RetrievalTests(unittest.TestCase):
    def _repo(self, root: Path) -> None:
        (root / "src").mkdir(parents=True)
        (root / "src" / "app.py").write_text(
            "import os\n\ndef alpha():\n    pass\n\nclass Beta:\n    pass\n", encoding="utf-8"
        )
        (root / "web").mkdir()
        (root / "web" / "script.js").write_text(
            "export function run() {}\nclass View {}\n", encoding="utf-8"
        )
        (root / "README.md").write_text("# Title\n\nbody\n", encoding="utf-8")
        (root / "notes.xyz").write_text("unknown language\n", encoding="utf-8")
        (root / "Docs" / "Research").mkdir(parents=True)
        (root / "Docs" / "Research" / "secret.md").write_text(
            "# Secret\nNEEDLE_PRIVATE\n", encoding="utf-8"
        )
        (root / "Plans").mkdir()
        (root / "Plans" / "CaseSecret.md").write_text("NEEDLE_PLAN\n", encoding="utf-8")
        (root / "late-binary.dat").write_bytes(b"ok" * 5000 + b"\x00binary")
        (root / "node_modules").mkdir()
        (root / "node_modules" / "dep.js").write_text("function dep() {}\n", encoding="utf-8")

    def test_scan_repo_map_language_coverage_and_budget(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._repo(root)
            files = RET.scan_repository(root)
            paths = [item.path for item in files]
            self.assertEqual(paths, sorted(paths))
            for path in paths:
                self.assertNotIn("research", path.lower())
                self.assertNotIn("plans/", path.lower())
                self.assertNotIn("node_modules", path)
                self.assertNotIn("late-binary.dat", path)
            by_path = {item.path: item for item in files}
            py_symbols = [(sym.name, sym.kind, sym.line) for sym in by_path["src/app.py"].symbols]
            self.assertEqual(py_symbols, [("alpha", "def", 3), ("Beta", "class", 6)])
            js_symbols = [sym.name for sym in by_path["web/script.js"].symbols]
            self.assertEqual(js_symbols, ["run", "View"])
            self.assertEqual(by_path["README.md"].symbols[0].name, "Title")
            self.assertIsNone(by_path["notes.xyz"].language)
            self.assertEqual(by_path["notes.xyz"].symbols, ())

            repo_map = RET.build_repo_map(root, max_tokens=500, allow_tiktoken=False)
            self.assertFalse(repo_map.truncated)
            self.assertIn("src/app.py (Python): alpha(3), Beta(6)", repo_map.rendered)
            self.assertIn(
                "notes.xyz (unknown): symbols unavailable; use text search", repo_map.rendered
            )
            self.assertEqual(repo_map.language_coverage["unknown"], 1)
            self.assertLessEqual(repo_map.tokens, 500)
            self.assertEqual(RET.validate_repo_map(repo_map, root), ())

            small = RET.build_repo_map(root, max_tokens=30, allow_tiktoken=False)
            self.assertTrue(small.truncated)
            self.assertLessEqual(small.tokens, 30)
            tiny = RET.build_repo_map(root, max_tokens=0, allow_tiktoken=False)
            self.assertTrue(tiny.truncated)
            self.assertEqual(tiny.rendered, "")
            self.assertIn("BUDGET_EXHAUSTED_HEADER", tiny.diagnostics)
            capped = RET.build_repo_map(root, max_tokens=500, max_files=2, allow_tiktoken=False)
            self.assertIn("FILE_LIMIT_REACHED", capped.diagnostics)
            self.assertTrue(capped.truncated)
            exact = RET.build_repo_map(
                root, max_tokens=500, max_files=len(files), allow_tiktoken=False
            )
            self.assertNotIn("FILE_LIMIT_REACHED", exact.diagnostics)
            self.assertEqual(len(exact.files), len(files))
            self.assertEqual(RET.scan_repository(root, max_files=0), ())
            with self.assertRaises(ValueError):
                RET.build_repo_map(root, max_tokens=10, max_files=-1)

    def test_validate_reference_staleness_escape_and_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._repo(root)
            repo_map = RET.build_repo_map(root, max_tokens=500, allow_tiktoken=False)
            (root / "src" / "app.py").write_text("def changed():\n    pass\n", encoding="utf-8")
            self.assertIn("STALE_FILE:src/app.py", RET.validate_repo_map(repo_map, root))
            fresh = RET.build_repo_map(root, max_tokens=500, allow_tiktoken=False)
            (root / "src" / "app.py").unlink()
            self.assertIn("MISSING_PATH:src/app.py", RET.validate_repo_map(fresh, root))

            tampered = RET.RepoMap(
                root=repo_map.root,
                files=(
                    RET.RepoFile("../outside.py", "Python", 1, 1, "0" * 64, ()),
                    RET.RepoFile("/etc/passwd", "Python", 1, 1, "0" * 64, ()),
                    RET.RepoFile("Docs/Research/secret.md", "Markdown", 1, 1, "0" * 64, ()),
                ),
                rendered="",
                tokens=0,
                token_method="bytes/4 (APPROXIMATE)",
                truncated=False,
                diagnostics=(),
                language_coverage={},
            )
            codes = RET.validate_repo_map(tampered, root)
            self.assertEqual(
                codes,
                (
                    "EXCLUDED_PATH:Docs/Research/secret.md",
                    "PATH_ESCAPE:../outside.py",
                    "PATH_ESCAPE:/etc/passwd",
                ),
            )

            outside = Path(d).parent / f"af-sprint5-outside-{os.getpid()}.py"
            link = root / "link.py"
            try:
                outside.write_text("secret\n", encoding="utf-8")
                os.symlink(outside, link)
            except OSError:
                outside.unlink(missing_ok=True)
                self.skipTest("symlink creation unavailable")
            try:
                links = [item.path for item in RET.scan_repository(root)]
                self.assertNotIn("link.py", links)
                linked_map = RET.RepoMap(
                    root=repo_map.root,
                    files=(RET.RepoFile("link.py", "Python", 7, 0, "0" * 64, ()),),
                    rendered="",
                    tokens=0,
                    token_method="bytes/4 (APPROXIMATE)",
                    truncated=False,
                    diagnostics=(),
                    language_coverage={},
                )
                self.assertIn("PATH_ESCAPE:link.py", RET.validate_repo_map(linked_map, root))
            finally:
                outside.unlink(missing_ok=True)

    def test_text_search_fallback_bounds_and_native_preference(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._repo(root)
            result = RET.search_text(root, "alpha", allow_tiktoken=False)
            self.assertEqual(len(result.hits), 1)
            self.assertEqual(result.hits[0].path, "src/app.py")
            self.assertLessEqual(result.tokens, 1000)
            private = RET.search_text(root, "NEEDLE_PRIVATE", allow_tiktoken=False)
            self.assertEqual(private.hits, ())
            self.assertIn("NO_MATCHES", private.diagnostics)
            empty = RET.search_text(root, "", allow_tiktoken=False)
            self.assertIn("EMPTY_QUERY", empty.diagnostics)
            (root / "src" / "many.py").write_text(
                "\n".join(f"match {index}" for index in range(5)) + "\n", encoding="utf-8"
            )
            limited = RET.search_text(root, "match", max_results=2, allow_tiktoken=False)
            self.assertEqual(len(limited.hits), 2)
            self.assertTrue(limited.truncated)
            self.assertIn("MAX_RESULTS_REACHED", limited.diagnostics)
            token_limited = RET.search_text(
                root, "match", max_results=10, max_tokens=3, allow_tiktoken=False
            )
            self.assertTrue(token_limited.truncated)
            self.assertIn("BUDGET_TRIM", token_limited.diagnostics)
            self.assertEqual(token_limited.hits, ())
            self.assertLessEqual(token_limited.tokens, 3)
            file_capped = RET.search_text(root, "alpha", max_files=1, allow_tiktoken=False)
            self.assertEqual(file_capped.hits, ())
            self.assertIn("FILE_LIMIT_REACHED", file_capped.diagnostics)
            self.assertIn("NO_MATCHES", file_capped.diagnostics)

            both = RET.select_retrieval_backend(native_search=True, native_symbols=True)
            self.assertEqual(both["backend"], "native_symbols")
            search_only = RET.select_retrieval_backend(native_search=True)
            self.assertEqual(search_only["backend"], "native_search")
            fallback = RET.select_retrieval_backend(lsp_available=True)
            self.assertEqual(fallback["backend"], "repo_map+text_search")
            self.assertFalse(fallback["lsp_required"])
            self.assertFalse(fallback["native_preferred"])
            self.assertIn("OPTIONAL_LSP_NOT_REQUIRED", fallback["diagnostics"])


class CachePolicyTests(unittest.TestCase):
    def test_key_sensitivity_and_invalidation(self):
        base = CP.make_cache_key(
            project_scope="p1",
            trust_scope="trusted",
            model="m1",
            config={"b": 2, "a": 1},
            content="same",
        )
        reordered = CP.make_cache_key(
            project_scope="p1",
            trust_scope="trusted",
            model="m1",
            config={"a": 1, "b": 2},
            content="same",
        )
        self.assertEqual(base, reordered)
        self.assertNotEqual(CP.canonical_digest({"x": (1, 2)}), CP.canonical_digest({"x": [1, 2]}))
        for kwargs in (
            {"project_scope": "p2"},
            {"trust_scope": "untrusted"},
            {"model": "m2"},
            {"config": {"a": 1, "b": 3}},
            {"content": "changed"},
        ):
            fields = {
                "project_scope": "p1",
                "trust_scope": "trusted",
                "model": "m1",
                "config": {"a": 1, "b": 2},
                "content": "same",
            }
            fields.update(kwargs)
            self.assertNotEqual(base, CP.make_cache_key(**fields))
        with self.assertRaises(ValueError):
            CP.CacheKey("", "trusted", "m", "c", "d")

    def test_scoped_cache_isolation_eviction_and_change_invalidation(self):
        cache = CP.ScopedCache(max_entries=2)
        key_a = CP.make_cache_key(
            project_scope="p1", trust_scope="trusted", model="m", config={}, content="a"
        )
        key_b = CP.make_cache_key(
            project_scope="p1", trust_scope="trusted", model="m", config={}, content="b"
        )
        key_other = CP.make_cache_key(
            project_scope="p2", trust_scope="trusted", model="m", config={}, content="a"
        )
        key_untrusted = CP.make_cache_key(
            project_scope="p1", trust_scope="untrusted", model="m", config={}, content="a"
        )
        cache.put(key_a, {"value": [1]})
        self.assertEqual(cache.get(key_a), {"value": [1]})
        self.assertIsNone(cache.get(key_other))
        self.assertIsNone(cache.get(key_untrusted))
        retrieved = cache.get(key_a)
        retrieved["value"].append(2)
        self.assertEqual(cache.get(key_a), {"value": [1]})
        cache.put(key_b, {"value": 2})
        cache.put(
            CP.make_cache_key(
                project_scope="p1", trust_scope="trusted", model="m", config={}, content="c"
            ),
            {"value": 3},
        )
        stats = cache.stats()
        self.assertEqual(stats.entries, 2)
        self.assertGreaterEqual(stats.evictions, 1)
        self.assertIsNone(cache.get(key_a))

        cache.put(key_a, {"value": "old"})
        self.assertIsNone(cache.get(key_a, current_content_digest="different"))
        self.assertGreaterEqual(cache.stats().invalidations, 1)
        cache.put(key_a, {"value": "v"})
        self.assertTrue(cache.invalidate(key_a, current_content_digest="new-digest"))
        self.assertIsNone(cache.get(key_a))
        with self.assertRaises(ValueError):
            cache.put(key_a, "x", current_content_digest="mismatch")

        scope_cache = CP.ScopedCache(max_entries=4)
        scope_cache.put(key_a, 1)
        scope_cache.put(key_other, 2)
        scope_cache.put(key_untrusted, 3)
        self.assertEqual(scope_cache.clear_scope(project_scope="p1", trust_scope="trusted"), 1)
        self.assertEqual(scope_cache.clear_scope(project_scope="p1"), 1)
        self.assertEqual(scope_cache.get(key_other), 2)
        rollover = CP.ScopedCache(max_entries=4)
        old_key = CP.make_cache_key(
            project_scope="p1",
            trust_scope="trusted",
            model="old-model",
            config={"v": 1},
            content="same",
        )
        rollover.put(old_key, 1)
        self.assertEqual(
            rollover.invalidate_matching(
                project_scope="p1", trust_scope="trusted", model="old-model"
            ),
            1,
        )
        self.assertIsNone(rollover.get(old_key))
        self.assertEqual(rollover.stats().invalidations, 1)
        zero = CP.ScopedCache(max_entries=0)
        zero.put(key_a, 1)
        self.assertIsNone(zero.get(key_a))
        with self.assertRaises(ValueError):
            CP.ScopedCache(max_entries=-1)

    def test_summary_truncation_gzip_and_comparison(self):
        text = "é" * 2000
        summary = CP.summarize_on_demand(text, max_tokens=30, allow_tiktoken=False)
        self.assertTrue(summary.truncated)
        self.assertLessEqual(summary.tokens, 30)
        self.assertIn("summary omitted", summary.text)
        fits = CP.summarize_on_demand("short", max_tokens=10, allow_tiktoken=False)
        self.assertFalse(fits.truncated)
        self.assertEqual(fits.text, "short")
        empty = CP.summarize_on_demand("long text", max_tokens=0, allow_tiktoken=False)
        self.assertEqual(empty.text, "")
        self.assertEqual(empty.omitted_chars, len("long text"))
        tiny_summary = CP.summarize_on_demand(text, max_tokens=1, allow_tiktoken=False)
        self.assertIn("…", tiny_summary.text)
        self.assertLessEqual(tiny_summary.tokens, 1)
        self.assertGreater(tiny_summary.omitted_chars, 0)
        self.assertEqual(
            CP.summarize_on_demand(text, max_tokens=30, allow_tiktoken=False).omitted_chars,
            len(text)
            - len(CP.summarize_on_demand(text, max_tokens=30, allow_tiktoken=False).text)
            + len("\n...[summary omitted]"),
        )

        first = CP.gzip_compress(text)
        second = CP.gzip_compress(text)
        self.assertEqual(first.data, second.data)
        self.assertEqual(first.sha256, second.sha256)
        self.assertEqual(CP.gzip_decompress(first), text)
        self.assertLess(first.compressed_bytes, first.original_bytes)

        report = CP.compare_context_strategies(
            text, max_tokens=40, reference="spill://r", allow_tiktoken=False
        )
        self.assertFalse(report["retention"]["persisted"])
        self.assertEqual(report["original"]["sha256"], CP.text_digest(text))
        self.assertLessEqual(report["on_demand_summary"]["tokens"], 40)
        self.assertLessEqual(report["truncate_with_pointer"]["tokens"], 40)
        self.assertEqual(report["truncate_with_pointer"]["reference"], "spill://r")
        self.assertTrue(report["optional_gzip"]["lossless_roundtrip"])
        with tempfile.TemporaryDirectory() as d:
            store = CB.SpillReferenceStore(d, session_id="cache")
            retained = CP.compare_context_strategies(
                text,
                max_tokens=40,
                reference="spill://cache-body",
                allow_tiktoken=False,
                reference_store=store,
            )
            self.assertTrue(retained["retention"]["persisted"])
            self.assertEqual(retained["retention"]["retention_status"], "retained")
            self.assertEqual(store.get("spill://cache-body"), text)

    def test_measure_cache_effect_structure_and_counts(self):
        report = CP.measure_cache_effect(
            "x" * 2000, iterations=4, max_tokens=30, allow_tiktoken=False
        )
        self.assertEqual(report["iterations"], 4)
        cold = report["cold_cache_disabled"]
        warm = report["warm_cache_enabled"]
        self.assertEqual(cold["cache_hits"], 0)
        self.assertEqual(warm["cache_misses"], 1)
        self.assertEqual(warm["cache_hits"], 3)
        self.assertEqual(cold["successful_tasks"], 4)
        self.assertEqual(warm["successful_tasks"], 4)
        for metric in ("p50_ms", "p95_ms", "cpu_ms_total", "peak_memory_bytes"):
            self.assertGreaterEqual(cold[metric], 0)
            self.assertGreaterEqual(warm[metric], 0)
        self.assertLessEqual(cold["tokens_per_success"], 30)
        self.assertEqual(cold["tokens_per_success"], warm["tokens_per_success"])
        self.assertIn("p95_ratio", report["aa_noise_control"])
        self.assertGreaterEqual(report["aa_noise_control"]["p95_ratio"], 1.0)
        empty_report = CP.measure_cache_effect(
            "", iterations=2, max_tokens=10, allow_tiktoken=False
        )
        self.assertEqual(empty_report["cold_cache_disabled"]["successful_tasks"], 2)
        with self.assertRaises(ValueError):
            CP.measure_cache_effect("x", iterations=0)


class ToolExposureTests(unittest.TestCase):
    def _tools(self) -> list[TE.ToolSpec]:
        schema = {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "search query text"},
                "limit": {"type": "integer", "description": "maximum results"},
            },
            "required": ["query"],
        }
        return [
            TE.ToolSpec("search_files", "Search files in the project", schema, server="repo"),
            TE.ToolSpec("read_file", "Read a file from disk", schema, server="repo"),
            TE.ToolSpec("delete_file", "Delete a file permanently", schema, server="repo"),
            TE.ToolSpec("list_issues", "List tracked issues", schema, server="tracker"),
            TE.ToolSpec(
                "offline_tool",
                "Unavailable remote tool",
                schema,
                server="down",
                available=False,
            ),
        ]

    def test_progressive_disclosure_budget_relevance_and_fallback(self):
        tools = self._tools()
        plan = TE.plan_tool_exposure(
            tools,
            task_text="search files",
            policy=TE.ToolExposurePolicy(max_inline_tools=2, max_schema_tokens=10_000),
            allow_tiktoken=False,
        )
        self.assertEqual(plan.excluded_unavailable, ("offline_tool",))
        self.assertIn("SERVER_UNAVAILABLE:offline_tool", plan.diagnostics)
        self.assertIn("search_files", [tool.name for tool in plan.exposed])
        self.assertEqual(len(plan.exposed), 2)
        self.assertEqual(len(plan.discovery_index), 2)
        exposed_names = {tool.name for tool in plan.exposed}
        self.assertEqual(len(plan.hidden), 2)
        self.assertEqual(
            exposed_names | set(plan.hidden),
            {tool.name for tool in tools if tool.available},
        )
        self.assertGreaterEqual(plan.saved_schema_tokens, 0)
        self.assertEqual(
            plan.full_schema_tokens,
            sum(
                CB.measure_tokens(tool.rendered_schema(), allow_tiktoken=False).tokens
                for tool in tools
                if tool.available
            ),
        )
        self.assertEqual(
            plan.exposed_schema_tokens + plan.index_tokens + plan.saved_schema_tokens,
            plan.full_schema_tokens,
        )
        self.assertIn("MAX_INLINE_TOOLS_TRIM:", " ".join(plan.diagnostics))

        bounded = TE.plan_tool_exposure(
            tools,
            policy=TE.ToolExposurePolicy(max_inline_tools=10, max_schema_tokens=40),
            allow_tiktoken=False,
        )
        self.assertLessEqual(bounded.exposed_schema_tokens, 40)
        self.assertTrue(any(code.startswith("SCHEMA_BUDGET_TRIM:") for code in bounded.diagnostics))

        flat = TE.plan_tool_exposure(
            tools,
            policy=TE.ToolExposurePolicy(progressive=False, max_inline_tools=10),
            allow_tiktoken=False,
        )
        self.assertEqual(flat.discovery_index, ())
        self.assertIn("PROGRESSIVE_DISABLED", flat.diagnostics)

        unavailable = TE.plan_tool_exposure([tools[-1]], allow_tiktoken=False)
        self.assertEqual(unavailable.exposed, ())
        self.assertTrue(unavailable.native_fallback)
        self.assertIn("NATIVE_FALLBACK", unavailable.diagnostics)
        tiny_index = TE.plan_tool_exposure(
            [TE.ToolSpec("a", "", {}, server="x" * 500)],
            policy=TE.ToolExposurePolicy(max_inline_tools=0),
            allow_tiktoken=False,
        )
        self.assertGreaterEqual(tiny_index.saved_schema_tokens, 0)
        long_desc = TE.plan_tool_exposure(
            [
                TE.ToolSpec("wanted", "short", {}, server="s"),
                TE.ToolSpec("long", "z" * 200, {}, server="s"),
            ],
            task_text="wanted",
            policy=TE.ToolExposurePolicy(max_inline_tools=1),
            allow_tiktoken=False,
        )
        self.assertIn("DESCRIPTION_TRUNCATED:long", long_desc.diagnostics)
        summary = TE.summarize_exposure(plan)
        self.assertEqual(summary["shown_tokens"], plan.exposed_schema_tokens + plan.index_tokens)
        self.assertEqual(summary["native_fallback"], False)
        with self.assertRaises(ValueError):
            TE.plan_tool_exposure([tools[0], tools[0]])

    def test_schema_change_detection_bound_result_and_experiments(self):
        search = TE.ToolSpec(
            "search", "Search", {"type": "object", "properties": {"q": {"type": "string"}}}
        )
        before = TE.schema_digests([search])
        changed = TE.ToolSpec(
            "search", "Search v2", {"type": "object", "properties": {"q": {"type": "string"}}}
        )
        added = TE.ToolSpec("read", "Read", {"type": "object"})
        after = TE.schema_digests([changed, added])
        diff = TE.diff_schema_digests(before, after)
        self.assertEqual(diff, ("SCHEMA_ADDED:read", "SCHEMA_CHANGED:search"))
        removed = TE.diff_schema_digests({"gone": "hash"}, {})
        self.assertEqual(removed, ("SCHEMA_REMOVED:gone",))

        result = TE.bound_tool_result(
            "x" * 10_000,
            policy=TE.ToolExposurePolicy(max_result_tokens=20),
            reference="spill://tool",
            allow_tiktoken=False,
        )
        self.assertTrue(result["truncated"])
        self.assertLessEqual(result["returned_tokens"], 20)
        self.assertEqual(result["reference"], "spill://tool")
        self.assertIn("spill://tool", result["text"])
        with tempfile.TemporaryDirectory() as d:
            store = CB.SpillReferenceStore(d, session_id="tool")
            retained = TE.bound_tool_result(
                "y" * 10_000,
                policy=TE.ToolExposurePolicy(max_result_tokens=20),
                reference="spill://tool-retained",
                allow_tiktoken=False,
                reference_store=store,
            )
            self.assertTrue(retained["retained"])
            self.assertEqual(store.get("spill://tool-retained"), "y" * 10_000)

        calls = [
            TE.ToolCall("1", "repo", "search"),
            TE.ToolCall("2", "repo", "read"),
            TE.ToolCall("3", "tracker", "list"),
        ]
        disabled = TE.plan_batching(calls)
        self.assertFalse(disabled.allowed)
        self.assertIn("BATCHING_NOT_ENABLED", disabled.diagnostics)
        needs_sandbox = TE.plan_batching(calls, policy=TE.ToolExposurePolicy(allow_batching=True))
        self.assertFalse(needs_sandbox.allowed)
        self.assertIn("BATCHING_REQUIRES_SANDBOX", needs_sandbox.diagnostics)
        enabled = TE.plan_batching(
            calls, policy=TE.ToolExposurePolicy(allow_batching=True, sandboxed=True)
        )
        self.assertTrue(enabled.allowed)
        self.assertEqual(enabled.batches, (("1", "2"), ("3",)))
        self.assertEqual(enabled.saved_calls, 1)
        self.assertFalse(enabled.executed)
        non_consecutive = TE.plan_batching(
            [
                TE.ToolCall("1", "repo", "search"),
                TE.ToolCall("2", "tracker", "list"),
                TE.ToolCall("3", "repo", "read"),
            ],
            policy=TE.ToolExposurePolicy(allow_batching=True, sandboxed=True),
        )
        self.assertEqual(non_consecutive.batches, (("1",), ("2",), ("3",)))
        self.assertEqual(non_consecutive.saved_calls, 0)

        mode_default = TE.plan_code_mode()
        self.assertFalse(mode_default.allowed)
        mode_no_sandbox = TE.plan_code_mode(TE.ToolExposurePolicy(allow_code_mode=True))
        self.assertFalse(mode_no_sandbox.allowed)
        self.assertIn("CODE_MODE_REQUIRES_SANDBOX", mode_no_sandbox.diagnostics)
        mode_enabled = TE.plan_code_mode(
            TE.ToolExposurePolicy(allow_code_mode=True, sandboxed=True)
        )
        self.assertTrue(mode_enabled.allowed)
        self.assertFalse(mode_enabled.executed)


if __name__ == "__main__":
    unittest.main()
