# risk-averse

Project documentation and analysis for the Kalshi 15-minute combo bot.

## Documentation site

The site is a dependency-free static build generated from `documentation/`:

```bash
python3 site/build.py
python3 -m http.server 8000 --directory site/dist
```

Then open `http://localhost:8000`.

The `kalshi-bot/` directory is intentionally kept as its own nested Git repository;
the root repository tracks the documentation, backtest code, and generated site.
