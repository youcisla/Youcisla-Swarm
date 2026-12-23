# GitHub Packages copy

The release workflow publishes the same npm package to GitHub Packages, so it is
listed on the repository page. Most people should install from npm:

```bash
npm install -g @youcisla/youcisla-swarm
```

GitHub Packages asks for a login even for public packages. To install from there,
create a token with `read:packages`, log in, then choose the registry:

```bash
npm login --scope=@youcisla --registry=https://npm.pkg.github.com
npm install -g @youcisla/youcisla-swarm
```

| Symptom | Cause |
|---|---|
| npm answers 404 or 403 while publishing | The trusted publisher on npm does not name this repository and workflow |
| GitHub Packages answers 403 | The job lacks `packages: write` |
| `npm pack --dry-run` lists files that should not ship | Fix `files` in `package.json` or `.npmignore` |
| One channel is a version behind | Run the workflow again for that version |
