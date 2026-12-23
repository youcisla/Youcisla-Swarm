"""The old import name of `youcisla_swarm`, kept for existing integrations.

`import agent_foundry.x` returns the same module object as
`import youcisla_swarm.x`, and `python -m agent_foundry.x` still runs.
Kept until at least 2027-06-30.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys

import youcisla_swarm

_OLD, _NEW = "agent_foundry.", "youcisla_swarm."


def _real_spec(fullname):
    return importlib.util.find_spec(_NEW + fullname[len(_OLD) :])


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.InspectLoader):
    def __init__(self):
        self._specs = {}

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith(_OLD):
            return None
        real = _real_spec(fullname)
        if real is None:
            return None
        return importlib.util.spec_from_loader(
            fullname, self, origin=real.origin, is_package=self.is_package(fullname)
        )

    def create_module(self, spec):
        module = importlib.import_module(_NEW + spec.name[len(_OLD) :])
        self._specs[module.__name__] = module.__spec__
        return module

    def exec_module(self, module):
        # The import system just replaced the spec of the shared module.
        module.__spec__ = self._specs[module.__name__]

    def is_package(self, fullname):
        real = _real_spec(fullname)
        return bool(real and real.submodule_search_locations is not None)

    def get_code(self, fullname):
        spec = _real_spec(fullname)
        return spec.loader.get_code(spec.name) if spec and spec.loader else None

    def get_source(self, fullname):
        spec = _real_spec(fullname)
        return spec.loader.get_source(spec.name) if spec and spec.loader else None


sys.meta_path.insert(0, _Alias())
__version__ = youcisla_swarm.__version__


def __getattr__(name):
    return getattr(youcisla_swarm, name)
