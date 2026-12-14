PY := venv/bin/python
DAYS ?= 7

.PHONY: setup fetch coverage test backtest quick live-logs live-check clean-out

setup:            ## create the virtual environment
	python3 -m venv venv
	$(PY) -m pip install -r requirements.txt

fetch:            ## download history: make fetch DAYS=180 (resumes if interrupted)
	$(PY) -m bt.fetch --days $(DAYS)

coverage:         ## what's downloaded, gaps included
	$(PY) -m bt.fetch --coverage

test:             ## offline unit tests
	$(PY) -m unittest discover -s tests

backtest:         ## full run on everything downloaded -> out/report.html
	$(PY) -m bt.run

quick:            ## last 7 days, fewer resamples
	$(PY) -m bt.run --days 7 --bootstrap 50

live-logs:        ## copy the cloud bot's logs (read-only) for validation
	mkdir -p data/live
	gcloud compute scp kalshi-bot:~/kalshi-bot/logs-live/events.jsonl kalshi-bot:~/kalshi-bot/logs-live/snapshots.csv \
	  data/live/ --zone=us-east1-b --project=kalshi-bot-fe982c --quiet --scp-flag="-o LogLevel=ERROR"

live-check:       ## compare backtest picks with the live bot's
	$(PY) -m bt.live_check
