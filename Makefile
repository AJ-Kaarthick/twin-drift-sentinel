.PHONY: install prepare-data prepare-synthetic benchmark test-api test-web dev-api dev-web

API_DIR := apps/api
WEB_DIR := apps/web
VENV := $(API_DIR)/.venv
PYTHON := $(VENV)/bin/python
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff
UVICORN := $(VENV)/bin/uvicorn

install:
	python3 -m venv $(VENV)
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e "$(API_DIR)[dev]"
	cd $(WEB_DIR) && npm install

prepare-data:
	$(PYTHON) scripts/prepare_dataset.py

prepare-synthetic:
	$(PYTHON) scripts/prepare_dataset.py --synthetic

benchmark:
	$(PYTHON) benchmarks/run_benchmarks.py --persist-db

test-api:
	cd $(API_DIR) && $(CURDIR)/$(PYTEST)
	$(RUFF) check apps/api/src apps/api/tests scripts benchmarks

test-web:
	cd $(WEB_DIR) && npm run build

dev-api:
	cd $(API_DIR) && $(CURDIR)/$(UVICORN) src.main:app --reload --timeout-graceful-shutdown 2 --host 127.0.0.1 --port 8000

dev-web:
	cd $(WEB_DIR) && npm run dev
