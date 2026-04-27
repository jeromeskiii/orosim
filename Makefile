PYTHON ?= python3
VENV ?= .venv
VENV_PYTHON := $(VENV)/bin/python
VENV_PIP := $(VENV)/bin/pip
LOCKFILE ?= requirements-dev.lock.txt
SAMPLE_JSON ?= sample_results.json

.PHONY: setup sync lock test run help

help:
	@printf "Targets:\n"
	@printf "  make setup  Create .venv and install dependencies\n"
	@printf "  make sync   Install from lockfile when present, otherwise from pyproject\n"
	@printf "  make lock   Refresh %s from the current .venv\n" "$(LOCKFILE)"
	@printf "  make run    Execute a sample simulation into %s\n" "$(SAMPLE_JSON)"
	@printf "  make test   Run the test suite in .venv\n"

$(VENV_PYTHON):
	$(PYTHON) -m venv $(VENV)

setup: $(VENV_PYTHON)
	$(MAKE) sync

sync:
	if [ -f "$(LOCKFILE)" ]; then \
		$(VENV_PIP) install -r "$(LOCKFILE)"; \
		$(VENV_PIP) install --no-deps --no-build-isolation -e .; \
	else \
		$(VENV_PIP) install -e ".[test]"; \
	fi

lock: $(VENV_PYTHON)
	$(VENV_PIP) freeze --exclude-editable | LC_ALL=C sort > "$(LOCKFILE)"

run:
	$(VENV_PYTHON) -m orosim.cli simulate "Sample battalion assembly area" \
		--troops 5000 --area 4 --bombs 2 \
		--delivery tactical_fighter --terrain open \
		--mc-sims 2000 --json "$(SAMPLE_JSON)"

test:
	$(VENV_PYTHON) -m pytest tests/ -v
