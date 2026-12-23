# Changes for the next release

Add one file for each change that users notice, for example `faster-search.md`.
Two pull requests then never edit the same lines of `CHANGELOG.md`.

A file holds one or more entries, written like the changelog:

```markdown
- Fixed: what was wrong, in one or two short sentences.
```

Start with `Added`, `Changed`, `Deprecated`, `Fixed`, `Security` or `Removed`. The
kind decides the next version number, see `docs/releasing.md`. The release moves
all files into `CHANGELOG.md` and deletes them.
