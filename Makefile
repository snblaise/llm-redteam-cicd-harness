.PHONY: install test redteam-mock redteam generate baseline

install:
	pip install -r requirements-dev.txt

test:
	python -m pytest -q

redteam-mock:          ## full pipeline offline, no AWS, no cost
	python -m redteam run --provider mock

redteam:               ## real run on Bedrock (needs AWS creds with the harness role)
	python -m redteam run

generate:              ## refresh LLM-generated variants into attacks/generated.lock.yaml
	python -m redteam generate

baseline:              ## promote the latest run to baseline.json
	python -m redteam baseline $$(ls -t results/*.jsonl | head -1)
