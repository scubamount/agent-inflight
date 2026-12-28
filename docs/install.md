# Install and remove agent-inflight

## Native CLI

From a checkout with Blood 0.0.23, Clang 16+, Make and SQLite development files:

```sh
make
make install PREFIX="$HOME/.local"
export PATH="$HOME/.local/bin:$PATH"
inflight --version
inflight path
inflight init
inflight doctor
```

`./install.sh` tries this build first. If it cannot build or run, it uses
[the Python installer](#python-reference) in the same bin directory instead.
Keep the checkout for Python. Use `inflight --version` to see which you got.
The installer never retries an installation error with a different program.
`make install` and `DESTDIR` require a native build. The native executable works
without the checkout. `init` creates the tracker if missing. Set `INFLIGHT_HOME`
before `init` and in your agents to select another data directory. Check
`inflight path` first, especially if you have a Hermes profile.

`PREFIX` defaults to `$HOME/.local`. `INFLIGHT_BIN_DIR`, if set, overrides
`$PREFIX/bin`. Package with `make install PREFIX=/usr/local DESTDIR="$stage"`
to install into `$stage/usr/local/bin` without touching your actual prefix.
Use the same settings for removal. For example:

```sh
PREFIX="$HOME/.local" ./uninstall.sh
# Disconnect host hooks and inspect the path before applying.
PREFIX="$HOME/.local" ./uninstall.sh --apply
```

For a Python launcher symlink, `uninstall.sh` runs the Python removal preview
or applies it with `--apply`. For a native install it removes only a regular
file identical to the checkout's built binary. Preview and
remove the old binary **before** rebuilding to upgrade. If the build is
gone, review the installed command manually. Keep the tracker, archive and
state directory. The installer never replaces an existing command.

If switching from a Python installation, stop writers and disconnect old
hooks first. Its installed launcher references the checkout's old `bin/inflight`
as Python source. Remove that installation with its original version before
updating the checkout, or keep it in a separate checkout with its own bin
directory. A manifest-based installation can also use the installed
`inflight uninstall` helper as described [below](#preview-and-remove).
Do not point two installations at the same command path.

## Python reference

The remaining instructions apply only to the Python distribution, including
its backend plugins and in-process Hermes integration. For comparisons without
installing anything, run `./bin/inflight-python` from the checkout.

Use a local checkout, a POSIX shell and Python 3.9+ with `venv`. No root,
network, package download or shell profile edit is needed.

```sh
export INFLIGHT_BIN_DIR="$HOME/.local/agent-inflight-python/bin"
./install-python.sh
export PATH="$INFLIGHT_BIN_DIR:$PATH"
inflight doctor
inflight path
inflight check
```

The default install creates the command and initializes a missing tracker.
It does not install skills, plugins, hooks or scheduled jobs, even if an agent
is present. Keep the checkout: the launcher runs its `bin/inflight-python`. Update
the checkout in place. Repeating the install does not remove earlier opt-ins.

The installer uses the same [tracker resolution](reference.md) as `inflight path`.
This can select a Hermes home. To keep the data separate, export
`INFLIGHT_HOME="$HOME/.agent-inflight"` before installing and in each shell or
agent using the tracker. `INFLIGHT_FILE` overrides the complete tracker path.
`INFLIGHT_BIN_DIR` changes the command directory. Use the same absolute paths
for install, diagnostics and removal. If the active tracker changes, the
installed `doctor` and `uninstall` commands refuse to act and print both
paths. Restore the original settings before retrying. An existing tracker must
be a readable, writable UTF-8 file, not a link or directory. Choose a tracker
path distinct from the `inflight-state` directory and the `inflight` launcher.

The command links to `inflight-state/inflight` beside the tracker. It uses
`inflight-state/venv` for [backend packages](extending.md). If bundled pip
is unavailable the installer retries without pip. If the venv later disappears,
the launcher warns and falls back to `python3` without those packages.
`inflight doctor` checks the interpreter and `pyvenv.cfg`. If that file is
missing, linked or changed, reinstalling stops rather than overwriting the
environment. Extra backend packages alone do not make the install unhealthy.

## Update from 2.0

If your launcher still runs the old Python `bin/inflight`, do not update that
checkout in place with the native launcher. Stop your agents, review the old
installation and use its own uninstall script before switching versions.

A 2.0 install has no manifest, so `inflight doctor` and `inflight uninstall`
report that there is none, and `./install-python.sh` leaves the existing command
alone. To use them, reinstall once. From the old 2.0 checkout, then the new
checkout containing `install-python.sh`:

```sh
./uninstall.sh      # in the 2.0 checkout; keeps the tracker, archive and sessions
# Switch to the new checkout before continuing.
./install-python.sh # add --hermes if you use the Hermes plugin
inflight doctor
```

The 2.0 script also removes the private Python environment, the offline Hermes
skill copy and the trim script. Reinstall [backend packages](extending.md)
afterwards. Add the skill again with `npx skills` if you want it, and the trim
script with `--hermes-cron`.

If you already use a native plugin, update its copy after the checkout:

```sh
claude plugin update agent-inflight@inflight-local
codex plugin add agent-inflight@inflight-local
```

## Optional Hermes integration

With an existing `HERMES_HOME` (default `~/.hermes`), run:

```sh
./install-python.sh --hermes
```

This adds only the `plugins/agent-inflight` link to the checkout's Hermes
plugin. [Enable it in Hermes](../adapters/hermes/README.md) and restart.
The installer never edits `config.yaml` or starts a job. `inflight doctor`
checks the local installation, not whether a host loaded its plugin.

Older invocations still work:

- `--no-skill --no-plugin` installs just the CLI and tracker.
- `--no-skill` links the plugin when Hermes is present. `--no-plugin` alone
  copies `SKILL.md` instead, unless a shared `skills/inflight-tracker/SKILL.md`
  already exists.
- `--hermes-cron` keeps the legacy plugin and skill defaults and copies
  `scripts/inflight-trim.sh`. Add both negative flags for the script alone,
  or combine `--hermes --hermes-cron` for the plugin and script without a skill.

## Preview and remove

**Remove host integrations first.** Uninstall Claude Code and Codex plugins
with each host's native commands. Remove any manually registered hooks,
externally installed skills and scheduled trim job separately. Disable
`agent-inflight` in Hermes. The CLI does not manage those settings.

```sh
inflight uninstall           # preview only
inflight uninstall --apply   # recheck and remove
```

The equivalent checkout commands are `./uninstall-python.sh` and
`./uninstall-python.sh --apply`. The installed launcher includes a local helper for
`doctor` and `uninstall`, so both work without the original checkout as long
as the launcher, helper and `python3` remain available.

The private `inflight-state/install.json` (0600) records paths and fingerprints
for newly created items only. Removal validates the destinations against the
current installation settings and checks file identity, mode, contents and link
targets. A modified venv, including one with added packages, stays intact.
`--apply` removes the manifest and unchanged items, leaving changed items for
manual review. The tracker, archive, sessions, settings, logs, checkout and
shared parent directories stay in place.

Without a manifest, removal does nothing. A malformed, unsafe or mismatched
manifest stops removal. The installer refuses to replace unowned destinations,
including legacy launchers and venvs. Inspect and back up those paths before
moving them aside; do not remove the entire state directory. If a command is
broken, use `./bin/inflight-python doctor` from a checkout with the same settings.
