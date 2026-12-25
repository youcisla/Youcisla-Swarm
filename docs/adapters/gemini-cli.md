# Gemini CLI / Antigravity CLI

Gemini CLI loads skills from `~/.gemini/skills/<skill>/SKILL.md` and the
cross-tool alias `~/.agents/skills/<skill>/SKILL.md`. Extensions can add
instructions, but Gemini CLI only loads those that it installed itself.

## Install

```bash
node scripts/install.js --harness=gemini-cli
```

This writes:

- 54 skill links under `~/.gemini/skills/`
- an extension with the instructions, ready to install, in
  `~/.config/youcisla-swarm/gemini-extension/`

The skills work without the extension. To add the instructions, run the command
that the installer prints. Gemini CLI asks you to confirm:

```bash
gemini extensions install ~/.config/youcisla-swarm/gemini-extension
```

Restart the CLI and run `/skills` or `/extensions list` to verify.

Versions up to 0.8.0 wrote the extension straight into `~/.gemini/extensions/`,
where Gemini CLI 0.74 ignores it. Run the installer again to remove that copy.

## Antigravity

Antigravity reads these roots:

- App / IDE / CLI: `~/.gemini/config/skills/`
- Workspace: `.agents/skills/`
- Shared: `~/.agents/skills/`

Install all global roots with:

```bash
node scripts/install.js --harness=antigravity
```

The CLI moves its older folder, `~/.gemini/antigravity-cli/skills/`, into the first
one. The installer no longer fills it and removes what earlier versions put there.

Legacy `.agent/skills/` and workflows are deprecated; use skills.
