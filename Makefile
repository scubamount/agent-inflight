PY ?= python3

.PHONY: test check lint eval
# A developer may be running this from an agent with its own session.
unexport PI_SESSION_ID CODEX_SESSION_ID CODEX_THREAD_ID INFLIGHT_SESSION_ID HERMES_SESSION_ID CLAUDE_CODE_SESSION_ID INFLIGHT_LEARNING

# Never pipe these targets: a pipe reports the last command's exit code.
test:
	env -u PYTHONPATH $(PY) tests/test_inflight.py
	env -u PYTHONPATH $(PY) tests/test_hermes_plugin.py
	env -u PYTHONPATH $(PY) tests/test_site.py
	env -u PYTHONPATH $(PY) tests/test_install.py
	env -u PYTHONPATH $(PY) tests/test_claude_plugin.py
	env -u PYTHONPATH $(PY) tests/test_codex_plugin.py
	env -u PYTHONPATH $(PY) tests/test_derived.py
	env -u PYTHONPATH $(PY) tests/test_work.py
	env -u PYTHONPATH $(PY) tests/test_brief_v2.py
	env -u PYTHONPATH $(PY) tests/test_learning.py
	env -u PYTHONPATH $(PY) tests/test_replay.py
	env -u PYTHONPATH $(PY) tests/test_hooks.py
	env -u PYTHONPATH $(PY) tests/test_audit.py
	env -u PYTHONPATH $(PY) tests/test_adapter.py
	env -u PYTHONPATH $(PY) tests/test_modern_adapters.py
	env -u PYTHONPATH $(PY) tests/test_extending.py

eval:
	env -u PYTHONPATH $(PY) scripts/eval-handoffs.py
	env -u PYTHONPATH $(PY) bin/inflight replay --json

check: test eval
	sh -n install.sh
	sh -n uninstall.sh
	sh -n adapters/hermes/inflight-trim.sh
	sh -n adapters/codex/inflight
	sh -n adapters/omp/inflight
	sh -n adapters/opencode/inflight
	$(PY) -m py_compile adapters/hermes/plugin/__init__.py scripts/parser-parity.py scripts/bench-hooks.py \
		examples/backend-example/src/inflight_backend_example/__init__.py

# Needs ruff + mypy: pip install --require-hashes --no-deps -r requirements-lint.txt
lint:
	$(PY) -m ruff check .
	$(PY) -m mypy
