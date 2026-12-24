---
name: rattle
description: "Decide if the Rattle proof language fits a small, critical piece of code, with its limits stated first. Use when someone asks about Rattle or wants to prove code correct with it."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: external
effects: [read, write, run, network]
platforms: [linux]
prerequisites: [os:linux]
---

# Rattle

Rattle is a Rust-like language whose compiler checks proofs about the program. Its
own page calls it a research preview.

## Say this first

- It is **not maintained** and accepts no contributions.
- It has had **no security audit**, and its authors list known holes and ask
  people not to use it in production.
- It makes programs for **x86-64 Linux only**.

Checked on 2026-12-24, at https://github.com/anthropics/rattle (Apache-2.0). Look
at the page again before you rely on this.

## Procedure

### 1 - Ask if it fits

It can fit when all of these are true: the piece is small, "correct" can be stated
exactly, tests cannot cover it well, it is an experiment or for learning, and
x86-64 Linux is enough. Examples are a parser, a checksum or a data structure.

It does not fit a web app, a script, code from people you do not trust, or
anything that customers depend on. Suggest Rust with property tests, or a
maintained proof tool, and say why.

### 2 - State what will be proven

In plain words, name the promise and what it takes for granted. Ask the user to
confirm it. A perfect proof of the wrong promise is worthless.

### 3 - Try it apart from the real project

Follow the build steps and the guide in the project's own repository. Use a
separate folder on a Linux machine or container that holds nothing private. Do not
make up syntax. Take it from the guide and from the examples that ship with it.

### 4 - Prove the smallest useful part

Start with one function. Its contract says what must hold before and after:

```text
pub fn at(&self, index: usize) -> &T
    requires  the index is below the length
    ensures   the result is the item at that index
```

This shows the idea and is not real syntax. Keep the ordinary tests as well.

### 5 - Report what the proof covers

Name the promise, the assumptions, and the parts without a proof. A program built
without its proofs has no guarantee at all.

## Anti-patterns

- Saying "proven correct" without the promise and its assumptions.
- Moving a working project to it.
- Leaving out the limits above because the demo works.

## Composes With

- `test-that-can-fail` for the tests that stay.

## Verification Checklist

- [ ] The user saw the three limits before any work began.
- [ ] The promise is in plain words, and the user confirmed it.
- [ ] Nothing in production depends on it.
- [ ] The report names what is not proven.
