"""Deal detection: one deterministic engine for "is this a real deal?".

- engine.py      price vs median of similar offers + the offer's own price history
- validation.py  sanity checks an offer must pass before it can trigger an alert
- best_time.py   how prices of tracked offers moved as departure got closer
- last_minute.py best validated departures in the next days
- alerts.py      Telegram alerts for watched offers and saved searches
"""
