BLOOD := $(CURDIR)/.tools/blood
export BLOOD_CPU := generic
PYTHON ?= python3.12

.PHONY: demo build test boundaries challenge package test-package

demo: build
	@./smoke.sh
	@cat examples/demo.py
	@./check --cli examples/demo.py || test $$? = 1

$(BLOOD):
	@command -v clang >/dev/null || { echo "Install Clang 16+ first" >&2; exit 1; }
	@set -eu; dir=$$(mktemp -d .blood.XXXXXXXX); trap 'rm -rf "$$dir"' EXIT; \
	curl -fsSL --retry 2 https://github.com/anomalyco/blood/releases/download/v0.0.23/blood-0.0.23-linux-x86_64.tar.gz -o "$$dir/dist"; \
	echo "22bc7b4896607dfc0d69dab91db54416b94367b81646e77d12054f682866ec9a  $$dir/dist" | sha256sum -c -; \
	mkdir "$$dir/tools"; tar xzf "$$dir/dist" -C "$$dir/tools"; mv -T "$$dir/tools" .tools

build: $(BLOOD)
	cd checker && "$(BLOOD)" build --release -o ../check

boundaries: $(BLOOD)
	$(PYTHON) harness/boundaries.py "$(BLOOD)"
	$(PYTHON) harness/test_boundaries.py

test: build boundaries
	cd checker && "$(BLOOD)" check && "$(BLOOD)" lint && "$(BLOOD)" test --release
	$(PYTHON) -m unittest discover -s evidence
	$(PYTHON) -m unittest discover -s evidence/httpx_replay
	./smoke.sh
	$(PYTHON) harness/test_diagnostics.py
	$(PYTHON) harness/reveals.py ./check
	$(PYTHON) harness/test_untyped.py
	$(PYTHON) harness/test_with.py
	$(PYTHON) harness/test_handlers.py
	$(PYTHON) harness/test_containers.py
	$(PYTHON) harness/test_strings.py
	$(PYTHON) harness/test_ordering.py
	$(PYTHON) harness/test_callables.py
	$(PYTHON) harness/test_overloads.py
	$(PYTHON) harness/test_pilot.py
	$(PYTHON) harness/test_modules.py
	$(PYTHON) harness/test_roots.py
	$(PYTHON) harness/test_interfaces.py
	$(PYTHON) harness/test_stub_cycles.py
	$(PYTHON) harness/test_shared_roots.py
	$(PYTHON) harness/test_interface_graph.py

.PHONY: httpx-replay
httpx-replay: build
	$(PYTHON) -m unittest discover -s evidence/httpx_replay
	uv run --isolated --no-project --python 3.12 --with-requirements evidence/httpx_replay/requirements.txt python evidence/httpx_replay/replay.py

challenge: build
	uv run --no-project --python 3.12 --with mypy==1.20.2 --with mypy-extensions==1.1.0 --with pathspec==1.0.0 --with librt==0.8.0 --with typing-extensions==4.15.0 python evidence/challenge.py

.PHONY: crossfile
crossfile: build
	uv run --isolated --no-project --python 3.12 --with-requirements evidence/crossfile/requirements.txt python evidence/crossfile/replay.py

.PHONY: crossfile-matched
crossfile-matched: build
	uv run --isolated --no-project --python 3.12 --with-requirements evidence/crossfile/requirements.txt python evidence/crossfile/matched.py --dump

package:
	bash package.sh

test-package: package
	@set -eu; saved=$$(mktemp); trap 'rm -f "$$saved"' EXIT; \
	cp dist/ploody-linux-x86_64.tar.gz "$$saved"; \
	bash package.sh; cmp "$$saved" dist/ploody-linux-x86_64.tar.gz; \
	echo "Independent archives match"
