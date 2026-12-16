PY ?= python3
VENV = .venv
BIN = $(VENV)/bin

.PHONY: help install test lint run demo site clean

help:
	@echo "make install  - create .venv and install skillab-hub with dev extras"
	@echo "make test     - run pytest"
	@echo "make lint     - run ruff"
	@echo "make run      - build the example site and serve it at http://127.0.0.1:8080"
	@echo "make demo     - add the examples to a demo library, search, convert, diff, chat, MCP handshake"

$(BIN)/skillab-hub:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q -e ".[dev]"

install: $(BIN)/skillab-hub

test: install
	$(BIN)/pytest -q

lint: install
	$(BIN)/ruff check .

site: install
	$(BIN)/skillab-hub build-site --examples examples/skills --out dist/site

run: site
	$(BIN)/python -m http.server -d dist/site 8080

demo: install
	rm -rf dist/demo-home
	$(BIN)/skillab-hub --home dist/demo-home add examples/skills
	$(BIN)/skillab-hub --home dist/demo-home search pdf
	$(BIN)/skillab-hub --home dist/demo-home convert pdf-tools --to cursor
	$(BIN)/skillab-hub --home dist/demo-home diff pdf-tools@1.0.0 pdf-tools@1.1.0
	$(BIN)/skillab-hub --home dist/demo-home chat "find me a skill for PDFs"
	@printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
	  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_skills","arguments":{"query":"csv"}}}' \
	  | $(BIN)/skillab-hub --home dist/demo-home mcp | head -c 1200; echo

clean:
	rm -rf dist _site .pytest_cache .ruff_cache
