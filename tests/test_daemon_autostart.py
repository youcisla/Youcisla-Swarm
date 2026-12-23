"""The CLI starts its own daemon, so the command line it builds must parse."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from click.testing import CliRunner

from youcisla_swarm import cli as cli_module
from youcisla_swarm.config import Config


class DaemonAutostartTests(unittest.TestCase):
    def test_spawned_command_is_accepted_by_the_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            cfg = Config(config_path=home / "config.toml")
            with (
                mock.patch.object(Path, "home", return_value=home),
                mock.patch("youcisla_swarm.local_auth.ensure_token", return_value="t"),
                mock.patch.object(cli_module, "_ensure_daemon", return_value=True),
                mock.patch.object(subprocess, "Popen") as popen,
            ):
                popen.return_value.pid = 1
                self.assertTrue(cli_module._start_daemon(cfg))
            argv = popen.call_args.args[0]
            self.assertEqual(argv[1:3], ["-m", "youcisla_swarm.cli"])

            serve = cli_module.cli.commands["serve"]
            with mock.patch.object(serve, "callback") as callback:
                result = CliRunner().invoke(cli_module.cli, argv[3:], obj={})
            self.assertEqual(result.exit_code, 0, result.output)
            callback.assert_called_once()
            self.assertEqual(callback.call_args.kwargs["port"], cfg.core.daemon_port)


if __name__ == "__main__":
    unittest.main()
