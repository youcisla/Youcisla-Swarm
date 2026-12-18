"""S2-03 layered registry, trust boundary, lazy body and cache tests."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_foundry import registry as REG
from agent_foundry.indexer import GENERIC_REASONING_ID

SKILL = """---
name: {name}
description: "Use when exercising layered registry {name} behavior."
version: {version}
license: MIT
author: Agent Foundry Contributors
status: active
source: local
{extra}---

# {name}

Body of {name} version {version}.
"""


def _skill(
    root: Path,
    folder: str,
    *,
    name: str | None = None,
    version: str = "0.1.0",
    extra: str = "",
    body: str | None = None,
) -> Path:
    path = root / folder / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = SKILL.format(name=name or folder, version=version, extra=extra)
    if body is not None:
        text = text.replace(f"Body of {name or folder} version {version}.", body)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


class RegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _layers(self) -> tuple[list[REG.RegistryLayer], dict[str, Path]]:
        roots = {}
        layers = []
        for scope, trusted in (
            ("global", True),
            ("user", True),
            ("project", False),
            ("session", True),
        ):
            root = self.base / scope
            root.mkdir()
            roots[scope] = root
            layers.append(REG.RegistryLayer(scope=scope, root=root, trusted=trusted))
        return layers, roots

    def test_precedence_qualified_ids_and_shadow_diagnostics(self):
        layers, roots = self._layers()
        for scope, version in (
            ("global", "0.1.0"),
            ("user", "0.2.0"),
            ("project", "0.3.0"),
            ("session", "0.4.0"),
        ):
            _skill(roots[scope], "shared", version=version)
        registry = REG.LayeredSkillRegistry(list(reversed(layers)))
        winner = registry.resolve("shared")
        self.assertIsNotNone(winner)
        assert winner is not None
        self.assertEqual(winner.qualified_id, "session:shared")
        self.assertEqual(winner.scope, "session")
        self.assertEqual(winner.manifest.version, "0.4.0")
        self.assertEqual(registry.resolve("project:shared").manifest.version, "0.3.0")
        self.assertEqual(registry.get_body("shared"), registry.get_body("session:shared"))
        shadowed = [d for d in registry.diagnostics() if d.code == "SHADOWED"]
        self.assertEqual(len(shadowed), 3)
        self.assertFalse(any(d.code == "DUPLICATE_ID" for d in registry.diagnostics()))
        self.assertEqual(
            [skill.qualified_id for skill in registry.list_skills()],
            sorted(skill.qualified_id for skill in registry.list_skills()),
        )

    def test_duplicate_case_and_path_variants_are_diagnosed_deterministically(self):
        layers, roots = self._layers()
        _skill(roots["project"], "alpha")
        project_alt = self.base / "project-alt"
        _skill(project_alt, "Alpha", name="alpha")
        layers.append(REG.RegistryLayer(scope="project", root=project_alt, trusted=False))
        registry = REG.LayeredSkillRegistry(layers)
        duplicates = [d for d in registry.diagnostics() if d.code == "DUPLICATE_ID"]
        self.assertTrue(duplicates)
        self.assertIn("case/path variant", duplicates[0].message)
        self.assertEqual(len(duplicates[0].paths), 2)
        winner = registry.resolve("alpha")
        assert winner is not None
        self.assertEqual(winner.qualified_id, "project:alpha")
        # Different casing between frontmatter name and folder is diagnosed but
        # still resolves under the normalized id.
        _skill(roots["user"], "beta", name="Beta")
        registry2 = REG.LayeredSkillRegistry(layers)
        self.assertTrue(any(d.code == "CASE_VARIANT" for d in registry2.diagnostics()))
        self.assertEqual(registry2.resolve("beta").qualified_id, "user:beta")

    def test_protected_policy_namespace_cannot_be_supplied_or_shadowed_untrusted(self):
        layers, roots = self._layers()
        _skill(roots["global"], "policy-allow", version="1.0.0")
        _skill(roots["project"], "policy-allow", version="9.9.9")
        _skill(roots["project"], "policy-hidden", extra="namespace: policy\n")
        _skill(roots["project"], "normal")
        registry = REG.LayeredSkillRegistry(layers)
        violations = [
            d for d in registry.diagnostics() if d.code == "PROTECTED_NAMESPACE_VIOLATION"
        ]
        self.assertEqual(len(violations), 2)
        self.assertEqual(registry.resolve("policy-allow").trusted, True)
        self.assertEqual(registry.resolve("policy-allow").manifest.version, "1.0.0")
        self.assertIsNone(registry.resolve("policy-hidden"))
        self.assertIsNotNone(registry.resolve("normal"))
        self.assertFalse(registry.resolve("normal").protected)

    def test_untrusted_override_is_allowed_but_not_hidden(self):
        layers, roots = self._layers()
        _skill(roots["global"], "alpha", version="1.0.0")
        _skill(roots["project"], "alpha", version="2.0.0")
        registry = REG.LayeredSkillRegistry(layers)
        winner = registry.resolve("alpha")
        self.assertEqual(winner.scope, "project")
        self.assertFalse(winner.trusted)
        shadows = [
            d for d in registry.diagnostics() if d.code == "SHADOWED" and d.skill_id == "alpha"
        ]
        self.assertEqual(len(shadows), 1)
        self.assertIn("global", shadows[0].message)

    def test_symlink_escape_and_invalid_skill_are_rejected(self):
        layers, roots = self._layers()
        provider = self.base / "outside"
        _skill(provider, "secret", version="6.6.6")
        link = roots["project"] / "escape"
        try:
            os.symlink(provider / "secret", link, target_is_directory=True)
        except (OSError, NotImplementedError):
            _skill(roots["project"], "invalid", extra="namespace: ")  # no symlink available
            link = None
        if link is not None:
            registry = REG.LayeredSkillRegistry(layers)
            escapes = [d for d in registry.diagnostics() if d.code == "PATH_ESCAPE"]
            self.assertTrue(escapes)
            self.assertIsNone(registry.resolve("secret"))
        bad = roots["project"] / "broken" / "SKILL.md"
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_text("---\nname: wrong\ndescription: x\n---\n", encoding="utf-8")
        registry = REG.LayeredSkillRegistry(layers)
        self.assertTrue(any(d.code == "INVALID_SKILL" for d in registry.diagnostics()))
        self.assertIsNone(registry.resolve("broken"))

    def test_lazy_body_loading_cache_invalidation_and_refresh(self):
        layers, roots = self._layers()
        path = _skill(roots["global"], "alpha", version="1.0.0")
        original_read_text = Path.read_text
        calls: list[str] = []

        def counting_read_text(self: Path, *args, **kwargs) -> str:
            if self.name == "SKILL.md":
                calls.append(str(self))
            return original_read_text(self, *args, **kwargs)

        with patch.object(Path, "read_text", counting_read_text):
            registry = REG.LayeredSkillRegistry(layers)
            self.assertEqual(len(registry.list_skills()), 1)
            self.assertEqual(calls, [], "metadata scan must not decode/cache bodies")
            self.assertEqual(registry._body_cache, {})
            body = registry.get_body("global:alpha")
            self.assertIn("Body of alpha version 1.0.0.", body)
            self.assertEqual(len(calls), 1)
            registry.get_body("global:alpha")
            self.assertEqual(len(calls), 1, "unchanged body should be cached")

            # Content/version change is picked up after refresh;
            # same mtime is forced to change so the cache key is observable.
            new_body = "Body of alpha version 2.0.0."
            text = (
                original_read_text(path, encoding="utf-8")
                .replace("version: 1.0.0", "version: 2.0.0")
                .replace("version 1.0.0", "version 2.0.0")
            )
            path.write_text(
                text.replace("Body of alpha version 2.0.0.", new_body), encoding="utf-8"
            )
            stat = path.stat()
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
            changed = registry.refresh()
            self.assertTrue(changed)
            self.assertEqual(registry.resolve("global:alpha").manifest.version, "2.0.0")
            self.assertIn(new_body, registry.get_body("global:alpha"))
            self.assertEqual(len(calls), 2)

            _skill(roots["global"], "beta", version="0.1.0")
            self.assertTrue(registry.refresh())
            self.assertIsNotNone(registry.resolve("beta"))
            path.unlink()
            self.assertTrue(registry.refresh())
            self.assertIsNone(registry.resolve("alpha"))

    def test_same_size_preserved_mtime_edit_invalidates_cache(self):
        layers, roots = self._layers()
        path = _skill(roots["global"], "alpha", version="1.0.0")
        registry = REG.LayeredSkillRegistry(layers)
        self.assertEqual(registry.resolve("alpha").manifest.version, "1.0.0")
        original = path.read_text(encoding="utf-8")
        stat = path.stat()
        replacement = original.replace("version: 1.0.0", "version: 2.0.0").replace(
            "version 1.0.0", "version 2.0.0"
        )
        self.assertEqual(len(replacement.encode("utf-8")), len(original.encode("utf-8")))
        path.write_text(replacement, encoding="utf-8", newline="\n")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertTrue(registry.refresh())
        self.assertEqual(registry.resolve("alpha").manifest.version, "2.0.0")
        self.assertIn("version 2.0.0", registry.get_body("alpha"))
        # Body cache also notices a same-size/mtime edit even before refresh.
        stat2 = path.stat()
        replacement2 = replacement.replace("version: 2.0.0", "version: 3.0.0").replace(
            "version 2.0.0", "version 3.0.0"
        )
        path.write_text(replacement2, encoding="utf-8", newline="\n")
        os.utime(path, ns=(stat2.st_atime_ns, stat2.st_mtime_ns))
        self.assertIn("version 3.0.0", registry.get_body("alpha"))

    def test_stale_stat_scan_and_concurrent_reads(self):
        layers, roots = self._layers()
        _skill(roots["global"], "alpha")
        _skill(roots["session"], "beta")
        registry = REG.LayeredSkillRegistry(layers)
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                for _ in range(25):
                    registry.list_skills()
                    registry.resolve("alpha")
                    registry.get_body("session:beta")
                    registry.diagnostics()
            except BaseException as exc:  # pragma: no cover - failure capture
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(registry.resolve("alpha").qualified_id, "global:alpha")
        self.assertEqual(registry.resolve("beta").qualified_id, "session:beta")

    def test_to_index_preserves_public_lookup_contract(self):
        layers, roots = self._layers()
        _skill(roots["global"], "alpha", version="0.1.0")
        _skill(roots["project"], "beta", version="0.2.0")
        registry = REG.LayeredSkillRegistry(layers)
        index = registry.to_index()
        ids = [skill.id for skill in index.skills]
        self.assertIn("alpha", ids)
        self.assertIn("beta", ids)
        self.assertIn(GENERIC_REASONING_ID, ids)
        self.assertEqual(Path(index.skill_paths["alpha"]).name, "SKILL.md")
        self.assertEqual(Path(index.skill_paths["beta"]).parent.name, "beta")
        self.assertEqual(index.warnings, [])
        self.assertTrue(index.skill_paths[GENERIC_REASONING_ID].startswith("__virtual__:"))

    def test_missing_layer_is_diagnosed_without_crashing(self):
        layers, roots = self._layers()
        _skill(roots["global"], "alpha")
        missing = self.base / "does-not-exist"
        registry = REG.LayeredSkillRegistry(
            [*layers, REG.RegistryLayer(scope="user", root=missing, trusted=True)]
        )
        self.assertIsNotNone(registry.resolve("alpha"))
        self.assertTrue(any(d.code == "LAYER_MISSING" for d in registry.diagnostics()))


if __name__ == "__main__":
    unittest.main()
