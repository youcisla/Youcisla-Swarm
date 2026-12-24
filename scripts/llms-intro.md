# Youcisla Swarm

> Youcisla Swarm is an MIT-licensed, local-first skill runtime for AI coding assistants. It installs original, reviewable skills and agents into an existing harness and offers an optional local daemon and MCP server for planning, execution, logging, and verification. No cloud, no telemetry, no third-party skill content.

Youcisla Swarm is an independent open-source project maintained by youcisla on GitHub. It was called Agent Foundry until version 0.8.

## Key facts

- npm: @youcisla/youcisla-swarm
- PyPI: youcisla-swarm
- MCP server: io.github.youcisla/youcisla-swarm
- License: MIT
- Runtime: local only; Python 3.10-3.14 and Node.js 22.14+
- Install or update, skills, agents and a live work map in Claude Code, Codex, Cursor and Gemini CLI, skills and agents in OpenCode, skills in other tools: npx --yes --package @youcisla/youcisla-swarm@latest youcisla-swarm-install
- MCP: uvx youcisla-swarm mcp
- Source: https://github.com/youcisla/Youcisla-Swarm
- Website: https://youcisla-agents.vercel.app/

## Pages

- [Homepage](https://youcisla-agents.vercel.app/): what it is, install lanes, verification
- [Skills and agents](https://youcisla-agents.vercel.app/catalog): every skill and agent, with a detail page per record
- [Docs](https://youcisla-agents.vercel.app/docs): install, verify, MCP, daemon, configuration, troubleshooting
- [Architecture](https://youcisla-agents.vercel.app/architecture): channels, components, harness roots, trust boundary
- [Why Youcisla Swarm](https://youcisla-agents.vercel.app/why): rationale, repository gates, explicit limits

## Machine-readable

- [Catalog JSON](https://youcisla-agents.vercel.app/data.json): skills and agents without body text, plus counts and revision
- [Build manifest](https://youcisla-agents.vercel.app/site-manifest.json): generated files, hashes, revision
- [MCP server metadata](https://raw.githubusercontent.com/youcisla/Youcisla-Swarm/main/server.json)
- [npm](https://www.npmjs.com/package/@youcisla/youcisla-swarm)
- [PyPI](https://pypi.org/project/youcisla-swarm/)

## Optional

- [GitHub repository](https://github.com/youcisla/Youcisla-Swarm): source, issues, contributing
