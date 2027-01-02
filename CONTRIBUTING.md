# Contributing

Thanks for helping. agent-inflight is small on purpose; changes that keep it
small and offline are the easiest to accept.

Coding agents: read [AGENTS.md](AGENTS.md) as well. It has the same rules in
a checklist form.

## Ground rules

- **Native tracker, optional Python host.** Build with Blood 0.0.30, Clang
  16+, Make and SQLite with JSON support. Keep Python 3.9+ host tools
  stdlib-only. No daemon, network calls or automatic Python fallback.
- **Hooks fail open.** `inflight hook` always exits 0 and never blocks a tool.
- **Git calls go through `safe_git()`.** Never run plain `git` against a repo
  the tool did not create.
- **Never weaken a guarantee to pass a test.** If a test fails, fix the code
  or explain in the PR why the test was wrong.
- **No real data in tests, fixtures, examples or issues.** No credentials,
  customer data, personnel data or real tracker contents. Use placeholders.

## Develop

```bash
make build                     # native CLI used by the checkout and host tools
make check-blood               # native checks, adapter fixtures and simulations
make check PY=python3          # tests + shell/py syntax checks
python3 -m pip install --require-hashes --no-deps -r requirements-lint.txt
make lint PY=python3           # ruff + mypy, same as CI
```

For a focused recovery exercise run
`python3 scripts/simulate-handoffs.py --scenario inbox-recovery --json`
after building. Compare whether the first result identifies the intended
work and whether its own text includes the deciding fact.

`make eval` (included in `make check`) runs a synthetic handoff against the
real CLI in two throwaway Git repositories with the same basename. The
global brief is the control. The scoped view must retain every relevant ID,
exclude every unrelated ID and use fewer bytes. The run fails on a lost
next step after compaction or resume, a stale or unauthorized mutation,
a missing or repeated collision warning, or a lost Git handoff. It prints
the observations as JSON. No real trackers, model calls or remote Git
operations are involved.

This measures what reaches an agent, not whether a model follows the advice.
For real harness delivery use the [two-session exercise](tests/e2e/two_harness.md).
Compare the first proposed action to the recorded next step before giving
the new session any hints. Record missing obligations, attempts to redo
finished work and edits made against a live owner.

GitHub runs `make check` for Python 3.9 to 3.13, `make check-blood` and
`make lint`, all on Linux. It often has no Mac free, so run the macOS checks on
your own Mac before a merge:

```bash
scripts/check-mac.sh --report  # test the last commit, show the result on GitHub
```

It needs `uv`. Leave out `--report` to send nothing.

Lint tool versions are pinned with hashes in
`requirements-lint.txt`; regenerate it from `requirements-lint.in` with the
command in that file.

## Handoff page

Open `docs/index.html` directly. It needs no server or build step. The page replays a CLI capture, not a live tracker. Four parts of it stand still while the scroll plays them, and then the next part comes up over them. Run `python3 tests/test_site.py` to check the recorded transition and stale-write refusal. Run `node tests/site-motion.cjs` with Playwright to check the first screen, forward and reverse scrolling, how long each part stands still, how it plays on when the scroll stops, the place after a turned phone, the edges between the parts, keyboard and touch controls, small and short screens, reduced motion, high contrast, paper and the no-script view. The manual controls remain available when the replay cannot fit in the viewport.

A browser does not load modules from disk. Run `python3 -m http.server --directory docs` to see the lines under the plane.

`docs/flame-carbon.json` records SHA-256 checksums for the finished page and its local assets. After updating a file, use `shasum -a 256` to update its entry and run `python3 tests/test_site.py`. When you update `docs/share.png`, copy it to `docs/share-<hash>.png` using the first 12 digits of its SHA-256, replace the two image URLs in `docs/index.html` and remove the previous copy.
## Pull requests

- One change per PR, with a test that fails without it.
- Update the README, `docs/reference.md`, the other `docs/` and the skill when
  behavior changes, in the same PR.
- Keep `VERSION`, the Blood package and CLI, Python package, Hermes plugin,
  portable skill, both marketplace plugin manifests and changelog in sync.
  Check `python3 tests/test_install.py Version`.
- Security issues: see [SECURITY.md](SECURITY.md), not a public PR.

## License

By contributing you agree that your contribution is licensed under the
Apache License 2.0 (see [LICENSE](LICENSE)), as described in section 5 of
that license.
