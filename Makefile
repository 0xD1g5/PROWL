PY ?= python3.14
VENV ?= .venv

.DEFAULT_GOAL := help
.PHONY: help setup test test-timing lint hooks app coverage-doc screenshots export-public

help:
	@echo "make setup  - create $(VENV) with $(PY) and install the project with dev extras"
	@echo "make test   - run the test suite from $(VENV)"
	@echo "make test-timing - run only the real three-drive timing arm (standalone, nothing else running)"
	@echo "make lint   - ruff check (the three validated engine files are excluded by pyproject)"
	@echo "make app    - build PROWL.app into build/app (ad-hoc signed; drag it to Applications)"
	@echo "make coverage-doc - regenerate docs/field-coverage.md from backend/field_coverage.py"
	@echo "make screenshots - retake the docs screenshots from the harbor-loop generator (ONLY=a.png,b.png OUT=dir)"
	@echo "make hooks  - install the pre-push guard that keeps fixtures/ and capture files off a code host"
	@echo "make export-public EXPORT_DIR=dir - scan the public tree and commit it into the public clone (never pushes)"

setup:
	@command -v $(PY) >/dev/null 2>&1 || { echo "ERROR: $(PY) not found on PATH; the system interpreter is 3.9 and must not be used"; exit 1; }
	$(PY) -m venv $(VENV)
	$(VENV)/bin/python -m pip install -e ".[dev]"
	@$(MAKE) --no-print-directory hooks

# Temp files stay in a gitignored folder in the repo, on this volume. Being inside
# the repository keeps the demo generator's git guard on its "ignored" path.
TEST_TMP := $(CURDIR)/.pytest-tmp

test:
	rm -rf "$(TEST_TMP)" && mkdir -p "$(TEST_TMP)"
	TMPDIR="$(TEST_TMP)" $(VENV)/bin/python -m pytest --basetemp="$(TEST_TMP)/bt" --ignore=tests/real/test_real_compare_budget.py

# D-672: the real three-drive timing arm runs alone; in-suite load adds ~25-30 ms.
# WR-04: tests/conftest.py collects it only under PROWL_TIMING=1, and it keeps its own
# temp folder so it never wipes a running `make test`'s basetemp.
TEST_TIMING_TMP := $(CURDIR)/.pytest-tmp-timing

test-timing:
	rm -rf "$(TEST_TIMING_TMP)" && mkdir -p "$(TEST_TIMING_TMP)"
	PROWL_TIMING=1 TMPDIR="$(TEST_TIMING_TMP)" $(VENV)/bin/python -m pytest -s --basetemp="$(TEST_TIMING_TMP)/bt" tests/real/test_real_compare_budget.py

lint:
	$(VENV)/bin/ruff check .

coverage-doc:
	$(VENV)/bin/python scripts/build_field_coverage.py

# D-787: the committed screenshot tooling. Needs a fresh `npm --prefix frontend run build`, Node 22+
# and Google Chrome. ONLY= limits the rows, OUT= redirects the PNGs (default docs/screenshots).
screenshots:
	$(VENV)/bin/python scripts/screenshots.py $(if $(ONLY),--only $(ONLY)) $(if $(OUT),--out $(OUT))

hooks:
	@hooks_dir="$$(git rev-parse --git-path hooks)" || { echo "ERROR: not a git repository; cannot install hooks"; exit 1; }; \
	mkdir -p "$$hooks_dir"; \
	cp scripts/hooks/pre-push "$$hooks_dir/pre-push"; \
	chmod +x "$$hooks_dir/pre-push"; \
	echo "installed $$hooks_dir/pre-push (refuses any push carrying fixtures/ or capture files)"

app:
	scripts/build_app.sh

# D-718/D-790: rebuild the public tree from HEAD, run every publish scan and make one commit
# in the public clone at EXPORT_DIR (outside this repository) with the GitHub noreply identity.
# A scan hit refuses with no commit. It never adds a remote and never pushes.
export-public:
	@test -n "$(EXPORT_DIR)" || { echo "ERROR: set EXPORT_DIR to the public clone (outside this repository)"; exit 1; }
	$(VENV)/bin/python scripts/export_public.py publish "$(EXPORT_DIR)"
