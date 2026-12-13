.PHONY: test eval simulate replay clean

test:
	python3 -m unittest discover -s tests -v

eval:
	python3 evals/run_evals.py

simulate:
	python3 -m matching_engine.cli simulate --orders 2000 --log data/events.jsonl

replay:
	python3 -m matching_engine.cli replay --log data/events.jsonl

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf data/events.jsonl
