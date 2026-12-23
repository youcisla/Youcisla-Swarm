# Code search

Find a name in a project without reading whole files. It needs the Python runtime. It calls no
model, starts no server and keeps no index.

```bash
youcisla-swarm code find Cart.total            # where it is defined
youcisla-swarm code find Cart.total --source   # and its code
youcisla-swarm code uses Cart.total            # where it is used
youcisla-swarm code outline app/cart/cart.py   # what a file defines
youcisla-swarm repo-map "cart total"           # which files fit some words
```

`--path` names another project and `--max-tokens` limits the answer. A cut answer says how much is
missing.

## What it can and cannot tell

- It matches names, not types. Two classes with a `save` method give the uses of both.
- Python is parsed. A function counts where it is imported or defined, a method after a dot, and a
  function inside a function only there.
- JavaScript, TypeScript, Go, Rust, Java, Kotlin, C#, Ruby, PHP, C, C++ and shell are matched by
  patterns. Comments and strings do not count. Unusual formatting can hide a definition.
- Files that git ignores, files over 512 KB and names that look like secrets are left out.
- A use through a string, such as `getattr(cart, "total")`, is not found.

## Measured

On this package, for 120 sampled names, compared with a type-aware Python tool (2026-12-23):

| | Result |
|---|---|
| Definitions found | 120 of 120 |
| Uses found | 647 of 647 |
| Lines in the answers that were right | 647 of 1,016 |
| Lines a plain word search gives | 2,373 |

Most wrong lines come from short method names such as `get`. `scripts/measure-code-search.py`
repeats this with `--seed 1`, `2` and `3`. Other languages have tests but no such measurement.

For `repo-map`, 20 questions about this repository are in `evals/retrieval/`. The right file is among
the first five for 17, and was for 8 before the ranking changed. The questions were read while it was
changed. On 14 questions about another project, written before looking at any result, it stayed at 13.

None of this shows that an agent finishes a task faster. That needs runs with a real model.

## In a coding tool, over MCP

Three tools are off by default, because every tool costs tokens in each session:

| Tool | Gives |
|---|---|
| `code_search` | The answers above |
| `task_advice` | Size, risk and unclear points of a task by word rules, and skills that fit together |
| `project_notes` | Notes you approved for this project. Needs `memory.enabled` |

```toml
[core]
mcp_project_tools = true
```

`youcisla-swarm overhead` shows what they cost. The tools read the folder the coding tool starts the
server in, change nothing and call no model.
