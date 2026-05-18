.PHONY: install install-tts test lint run run-notts fetch-assets

install:
	pip install -e ".[dev]"

install-tts:
	pip install -e ".[dev,tts]"

fetch-assets:
	python scripts/fetch_assets.py

test:
	pytest tests/ -v --cov=replaycaster --cov-report=term-missing

lint:
	ruff check replaycaster/ tests/
	ruff format --check replaycaster/ tests/

run:
	replaycaster cast $(MATCH_ID) --region $(or $(REGION),americas) --output output.mp4

run-notts:
	replaycaster cast $(MATCH_ID) --region $(or $(REGION),americas) --output output.mp4 --skip-tts
