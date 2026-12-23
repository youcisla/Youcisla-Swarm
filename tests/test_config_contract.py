import dataclasses
import unittest

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # Python 3.10 (tomli is a conditional dependency)
    import tomli as tomllib

from youcisla_swarm.config import (
    DEFAULT_CONFIG,
    CoreConfig,
    LayersConfig,
    MemoryConfig,
    PlannerConfig,
    ScopeConfig,
)


class ConfigContractTests(unittest.TestCase):
    def test_default_config_matches_dataclasses(self):
        data = tomllib.loads(DEFAULT_CONFIG)
        self.assertEqual(set(data["core"]), set(CoreConfig.__dataclass_fields__))
        self.assertEqual(set(data["planner"]), set(PlannerConfig.__dataclass_fields__))
        for name, section in (
            ("layers", LayersConfig),
            ("scope", ScopeConfig),
            ("memory", MemoryConfig),
        ):
            self.assertEqual(data[name], dataclasses.asdict(section()), name)

    def test_default_values_match(self):
        data = tomllib.loads(DEFAULT_CONFIG)
        core = CoreConfig()
        for key, value in data["core"].items():
            self.assertEqual(value, getattr(core, key), key)
