"""Trip-level features built on top of offers and flights.

- anywhere.py: "jadę gdziekolwiek" — budget + dates -> top 3 trips with reasons
- diy.py: flight + hotel vs package (break-even hotel budget, never invented hotel prices)
- risk.py: seasonal weather/sea risks (khamsin, jellyfish, heat, hurricanes) + MSZ status
- hotel_check.py: one-click links (reviews, tourist photos, beach map) + own notes/ratings
- purchases.py: "Kupiłem" — keep tracking the price after purchase
- weekly.py: Sunday Telegram report
- itinerary.py: AI day plan, excursions and packing list for one offer (rules without Gemini)

State lives in app_settings (JSON), so this package needs no migration.
"""
