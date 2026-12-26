# Contributing

Thanks for helping. agent-inflight is small on purpose; changes that keep it
small, stdlib-only and offline are the easiest to accept.

Coding agents: read [AGENTS.md](AGENTS.md) as well. It has the same rules in
a checklist form.

## Ground rules

- **Stdlib only, Python 3.9+.** No runtime dependencies, no network calls,
  no daemon. `install.sh` must stay offline.
- **Hooks fail open.** `inflight hook` always exits 0 and never blocks a tool.
- **Git calls go through `safe_git()`.** Never run plain `git` against a repo
  the tool did not create.
- **Never weaken a guarantee to pass a test.** If a test fails, fix the code
  or explain in the PR why the test was wrong.
- **No real data in tests, fixtures, examples or issues.** No credentials,
  customer data, personnel data or real tracker contents. Use placeholders.

## Develop

```bash
make check PY=python3          # tests + shell/py syntax checks
python3 -m pip install --require-hashes --no-deps -r requirements-lint.txt
make lint PY=python3           # ruff + mypy, same as CI
```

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

CI runs `make check` on Linux and macOS for Python 3.9 to 3.13, plus
`make lint`. Lint tool versions are pinned with hashes in
`requirements-lint.txt`; regenerate it from `requirements-lint.in` with the
command in that file.

## Handoff page

Open `docs/index.html` directly. It needs no server or build step. The page replays a CLI capture, not a live tracker. Four parts of it stand still while the scroll plays them, and then the next part comes up over them. Run `python3 tests/test_site.py` to check the recorded transition and stale-write refusal. Run `node tests/site-motion.cjs` with Playwright to check the first screen, forward and reverse scrolling, how long each part stands still, how it plays on when the scroll stops, the place after a turned phone, the edges between the parts, keyboard and touch controls, small and short screens, reduced motion, high contrast, paper and the no-script view. The manual controls remain available when the replay cannot fit in the viewport.

A browser does not load modules from disk. There the plane has no lines and the divers on the last screen are a still print. To see both, run `python3 -m http.server --directory docs`.

The illustration lives in the page as an SVG drawing, and the script of the page prints it in dots. With Node, Playwright and a Chromium browser available, `node scripts/render-art.cjs` renders the link preview. Set `CHROME` to use an existing browser executable. It is an optional artwork tool, not a CLI dependency. The metadata assumes GitHub Pages serves `docs/` under `/agent-inflight/`.

The fonts, marks, README banner and signal flags are copies from [Scuba Labs](https://github.com/scubamount/scuba-labs), and so are `crew.css`, `crew.js`, `crew.png`, `diver.js`, `drip.js`, `scene.css` and `scene.js` in `docs/`. `docs/flame-carbon.json` records their source and SHA-256, and `tests/test_site.py` compares them. Do not edit the copies.

## Pull requests

- One change per PR, with a test that fails without it.
- Update the README, `docs/reference.md`, the other `docs/` and the skill when
  behavior changes, in the same PR.
- Bump `VERSION`, `src/agent_inflight/__init__.py`, the skill's `version:` and
  the `version` in both `plugins/*/.*-plugin/plugin.json` together.
- Security issues: see [SECURITY.md](SECURITY.md), not a public PR.

## License

By contributing you agree that your contribution is licensed under the
Apache License 2.0 (see [LICENSE](LICENSE)), as described in section 5 of
that license.
