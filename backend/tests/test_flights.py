"""Flights module: API parsing, deal detection, storage, alerts and endpoints (no network)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.config import settings
from app.database.session import async_session_factory
from app.flights import alerts as flight_alerts
from app.flights import places, service
from app.flights.client import Fare, TravelpayoutsClient, booking_url, parse_ticket
from app.flights.deals import RouteStats, evaluate, stats_from_prices, trip_bucket
from app.models.flight import FlightFare, FlightWatch, FlightWatchNotification

TICKET = {
    "origin": "WAW",
    "destination": "BCN",
    "origin_airport": "WMI",
    "destination_airport": "BCN",
    "price": 289,
    "airline": "FR",
    "flight_number": "1234",
    "departure_at": "2027-02-14T06:35:00+01:00",
    "return_at": "2027-02-21T21:10:00+01:00",
    "transfers": 0,
    "return_transfers": 0,
    "duration": 330,
    "duration_to": 165,
    "duration_back": 165,
    "link": "/search/WAW1402BCN21021?t=FR16...",
}


def _future(days: int) -> date:
    return datetime.now(UTC).date() + timedelta(days=days)


# --- Parsing ---------------------------------------------------------------------


def test_parse_ticket_round_trip():
    f = parse_ticket(TICKET)
    assert f is not None
    assert f.origin == "WAW" and f.destination == "BCN"
    assert f.depart_date == date(2027, 2, 14)
    assert f.return_date == date(2027, 2, 21)
    assert f.trip_days == 7
    assert f.price == Decimal("289.00")
    assert f.departure_at.hour == 6
    assert f.duration_minutes == 165
    assert f.key == "WAW-BCN|2027-02-14|2027-02-21"


def test_parse_ticket_rejects_incomplete():
    assert parse_ticket({"origin": "WAW", "destination": "BCN", "price": 100}) is None
    assert parse_ticket({**TICKET, "price": 0}) is None
    assert parse_ticket({**TICKET, "price": None}) is None


def test_booking_url_adds_marker(monkeypatch):
    monkeypatch.setattr(settings, "travelpayouts_marker", "12345")
    url = booking_url(TICKET["link"])
    assert url.startswith("https://www.aviasales.com/search/WAW1402BCN21021?t=")
    assert url.endswith("&marker=12345")
    f = parse_ticket({**TICKET, "link": None})
    assert booking_url(None, f) == "https://www.aviasales.com/search/WAW1402BCN21021?marker=12345"


async def test_client_sends_token_and_parses():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["token"] = request.headers.get("X-Access-Token")
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json={"success": True, "data": [TICKET], "currency": "pln"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        api = TravelpayoutsClient(client=http, token="secret")
        fares = await api.prices_for_dates("WAW", departure_at="2027-02", one_way=False)
    assert seen["token"] == "secret"
    assert seen["params"]["currency"] == "pln"
    assert seen["params"]["one_way"] == "false"
    assert "destination" not in seen["params"]
    assert len(fares) == 1 and fares[0].destination == "BCN"


async def test_grouped_prices_dict_shape():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {"2027-02-14": TICKET, "2027-02-15": {**TICKET, "departure_at": "2027-02-15T10:00:00+01:00"}},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        fares = await TravelpayoutsClient(client=http, token="t").grouped_prices("WAW", "BCN", "2027-02")
    assert sorted(f.depart_date.day for f in fares) == [14, 15]


# --- Deal detection ----------------------------------------------------------------


def test_trip_buckets():
    assert [trip_bucket(d) for d in (0, 2, 7, 14, 21)] == [0, 1, 2, 3, 4]


def test_evaluate_needs_enough_data():
    d = evaluate(300, stats_from_prices([400, 420, 380]))
    assert d.score is None and d.label == "Za mało danych"


def test_evaluate_clear_deal():
    stats = stats_from_prices([500, 510, 490, 520, 480, 505, 495, 515, 500, 498], source="history")
    d = evaluate(300, stats, previous_price=360)
    assert d.discount_pct == pytest.approx(40.0, abs=0.5)
    assert d.label == "Wyjątkowa okazja"
    assert d.score == 98
    assert d.is_lowest
    assert d.drop_pct == pytest.approx(16.7, abs=0.1)
    assert any("taniej niż zwykle" in r for r in d.reasons)


def test_evaluate_noisy_route_is_downgraded():
    # Wide spread: 12% below median is within normal noise -> one tier lower.
    stats = RouteStats(sample_size=20, median=500, p25=350, p75=650, minimum=200)
    d = evaluate(440, stats)
    assert d.discount_pct == pytest.approx(12.0)
    assert d.label == "Dobra cena"


def test_evaluate_expensive_and_too_cheap():
    stats = RouteStats(sample_size=30, median=500, p25=480, p75=520, minimum=450)
    assert evaluate(600, stats).label == "Drożej niż zwykle"
    cheap = evaluate(150, stats)
    assert any(w["code"] == "too_cheap" for w in cheap.warnings)


def test_matches_filters():
    f = parse_ticket(TICKET)
    assert service.matches(f, one_way=False, min_days=5, max_days=10)
    assert not service.matches(f, one_way=True)
    assert not service.matches(f, max_price=200)
    assert service.matches(f, max_price=300, direct=True)
    night = parse_ticket({**TICKET, "departure_at": "2027-02-14T03:10:00+01:00"})
    assert not service.matches(night, avoid_night=True)
    assert not service.matches(parse_ticket({**TICKET, "destination": "KRK"}))


# --- Storage, stats, deals ---------------------------------------------------------------


@pytest.fixture
async def clean_flights(db_session):
    await db_session.execute(delete(FlightWatchNotification))
    await db_session.execute(delete(FlightWatch))
    await db_session.execute(delete(FlightFare))
    await db_session.commit()
    yield db_session


def _base() -> date:
    """First day of the month after next: all test departures share that month."""
    t = _future(0)
    m = t.month + 2
    return date(t.year + (m - 1) // 12, (m - 1) % 12 + 1, 1)


def _fare(dest="BCN", day=20, price=500, trip=7, **kw) -> Fare:
    dep = _base() + timedelta(days=day - 1)
    return Fare(
        origin=kw.pop("origin", "WAW"),
        destination=dest,
        depart_date=dep,
        return_date=dep + timedelta(days=trip) if trip else None,
        price=Decimal(str(price)),
        airline="FR",
        link=f"/search/WAW{dep:%d%m}{dest}1",
        **kw,
    )


async def _seed_history(session, dest="BCN", n=12, base=500):
    """Typical fares observed on past days for departures in the same month."""
    rows = []
    for i in range(n):
        dep = _base() + timedelta(days=i)  # one sample per departure date
        rows.append(
            FlightFare(
                origin="WAW", destination=dest, depart_date=dep, return_date=dep + timedelta(days=7),
                trip_days=7, price=Decimal(base + (i % 4) * 10), transfers=0,
                observed_on=_future(-1 - i), observed_at=datetime.now(UTC) - timedelta(days=1 + i),
                source="collect",
            )
        )
    session.add_all(rows)
    await session.commit()


async def test_save_fares_keeps_daily_minimum(clean_flights):
    s = clean_flights
    await service.save_fares(s, [_fare(price=500)], "collect")
    await service.save_fares(s, [_fare(price=450)], "collect")
    await service.save_fares(s, [_fare(price=480)], "search")
    await s.commit()
    rows = (await s.execute(select(FlightFare))).scalars().all()
    assert len(rows) == 1 and rows[0].price == Decimal("450.00")


async def test_top_deals_uses_history(clean_flights):
    s = clean_flights
    await _seed_history(s)
    # The deal: today's fare well under the ~515 zł median, plus a normal one elsewhere.
    await service.save_fares(s, [_fare(price=299), _fare(dest="ROM", price=400)], "collect")
    await s.commit()
    deals = await service.top_deals(s, ["WAW"], min_score=60)
    assert [d["destination"] for d in deals] == ["BCN"]
    d = deals[0]
    assert d["destination_name"] == "Barcelona" and d["country"] == "Hiszpania"
    assert d["deal"]["typical_price"] == pytest.approx(515, abs=5)
    assert d["deal"]["stats_source"] == "history"
    assert d["booking_url"].startswith("https://www.aviasales.com/search/")


async def test_route_history(clean_flights):
    s = clean_flights
    await _seed_history(s, n=5)
    h = await service.route_history(s, "WAW", "BCN", one_way=False)
    assert h["observations"] == 5
    assert len(h["points"]) == 5
    assert h["min_price"] == 500


# --- Alerts -------------------------------------------------------------------------


async def test_alerts_send_once_then_on_real_drop(clean_flights):
    s = clean_flights
    await _seed_history(s)
    await service.save_fares(s, [_fare(price=320)], "collect")
    s.add(FlightWatch(name="Barcelona tanio", origins=["WAW"], destinations=["BCN"], one_way=False,
                      min_discount_pct=20, direct_only=False, avoid_night=False, is_active=True))
    await s.commit()
    sent: list[str] = []

    async def sender(text):
        sent.append(text)
        return True

    r1 = await flight_alerts.run_flight_alerts(async_session_factory, sender=sender, verify=False)
    assert r1["sent"] == 1
    assert "Barcelona" in sent[0] and "320 zł" in sent[0]
    # Same price again: nothing new.
    r2 = await flight_alerts.run_flight_alerts(async_session_factory, sender=sender, verify=False)
    assert r2["sent"] == 0
    # Price drops by 40 zł (12.5%): alert again.
    async with async_session_factory() as s2:
        await service.save_fares(s2, [_fare(price=280)], "collect")
        await s2.commit()
    r3 = await flight_alerts.run_flight_alerts(async_session_factory, sender=sender, verify=False)
    assert r3["sent"] == 1 and "280 zł" in sent[-1]


async def test_alert_skipped_when_verification_fails(clean_flights, monkeypatch):
    s = clean_flights
    await service.save_fares(s, [_fare(price=150)], "collect")
    s.add(FlightWatch(name="Tanio", origins=["WAW"], destinations=[], one_way=False, max_price=Decimal(200),
                      direct_only=False, avoid_night=False, is_active=True))
    await s.commit()

    async def gone(api, f, accept=None):
        return None

    monkeypatch.setattr(flight_alerts, "verify_fare", gone)
    monkeypatch.setattr(settings, "travelpayouts_token", "t")
    sent = []

    async def sender(text):
        sent.append(text)
        return True

    r = await flight_alerts.run_flight_alerts(async_session_factory, sender=sender, verify=True)
    assert r["sent"] == 0 and not sent


# --- API --------------------------------------------------------------------------------


class FakeApi:
    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def prices_for_dates(self, origin, destination=None, **kw):
        out = []
        for i, (dest, price) in enumerate([("BCN", 300), ("BCN", 350), ("ROM", 250), ("KRK", 90)]):
            dep = _future(20 + i)
            out.append(parse_ticket({**TICKET, "origin": origin, "destination": dest, "price": price,
                                     "departure_at": f"{dep}T09:00:00+01:00",
                                     "return_at": f"{dep + timedelta(days=7)}T18:00:00+01:00"}))
        return out

    async def grouped_prices(self, origin, destination, departure_at, **kw):
        y, m = (int(x) for x in departure_at.split("-"))
        return [
            parse_ticket({**TICKET, "origin": origin, "destination": destination, "price": 200 + d * 10,
                          "departure_at": f"{date(y, m, d)}T09:00:00+01:00", "return_at": None})
            for d in range(1, 11)
        ]


@pytest.fixture
async def api_client(clean_flights, monkeypatch):
    from app.main import app

    monkeypatch.setattr(settings, "travelpayouts_token", "t")
    monkeypatch.setattr(service, "TravelpayoutsClient", FakeApi)
    monkeypatch.setattr(places, "_loaded_at", 1e18)  # no city-name download in tests
    service._search_cache.clear()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_api_disabled_without_token(clean_flights, monkeypatch):
    from app.main import app

    monkeypatch.setattr(settings, "travelpayouts_token", "")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/api/flights/anywhere?origins=WAW")
        assert r.status_code == 503 and "TRAVELPAYOUTS_TOKEN" in r.json()["detail"]
        st = (await c.get("/api/flights/status")).json()
        assert st["enabled"] is False


async def test_api_anywhere_one_per_destination(api_client):
    r = await api_client.get("/api/flights/anywhere", params={"origins": "WAW,KRK", "min_days": 5, "max_days": 10})
    assert r.status_code == 200, r.text
    body = r.json()
    dests = [i["destination"] for i in body["items"]]
    assert dests == ["ROM", "BCN"]  # sorted by price, domestic KRK left out
    assert body["items"][1]["price"] == 300


async def test_api_calendar(api_client):
    month = _future(60).strftime("%Y-%m")
    r = await api_client.get("/api/flights/calendar", params={"origin": "WAW", "destination": "BCN", "month": month})
    assert r.status_code == 200, r.text
    body = r.json()
    priced = [d for d in body["days"] if d["fare"]]
    assert len(priced) == 10
    assert body["days"][0]["cheapest"] is True
    deal = body["days"][0]["fare"]["deal"]
    assert deal["typical_price"] == pytest.approx(255, abs=1)  # median of 210..300
    assert body["days"][-1]["fare"] is None


async def test_api_watch_crud(api_client):
    bad = await api_client.post("/api/flights/watches", json={"origins": ["WAW"]})
    assert bad.status_code == 422
    r = await api_client.post(
        "/api/flights/watches",
        json={"origins": ["waw", "KRK"], "destinations": ["BCN"], "max_price": 400, "avoid_night": True},
    )
    assert r.status_code == 201, r.text
    w = r.json()
    assert w["origins"] == ["WAW", "KRK"] and w["name"].startswith("Warszawa/Kraków → Barcelona")
    lst = (await api_client.get("/api/flights/watches")).json()
    assert len(lst) == 1
    upd = await api_client.put(f"/api/flights/watches/{w['id']}", json={**w, "max_price": 350, "name": "BCN"})
    assert upd.status_code == 200 and upd.json()["max_price"] == 350
    assert (await api_client.get(f"/api/flights/watches/{w['id']}/preview")).status_code == 200
    assert (await api_client.delete(f"/api/flights/watches/{w['id']}")).status_code == 204


def test_found_on_and_gate_from_real_ticket_shape():
    f = parse_ticket({
        **TICKET,
        "gate": "Kiwi.com",
        "link": "/search/WAW0102BCN07021?t=W6180&search_date=10122026&expected_price=378",
    })
    assert f.found_on == date(2026, 12, 10)
    assert f.gate == "Kiwi.com"
    assert parse_ticket(TICKET).found_on is None


async def test_alert_skips_stale_price(clean_flights):
    s = clean_flights
    old = _fare(price=150)
    old.found_on = _future(-6)
    await service.save_fares(s, [old], "collect")
    s.add(FlightWatch(name="Tanio", origins=["WAW"], destinations=[], one_way=False, max_price=Decimal(200),
                      direct_only=False, avoid_night=False, is_active=True))
    await s.commit()
    sent = []

    async def sender(text):
        sent.append(text)
        return True

    r = await flight_alerts.run_flight_alerts(async_session_factory, sender=sender, verify=False)
    assert r["sent"] == 0


async def test_local_departure_time_survives_storage(clean_flights):
    s = clean_flights
    f = parse_ticket(TICKET)  # departs 06:35+01:00
    await service.save_fares(s, [f], "collect")
    await s.commit()
    row = (await s.execute(select(FlightFare))).scalar_one()
    back = service.row_to_fare(row)
    assert back.departure_at.hour == 6 and back.departure_at.utcoffset() == timedelta(hours=1)
    assert service.fare_out(back)["departure_at"].startswith("2027-02-14T06:35:00+01:00")
    assert service.matches(back, avoid_night=True)


def test_anywhere_months_cover_whole_range():
    assert service.months_between(date(2027, 1, 15), date(2027, 5, 15), cap=6) == [
        "2027-01", "2027-02", "2027-03", "2027-04", "2027-05",
    ]


async def test_verify_keeps_only_itineraries_the_watch_accepts():
    f = parse_ticket(TICKET)  # direct, 289 zł
    cheaper_with_stop = parse_ticket({**TICKET, "price": 250, "transfers": 1})
    same_direct = parse_ticket(TICKET)

    class Api:
        async def prices_for_dates(self, *a, **kw):
            return [cheaper_with_stop, same_direct]

    w = FlightWatch(name="x", origins=["WAW"], destinations=["BCN"], one_way=False, direct_only=True,
                    avoid_night=False, max_price=Decimal(400), is_active=True)
    got = await flight_alerts.verify_fare(Api(), f, accept=lambda x: service.matches(x, direct=w.direct_only))
    assert got is not None and got.price == Decimal("289.00") and got.transfers == 0


async def test_direct_variant_kept_next_to_cheaper_connection(clean_flights):
    s = clean_flights
    direct = _fare(price=250)
    with_stop = _fare(price=200, transfers=1)
    await service.save_fares(s, [direct, with_stop], "collect")
    await s.commit()
    rows = {r.variant: r for r in (await s.execute(select(FlightFare))).scalars()}
    assert rows["any"].price == Decimal("200.00") and rows["any"].transfers == 1
    assert rows["direct"].price == Decimal("250.00")
    w = FlightWatch(name="d", origins=["WAW"], destinations=["BCN"], one_way=False, direct_only=True,
                    avoid_night=False, max_price=Decimal(300), is_active=True)
    s.add(w)
    await s.commit()
    hits = await flight_alerts.preview_watch(s, w)
    assert [h["price"] for h in hits] == [250.0]


async def test_same_price_refreshes_observation(clean_flights):
    s = clean_flights
    await service.save_fares(s, [_fare(price=300)], "collect")
    await s.commit()
    first = (await s.execute(select(FlightFare.observed_at))).scalar_one()
    await service.save_fares(s, [_fare(price=300)], "collect")
    await s.commit()
    s.expire_all()
    again = (await s.execute(select(FlightFare.observed_at))).scalar_one()
    assert again > first


async def test_alert_sends_verified_price_after_small_rise(clean_flights, monkeypatch):
    """Verification tolerates +3%; the message must then show the new price, not the old one."""
    s = clean_flights
    await service.save_fares(s, [_fare(price=150)], "collect")
    s.add(FlightWatch(name="Tanio", origins=["WAW"], destinations=[], one_way=False, max_price=Decimal(200),
                      direct_only=False, avoid_night=False, is_active=True))
    await s.commit()

    async def risen(api, f, accept=None):
        return Fare(**{**f.__dict__, "price": Decimal("154.00")})

    monkeypatch.setattr(flight_alerts, "verify_fare", risen)
    monkeypatch.setattr(flight_alerts, "TravelpayoutsClient", FakeApi)
    sent = []

    async def sender(text):
        sent.append(text)
        return True

    r = await flight_alerts.run_flight_alerts(async_session_factory, sender=sender, verify=True)
    assert r["sent"] == 1
    assert "154 zł" in sent[0] and "150 zł" not in sent[0]
    async with async_session_factory() as s2:
        note = (await s2.execute(select(FlightWatchNotification))).scalar_one()
        assert note.last_price == Decimal("154.00")
