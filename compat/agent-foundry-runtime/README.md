# Renamed to youcisla-swarm

Agent Foundry is now called Youcisla Swarm. Install the new package:

```bash
pip uninstall agent-foundry-runtime
pip install youcisla-swarm
```

This package installs `youcisla-swarm` and keeps `import agent_foundry` and the
commands `agent-foundry` and `agent-foundry-runtime` working until at least
2027-06-30. It gets no further versions.

`youcisla-swarm migrate` moves your settings. The details are in the
[migration guide](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/identity-migration.md).
