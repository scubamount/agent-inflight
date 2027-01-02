PY ?= python3
BLOOD ?= blood
PREFIX ?= $(HOME)/.local
INFLIGHT_BIN_DIR ?= $(PREFIX)/bin

.PHONY: build install check-blood check-python test check lint eval simulate
# A developer may be running this from an agent with its own session.
unexport PI_SESSION_ID CODEX_SESSION_ID CODEX_THREAD_ID INFLIGHT_SESSION_ID HERMES_SESSION_ID CLAUDE_CODE_SESSION_ID

build: blood/inflight

blood/inflight: $(wildcard blood/*.blood) blood/platform.c
	cd blood && $(BLOOD) build -o inflight

install: build
	@set -eu; dir="$(DESTDIR)$(INFLIGHT_BIN_DIR)"; dst="$$dir/inflight"; \
	mkdir -p "$$dir"; \
	if [ -e "$$dst" ] || [ -L "$$dst" ]; then \
		echo "Refusing to replace $$dst; choose another prefix or remove it first" >&2; exit 1; \
	fi; \
	tmp=$$(mktemp "$$dir/.inflight.XXXXXXXX"); trap 'rm -f "$$tmp"' EXIT; \
	install -m 755 blood/inflight "$$tmp"; ln "$$tmp" "$$dst"; \
	echo "Installed $$dst"

check-blood: build simulate
	cd blood && $(BLOOD) check && $(BLOOD) lint
	cd blood && $(BLOOD) test progress_tests.blood journal_tests.blood audit_tests.blood --engine native
	cd blood && $(PY) test_cli.py
	cd blood && $(PY) test_transfer.py
	cd blood && $(PY) test_handoffs.py
	cd blood && bash audit_cli_tests.sh ./inflight
	$(PY) tests/test_native_adapter.py
	$(PY) tests/test_codex_plugin.py CodexPlugin.test_cached_hooks_match_adapter_and_run
	$(PY) blood/compare_codex.py

check-python: check

# Never pipe these targets: a pipe reports the last command's exit code.
test: build
	env -u PYTHONPATH $(PY) tests/test_inflight.py
	env -u PYTHONPATH $(PY) tests/test_hermes_plugin.py
	env -u PYTHONPATH $(PY) tests/test_site.py
	env -u PYTHONPATH $(PY) tests/test_install.py
	env -u PYTHONPATH $(PY) tests/test_claude_plugin.py
	env -u PYTHONPATH $(PY) tests/test_codex_plugin.py CodexPlugin.test_marketplace_and_skill CodexPlugin.test_cached_python_reference CodexPlugin.test_cached_hooks_with_python_host
	env -u PYTHONPATH $(PY) tests/test_derived.py
	env -u PYTHONPATH $(PY) tests/test_work.py
	env -u PYTHONPATH $(PY) tests/test_brief_v2.py
	env -u PYTHONPATH $(PY) tests/test_hooks.py
	env -u PYTHONPATH $(PY) tests/test_audit.py
	env -u PYTHONPATH $(PY) tests/test_adapter.py
	env -u PYTHONPATH $(PY) tests/test_modern_adapters.py
	env -u PYTHONPATH $(PY) tests/test_extending.py

simulate: build
	$(PY) scripts/simulate-handoffs.py

eval: build
	env -u PYTHONPATH $(PY) scripts/eval-handoffs.py

check: test eval
	sh -n install.sh
	sh -n uninstall.sh
	sh -n install-python.sh
	sh -n uninstall-python.sh
	sh -n bin/inflight
	sh -n adapters/hermes/inflight-trim.sh
	sh -n adapters/codex/inflight
	sh -n adapters/omp/inflight
	sh -n adapters/opencode/inflight
	sh -n scripts/check-mac.sh
	$(PY) -m py_compile adapters/hermes/plugin/__init__.py scripts/parser-parity.py scripts/bench-hooks.py \
		examples/backend-example/src/inflight_backend_example/__init__.py

# Needs ruff + mypy: pip install --require-hashes --no-deps -r requirements-lint.txt
lint:
	$(PY) -m ruff check .
	$(PY) -m mypy
