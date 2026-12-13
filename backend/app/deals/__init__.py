"""Deal detection: one deterministic engine for "is this a real deal?".

- engine.py      Deal Score v2 (docs/deal-model.md): seasonally adjusted market percentile +
                 robust z, time-weighted own history, Omnibus-style fake-promo check
- stats.py       robust statistics (MAD, modified z, median CI, step-function TWAP, Dirichlet)
- variant.py     variant identity + product fingerprint (product change != price drop)
- calendar_pl.py Polish school calendar (ferie by voivodeship, holidays)
- seasonality.py season multipliers, hotel fixed-effects estimate shrunk to priors
- forecast.py    7-day P(drop/rise/gone) and the buy-now / wait rule
- refresh.py     re-check frequency by days to departure
- backtest.py    walk-forward backtest on stored history
- validation.py  sanity checks an offer must pass before it can trigger an alert
- best_time.py   how prices of tracked offers moved as departure got closer
- last_minute.py best validated departures in the next days
- alerts.py      Telegram alerts for watched offers and saved searches
"""
