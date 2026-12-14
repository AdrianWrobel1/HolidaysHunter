"""Shared planning (guest link, votes, common favourite) and swipe cards (taste model, queue)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.config import settings
from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.discover.taste import Candidate, Swipe, build_model, order
from app.main import app
from app.models.enrichment import AppSetting
from app.models.offer import Offer
from app.models.together import OfferSwipe, SharedPlan
from app.models.watchlist import OfferWatchlist
from app.services.app_settings_service import PREFERENCES_KEY, UserPreferences
from app.together import service as svc
from app.together.results import ItemInput, tally

BASE = date.today() + timedelta(days=520)


# --- pure: tally ------------------------------------------------------------------------------


def test_tally_agreed_favourite_and_match():
    voters = {"a": "Adrian", "b": "Ania"}
    items = [
        ItemInput("1", "Hotel Kreta", 3000, {"a": 2, "b": 1}),
        ItemInput("2", "Hotel Kos", 2500, {"a": 2, "b": -1}),  # more love, but a veto
        ItemInput("3", "Hotel Rodos", 2800, {"a": 1, "b": 1}),
    ]
    ranked, fav = tally(items, voters)
    assert [t.id for t in ranked] == ["1", "3", "2"]
    assert fav.state == "agreed" and fav.item_id == "1" and "Hotel Kreta" in fav.headline
    assert ranked[0].match and ranked[1].match and not ranked[2].match and ranked[2].veto
    assert "Wszyscy na tak przy 2" in fav.detail


def test_tally_waiting_leading_and_split():
    voters = {"a": "Adrian", "b": "Ania"}
    _, fav = tally([ItemInput("1", "X", 1000)], voters)
    assert fav.state == "waiting"
    # only one person voted so far
    _, fav = tally([ItemInput("1", "X", 1000, {"a": 1})], voters)
    assert fav.state == "leading" and "tylko Adrian" in fav.detail
    # the second voter skipped the leader
    _, fav = tally([ItemInput("1", "X", 1000, {"a": 2}), ItemInput("2", "Y", 900, {"a": 1, "b": 1})], voters)
    assert fav.state == "leading" and fav.item_id == "1" and "Ania" in fav.detail
    # everything vetoed: the least disputed one is named
    _, fav = tally([ItemInput("1", "X", 1000, {"a": 2, "b": -1}), ItemInput("2", "Y", 900, {"a": -1, "b": -1})], voters)
    assert fav.state == "split" and "X" in fav.detail
    # tie on points: cheaper first; unavailable last
    ranked, _ = tally(
        [ItemInput("1", "X", 1000, {"a": 1}), ItemInput("2", "Y", 900, {"a": 1}),
         ItemInput("3", "Z", 100, {"a": 2}, available=False)],
        {"a": "Adrian"},
    )
    assert [t.id for t in ranked] == ["2", "1", "3"]


# --- pure: taste ------------------------------------------------------------------------------


def _feats(country, board="all_inclusive", stars="4★", price="2 500–3 500 zł/os"):
    return {"country": country, "region": "", "board": board, "stars": stars, "price": price,
            "nights": "tydzień", "rating": "opinie 8–9", "month": "lipiec"}


def test_taste_learns_and_explains():
    swipes = [Swipe("like", _feats("Grecja")) for _ in range(4)] + [Swipe("love", _feats("Grecja"))]
    swipes += [Swipe("nope", _feats("Egipt", board="bed_and_breakfast")) for _ in range(5)]
    m = build_model(swipes)
    assert m.weight("country", "Grecja") > 0.5 > -0.5 > m.weight("country", "Egipt")
    assert m.match(_feats("Grecja")) > 70 > 30 > m.match(_feats("Egipt", board="bed_and_breakfast"))
    assert 55 < m.match(_feats("Cypr")) < m.match(_feats("Grecja"))  # unseen country: only the board counts

    def cand(k, country, pct, board="all_inclusive", hotel=None):
        return Candidate(k, _feats(country, board), pct, 300.0, 8.5, hotel or k)

    cands = [cand("g1", "Grecja", 10), cand("e1", "Egipt", 15, board="bed_and_breakfast"),
             cand("g2", "Grecja", 5), cand("g3", "Grecja", 4), cand("c1", "Cypr", 6), cand("t1", "Turcja", 2)]
    out = order(cands, m, limit=5)
    keys = [c.key for c in out]
    assert keys[0] == "g1"
    assert sum(1 for c in out if c.feats["country"] == "Grecja") == 2  # at most 2 per country
    assert out[3].explore and out[3].feats["country"] in ("Cypr", "Turcja")  # 4th card explores
    assert any("Coś nowego" in w for w in out[3].why)
    assert any("Pasuje do Twoich polubień: Grecja" in w for w in out[0].why)
    assert any("10% taniej niż zwykle" in w for w in out[0].why)
    egypt = next(c for c in out if c.key == "e1")
    assert any("Zwykle odrzucasz" in w for w in egypt.why)


def test_cold_start_orders_by_value():
    m = build_model([])
    cands = [Candidate(str(i), _feats(f"K{i}"), pct, None, 8.0, str(i)) for i, pct in enumerate([5, 30, 15])]
    assert [c.key for c in order(cands, m, 3)] == ["1", "2", "0"]


# --- database ---------------------------------------------------------------------------------


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    tag = "tg" + uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        await session.execute(delete(AppSetting).where(AppSetting.key == PREFERENCES_KEY))
        await session.execute(delete(OfferSwipe))
        await session.commit()
        yield session, tag
        await session.rollback()
        await session.execute(delete(SharedPlan))
        await session.execute(delete(OfferSwipe))
        await session.execute(delete(AppSetting).where(AppSetting.key == PREFERENCES_KEY))
        ids = select(Offer.id).where(Offer.external_id.like(f"{tag}%"))
        await session.execute(delete(OfferWatchlist).where(OfferWatchlist.offer_id.in_(ids)))
        await session.execute(delete(Offer).where(Offer.external_id.like(f"{tag}%")))
        await session.commit()


def _offer(tag, hotel, *, country="Grecja", region="Kreta", price=3000, dep=BASE, discount=18.0, meal="all_inclusive"):
    now = datetime.now(UTC)
    return Offer(
        external_id=f"{tag}-{uuid.uuid4().hex}", provider="itaka", title=hotel, country=country, region=region,
        hotel_name=hotel, hotel_stars=4, hotel_rating=8.6, departure_date=dep,
        return_date=dep + timedelta(days=7), duration_nights=7, departure_city="Katowice", adults=2, children=0,
        meal_type=meal, transport_type="flight", price_total=Decimal(price) * 2, price_per_person=Decimal(price),
        offer_url="https://www.itaka.pl/x", image_url="https://img/x.jpg", is_available=True,
        first_seen_at=now, last_seen_at=now, deal_score=70,
        deal_details={"discount_pct": discount, "market_ppn": price / 7 / (1 - discount / 100)},
    )


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_shared_plan_owner_and_guest_flow(ctx, monkeypatch):
    session, tag = ctx
    monkeypatch.setattr(settings, "public_app_url", "https://moj.ts.net:8443/")
    a, b, c = _offer(tag, "Kreta Resort"), _offer(tag, "Kos Palace", region="Kos", price=2500), _offer(tag, "Rodos Inn", region="Rodos")
    session.add_all([a, b, c])
    await session.commit()
    sent = []

    async def fake_send(chat_id, text, **kw):
        sent.append(text)
        return True

    from app.notifications.telegram_bot import telegram_bot_listener
    monkeypatch.setattr(telegram_bot_listener, "send_message", fake_send)

    async with _client() as cl:
        r = await cl.post("/api/together", json={
            "title": "Grecja lipiec", "owner_name": "Adrian", "offer_ids": [str(a.id), str(b.id), str(a.id)]})
        assert r.status_code == 201
        plan = r.json()
        assert plan["items"] == 2 and plan["share_url"] == f"https://moj.ts.net:8443/glosuj/{plan['token']}"
        pid, token = plan["id"], plan["token"]
        plan = (await cl.post(f"/api/together/{pid}/items", json={"offer_id": str(c.id), "note": "blisko plaży"})).json()
        items = {i["view"]["hotel_name"]: i["id"] for i in plan["plan_items"]}
        assert len(items) == 3

        # owner votes
        await cl.put(f"/api/together/{pid}/votes/{items['Kreta Resort']}", json={"value": 2})
        await cl.put(f"/api/together/{pid}/votes/{items['Kos Palace']}", json={"value": 1})
        plan = (await cl.put(f"/api/together/{pid}/votes/{items['Rodos Inn']}", json={"value": -1})).json()
        assert plan["favourite"]["state"] == "leading"

        # guest: open, join, vote
        pub = (await cl.get(f"/api/public/together/{token}")).json()
        assert pub["owner_name"] == "Adrian" and pub["me"] is None and len(pub["items"]) == 3
        assert all(i["offer_id"] is None for i in pub["items"])  # no internal ids for guests
        assert "token" not in pub
        bad = await cl.put(f"/api/public/together/{token}/votes/{items['Kos Palace']}", json={"value": 1})
        assert bad.status_code == 401
        j = (await cl.post(f"/api/public/together/{token}/join", json={"name": "Adrian"})).json()
        assert j["name"] == "Adrian 2"  # names stay distinct
        key = j["voter_key"]
        await cl.patch(f"/api/public/together/{token}/me", json={"name": "Ania"}, headers={"X-Voter-Key": key})
        h = {"X-Voter-Key": key}
        r = await cl.put(f"/api/public/together/{token}/votes/{items['Kreta Resort']}", json={"value": 1, "comment": "ładnie"}, headers=h)
        assert r.status_code == 200 and r.json()["me"]["votes"][items["Kreta Resort"]]["value"] == 1
        assert not sent  # not finished yet
        await cl.put(f"/api/public/together/{token}/votes/{items['Kos Palace']}", json={"value": 2}, headers=h)
        pub = (await cl.put(f"/api/public/together/{token}/votes/{items['Rodos Inn']}", json={"value": -1}, headers=h)).json()
        assert pub["favourite"]["state"] == "agreed" and pub["favourite"]["item_id"] in (items["Kreta Resort"], items["Kos Palace"])
        # Kreta 2+1=3 love 1, Kos 1+2=3 love 1 -> cheaper Kos wins
        assert pub["favourite"]["item_id"] == items["Kos Palace"]
        assert pub["voters"] == ["Adrian", "Ania"]
        assert len(sent) == 1 and "Ania" in sent[0] and "Wspólny faworyt: Kos Palace" in sent[0]
        assert f"https://moj.ts.net:8443/wspolnie/{pid}" in sent[0]
        # changing a vote doesn't ping again
        await cl.put(f"/api/public/together/{token}/votes/{items['Rodos Inn']}", json={"value": 1}, headers=h)
        assert len(sent) == 1

        # bad vote value / unknown item
        assert (await cl.put(f"/api/public/together/{token}/votes/{items['Rodos Inn']}", json={"value": 5}, headers=h)).status_code == 422
        assert (await cl.put(f"/api/public/together/{token}/votes/{uuid.uuid4()}", json={"value": 1}, headers=h)).status_code == 404

        # price drop shows up live
        b.price_per_person = Decimal(2300)
        b.price_total = Decimal(4600)
        await session.commit()
        owner = (await cl.get(f"/api/together/{pid}")).json()
        kos = next(i for i in owner["plan_items"] if i["id"] == items["Kos Palace"])
        assert kos["view"]["price_change_pp"] == -200 and kos["view"]["available"]
        assert set(owner["offers"]) == set(items.values())
        assert [v["name"] for v in owner["voter_list"]] == ["Adrian", "Ania"]

        # close: guests can't vote any more; rotate: old link dead
        await cl.patch(f"/api/together/{pid}", json={"status": "closed", "chosen_item_id": items["Kos Palace"]})
        assert (await cl.put(f"/api/public/together/{token}/votes/{items['Rodos Inn']}", json={"value": 2}, headers=h)).status_code == 409
        new = (await cl.post(f"/api/together/{pid}/rotate-link")).json()
        assert new["token"] != token
        assert (await cl.get(f"/api/public/together/{token}")).status_code == 404

        # remove a guest -> their votes go too
        ania = next(v["id"] for v in new["voter_list"] if v["name"] == "Ania")
        after = (await cl.delete(f"/api/together/{pid}/voters/{ania}")).json()
        assert after["voters"] == 1
        listing = (await cl.get("/api/together")).json()
        assert listing[0]["title"] == "Grecja lipiec" and listing[0]["cover_image"]
        assert (await cl.delete(f"/api/together/{pid}")).status_code == 204


async def test_long_names_stay_distinct_and_fit(ctx):
    session, tag = ctx
    long = "A" * 40
    plan = await svc.create_plan(session, title="T", owner_name="B" * 60)  # display name may be up to 60
    await session.commit()
    assert len(svc.owner_voter(plan).name) <= 40
    first = await svc.join(session, plan, long)
    second = await svc.join(session, plan, long)
    await session.commit()
    assert first.name == long and second.name != long and second.name.endswith(" 2") and len(second.name) <= 40
    async with _client() as cl:  # the UI sends the profile's display name (up to 60 characters)
        r = await cl.post("/api/together", json={"title": "X", "owner_name": "C" * 60})
        assert r.status_code == 201 and r.json()["owner_name"] == "C" * 40
        r = await cl.patch(f"/api/together/{r.json()['id']}", json={"owner_name": "D" * 60})
        assert r.status_code == 200 and r.json()["voter_list"][0]["name"] == "D" * 40


async def test_public_link_needs_no_login_but_rest_does(ctx, monkeypatch):
    session, tag = ctx
    plan = await svc.create_plan(session, title="T", owner_name="A")
    await session.commit()
    monkeypatch.setattr(settings, "auth_disabled", False)
    monkeypatch.setattr(settings, "app_password", "x")
    async with _client() as cl:
        assert (await cl.get(f"/api/public/together/{plan.token}")).status_code == 200
        assert (await cl.get("/api/public/together/zly-token")).status_code == 404
        assert (await cl.get("/api/together")).status_code == 401
        assert (await cl.get(f"/api/public/together/{plan.token}/../../together")).status_code in (401, 404)
        assert (await cl.get("/api/public/other")).status_code == 401


async def test_swipe_queue_learns_and_undo(ctx):
    session, tag = ctx
    prefs = UserPreferences(onboarded=True, home_airports=["Katowice"], date_from=BASE - timedelta(days=2),
                            date_to=BASE + timedelta(days=40), budget_pp_max=5000)
    session.add(AppSetting(key=PREFERENCES_KEY, value=prefs.model_dump(mode="json")))
    offers = [
        _offer(tag, "Grecja A", discount=25), _offer(tag, "Grecja B", discount=12, dep=BASE + timedelta(days=3)),
        _offer(tag, "Grecja C", discount=8, dep=BASE + timedelta(days=5)),
        _offer(tag, "Egipt A", country="Egipt", region="Hurghada", discount=20),
        _offer(tag, "Egipt B", country="Egipt", region="Hurghada", discount=15, dep=BASE + timedelta(days=6)),
        _offer(tag, "Turcja A", country="Turcja", region="Antalya", discount=10),
        _offer(tag, "Drogi", country="Cypr", region="Pafos", price=9000),  # over budget
    ]
    session.add_all(offers)
    await session.commit()
    by = {o.hotel_name: o for o in offers}
    async with _client() as cl:
        q = (await cl.get("/api/discover/queue", params={"limit": 10})).json()
        names = [c["offer"]["hotel_name"] for c in q["cards"]]
        assert "Drogi" not in names and names[0] == "Grecja A"
        assert q["swipes"] == 0 and any("Katowice" in f for f in q["filters"])
        assert any("25% taniej" in w for w in q["cards"][0]["why"])

        r = (await cl.post("/api/discover/swipe", json={"offer_id": str(by["Egipt A"].id), "decision": "nope"})).json()
        assert r["swipes"] == 1
        await cl.post("/api/discover/swipe", json={"offer_id": str(by["Grecja A"].id), "decision": "love"})
        watched = (await session.execute(select(OfferWatchlist).where(OfferWatchlist.offer_id == by["Grecja A"].id))).scalars().all()
        assert len(watched) == 1

        q = (await cl.get("/api/discover/queue", params={"limit": 10})).json()
        names = [c["offer"]["hotel_name"] for c in q["cards"]]
        assert "Grecja A" not in names and "Egipt A" not in names
        assert "Egipt B" in names  # another hotel in the rejected country still gets a chance
        assert q["swipes"] == 2 and q["likes"] == 1


async def test_undo_liked_and_taste(ctx):
    session, tag = ctx
    prefs = UserPreferences(onboarded=True, home_airports=["Katowice"], date_from=BASE - timedelta(days=2),
                            date_to=BASE + timedelta(days=40))
    session.add(AppSetting(key=PREFERENCES_KEY, value=prefs.model_dump(mode="json")))
    a, b = _offer(tag, "Hotel Jeden"), _offer(tag, "Hotel Dwa", country="Egipt", region="Hurghada")
    session.add_all([a, b])
    await session.commit()
    async with _client() as cl:
        await cl.post("/api/discover/swipe", json={"offer_id": str(a.id), "decision": "like"})
        await cl.post("/api/discover/swipe", json={"offer_id": str(b.id), "decision": "love"})
        liked = (await cl.get("/api/discover/liked")).json()
        assert [x["hotel_name"] for x in liked] == ["Hotel Dwa", "Hotel Jeden"]
        undo = (await cl.post("/api/discover/undo")).json()
        assert undo["decision"] == "love" and undo["offer"]["hotel_name"] == "Hotel Dwa"
        assert (await session.execute(select(OfferWatchlist).where(OfferWatchlist.offer_id == b.id))).first() is None
        names = [c["offer"]["hotel_name"] for c in (await cl.get("/api/discover/queue")).json()["cards"]]
        assert names == ["Hotel Dwa"]
        t = (await cl.get("/api/discover/taste")).json()
        assert t["swipes"] == 1 and t["likes"] == 1
        sid = liked[1]["swipe_id"]
        assert (await cl.delete(f"/api/discover/liked/{sid}")).status_code == 204
        assert (await cl.get("/api/discover/liked")).json() == []
        assert (await cl.delete("/api/discover/taste")).status_code == 204
        assert (await cl.get("/api/discover/taste")).json()["swipes"] == 0
