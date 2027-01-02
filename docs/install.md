# Install and remove agent-inflight

## Native CLI

From a checkout with Blood 0.0.30, Clang 18+ (Apple Clang 17+), Make and SQLite development files:

```sh
make
make install PREFIX="$HOME/.local"
export PATH="$HOME/.local/bin:$PATH"
inflight --version
inflight path
inflight init
inflight doctor
```

`./install.sh` runs `make install`. A failed build stops installation; there
is no Python fallback. Neither command activates host integrations or needs
Python. `inflight --version` identifies the Blood build. The executable works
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

`uninstall.sh` removes only a regular file identical to the checkout's built
binary. For Python launcher symlinks, use `./uninstall-python.sh` instead.
Preview and remove the old binary **before** rebuilding to upgrade. If the build is
gone, review the installed command manually. Keep the tracker, archive and
state directory. The installer never replaces an existing command.

## Upgrading to 3.0.0

The published 2.1.0 CLI used Python. A 2.1.1 source installation could
have installed either Blood or Python. Version 3.0.0 runs all tracker
commands in Blood, even through the optional Python host launcher.

1. In each host, record `command -v inflight`, `inflight --version` and
   `inflight path`. Stop agents, hooks and scheduled writers. Back up the
   tracker, archive and state directory. Older writers do not maintain
   correction and receipt data.
2. Keep the old checkout intact. Its Python launcher treats `bin/inflight`
   as Python source; replacing that file in place breaks the launcher.
   [Preview removal](#preview-and-remove) with the original installation
   before switching. For an old native binary, use its matching build and
   removal script. Alternatively leave the old installation inactive and
   use a separate checkout and prefix.
3. From the 3.0.0 checkout, choose a fresh native prefix. For example:

   ```sh
   unset INFLIGHT_BIN_DIR INFLIGHT_NATIVE
   make install PREFIX="$HOME/.local/agent-inflight-3"
   export INFLIGHT_NATIVE="$HOME/.local/agent-inflight-3/bin/inflight"
   export PATH="$HOME/.local/agent-inflight-3/bin:$PATH"
   inflight --version
   inflight --help
   inflight path
   inflight check
   ```

4. Confirm the tracker path matches the original before resuming. Keep
   the Python host command in a [different bin directory](#python-reference)
   if needed. Update cached plugins, skills and hook paths together. Restart
   each host with the intended environment and repeat the checks there.
   Do not leave older writers running against the shared tracker.

**Stale builds:** look for `inbox`, `pending` and `--preflight` in help,
not just the word `Blood` in the version. Rebuild with `make build` after
updating a checkout. A copied installation does not update with it.
`INFLIGHT_NATIVE` pins one executable, even if stale. Without an override
the checkout launcher can use a capable installed build for recovery
commands while older commands and hooks still use the checkout build.
Align both or pin the same current binary in every host.

## Python reference

The Python launcher manages host integrations. It handles `adapter`, `plugin`,
`doctor` and `uninstall` locally. Tracking, ownership, audit, recovery,
briefs and hooks run the same Blood CLI as `./bin/inflight`. Python backend
packages and allowlists are preserved, but native `sessions` does not load
Python entry points. Use `./bin/inflight-python plugin sessions [--json] [--children]`
or the installed host command `inflight plugin sessions` to see the Python
backend report. That report does not determine native ownership or recovery.

Build with `make` before running `./install-python.sh`, or set `INFLIGHT_NATIVE`
to the absolute path of an installed Blood executable in the installer and
each host. An invalid override is an error, never a request to try another
command. Without an override the launcher checks the checkout build and
searches `INFLIGHT_BIN_DIR`, `$PREFIX/bin` (default `~/.local/bin`) and
`PATH` for native installations, preferring recovery-capable commands
as described [above](#upgrading-to-300). If none is available, tracker
commands fail and hooks let the host continue.

Use a local checkout, a POSIX shell and Python 3.9+ with `venv`. No root,
network, package download or shell profile edit is needed.

```sh
make
export INFLIGHT_BIN_DIR="$HOME/.local/agent-inflight-python/bin"
./install-python.sh
export PATH="$INFLIGHT_BIN_DIR:$PATH"
inflight doctor
inflight path
inflight check
```

This explicit host install creates a separate command and uses Blood to
initialize a missing tracker. Keep the native and Python commands in different
bin directories.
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
