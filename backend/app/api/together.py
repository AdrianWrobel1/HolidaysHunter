"""Shared planning API ("Wybierzmy razem").

Owner endpoints (/api/together) need the normal login. Guest endpoints
(/api/public/together/{token}) are reachable without login: the 128-bit token in the link
is the secret, each guest is identified by a random key kept in their browser and sent
as the X-Voter-Key header, and writes are rate-limited per client and plan.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import OfferResponse
from app.core.auth import client_key
from app.database.session import get_session
from app.models.together import SharedPlan
from app.services.app_settings_service import load_preferences
from app.together import service as svc
from app.together.results import VOTE_LABELS, Favourite, ItemTally

router = APIRouter(prefix="/api/together", tags=["together"])
public_router = APIRouter(prefix="/api/public/together", tags=["together-public"])


# --- schemas ----------------------------------------------------------------------------------


class VoteOut(BaseModel):
    voter_id: str
    name: str
    is_owner: bool
    value: int
    label: str
    comment: str | None = None


class TallyOut(BaseModel):
    rank: int
    points: int
    love: int
    yes: int
    no: int
    voted: int
    missing: list[str]
    match: bool
    veto: bool


class ItemOut(BaseModel):
    id: UUID
    offer_id: UUID | None
    note: str | None
    position: int
    view: dict[str, Any]
    votes: list[VoteOut]
    tally: TallyOut


class FavouriteOut(BaseModel):
    state: str
    item_id: str | None
    headline: str
    detail: str


class VoterOut(BaseModel):
    id: UUID
    name: str
    is_owner: bool
    voted: int


class PlanSummary(BaseModel):
    id: UUID
    title: str
    status: str
    is_open: bool
    created_at: datetime
    closes_at: datetime | None
    items: int
    voters: int
    favourite: FavouriteOut
    offer_ids: list[UUID]
    cover_image: str | None = None


class PlanOut(PlanSummary):
    note: str | None
    owner_name: str
    token: str
    share_url: str | None
    chosen_item_id: UUID | None
    plan_items: list[ItemOut]
    voter_list: list[VoterOut]
    # owner only: the full offer (badges, value, forecast) for each candidate
    offers: dict[str, OfferResponse] = {}


class PublicPlanOut(BaseModel):
    title: str
    note: str | None
    owner_name: str
    status: str
    is_open: bool
    closes_at: datetime | None
    chosen_item_id: UUID | None
    items: list[ItemOut]
    favourite: FavouriteOut
    voters: list[str]
    me: dict[str, Any] | None = None


def _owner_name(v: str | None) -> str | None:
    # the profile's display name may be 60 characters; a voter name is at most 40
    return " ".join(v.split())[:40] if v else v


class CreatePlanIn(BaseModel):
    title: str = Field("Nasze wakacje", max_length=120)
    note: str | None = Field(None, max_length=1000)
    owner_name: str | None = Field(None, max_length=60)
    offer_ids: list[UUID] = Field(default_factory=list, max_length=svc.MAX_ITEMS)
    closes_at: datetime | None = None

    @field_validator("owner_name")
    @classmethod
    def _fit_owner_name(cls, v: str | None) -> str | None:
        return _owner_name(v)


class UpdatePlanIn(BaseModel):
    title: str | None = Field(None, max_length=120)
    note: str | None = Field(None, max_length=1000)
    owner_name: str | None = Field(None, max_length=60)
    status: str | None = Field(None, pattern="^(open|closed)$")
    closes_at: datetime | None = None
    clear_closes_at: bool = False
    chosen_item_id: UUID | None = None
    clear_chosen: bool = False

    @field_validator("owner_name")
    @classmethod
    def _fit_owner_name(cls, v: str | None) -> str | None:
        return _owner_name(v)


class AddItemIn(BaseModel):
    offer_id: UUID
    note: str | None = Field(None, max_length=300)


class ItemNoteIn(BaseModel):
    note: str | None = Field(None, max_length=300)
    position: int | None = Field(None, ge=0, le=100)


class VoteIn(BaseModel):
    # None removes the vote
    value: int | None = Field(None, description="2 = bardzo chcę, 1 = tak, -1 = nie")
    comment: str | None = Field(None, max_length=300)


class JoinIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)


# --- builders ---------------------------------------------------------------------------------


def _fav(f: Favourite) -> FavouriteOut:
    return FavouriteOut(state=f.state, item_id=f.item_id, headline=f.headline, detail=f.detail)


def _tally(t: ItemTally) -> TallyOut:
    return TallyOut(
        rank=t.rank, points=t.points, love=t.love, yes=t.yes, no=t.no, voted=t.voted,
        missing=t.missing, match=t.match, veto=t.veto,
    )


def _items(plan: SharedPlan) -> tuple[list[ItemOut], Favourite]:
    tallies, fav = svc.plan_tally(plan)
    names = {v.id: v for v in plan.voters}
    out = []
    for it in plan.items:
        votes = [
            VoteOut(
                voter_id=str(v.voter_id), name=names[v.voter_id].name,
                is_owner=names[v.voter_id].is_owner, value=v.value,
                label=VOTE_LABELS.get(v.value, ""), comment=v.comment,
            )
            for v in sorted(it.votes, key=lambda v: v.created_at or datetime.min)
            if v.voter_id in names
        ]
        out.append(
            ItemOut(
                id=it.id, offer_id=it.offer_id, note=it.note, position=it.position,
                view=svc.live_view(it), votes=votes, tally=_tally(tallies[str(it.id)]),
            )
        )
    out.sort(key=lambda i: i.tally.rank)
    return out, fav


def _summary_fields(plan: SharedPlan, fav: Favourite) -> dict:
    active = {v.voter_id for it in plan.items for v in it.votes}
    cover = next(((it.snapshot or {}).get("image_url") for it in plan.items if (it.snapshot or {}).get("image_url")), None)
    return dict(
        id=plan.id, title=plan.title, status=plan.status, is_open=svc.is_open(plan),
        created_at=plan.created_at, closes_at=plan.closes_at, items=len(plan.items),
        voters=len(active), favourite=_fav(fav),
        offer_ids=[it.offer_id for it in plan.items if it.offer_id], cover_image=cover,
    )


def plan_out(plan: SharedPlan) -> PlanOut:
    items, fav = _items(plan)
    voted = {}
    for it in plan.items:
        for v in it.votes:
            voted[v.voter_id] = voted.get(v.voter_id, 0) + 1
    return PlanOut(
        **_summary_fields(plan, fav),
        note=plan.note, owner_name=plan.owner_name, token=plan.token,
        share_url=svc.share_url(plan), chosen_item_id=plan.chosen_item_id,
        plan_items=items,
        voter_list=[
            VoterOut(id=v.id, name=v.name, is_owner=v.is_owner, voted=voted.get(v.id, 0))
            for v in plan.voters
        ],
        offers={
            str(it.id): OfferResponse.model_validate(it.offer) for it in plan.items if it.offer is not None
        },
    )


def public_out(plan: SharedPlan, voter_key: str | None) -> PublicPlanOut:
    items, fav = _items(plan)
    me = svc.voter_by_key(plan, voter_key)
    # guests see first names and votes, never other guests' keys or internal ids
    for item in items:
        item.offer_id = None
    return PublicPlanOut(
        title=plan.title, note=plan.note, owner_name=plan.owner_name, status=plan.status,
        is_open=svc.is_open(plan), closes_at=plan.closes_at, chosen_item_id=plan.chosen_item_id,
        items=items, favourite=_fav(fav),
        voters=[v.name for v in plan.voters if any(vt.voter_id == v.id for it in plan.items for vt in it.votes)],
        me=(
            {
                "voter_id": str(me.id),
                "name": me.name,
                "votes": {
                    str(it.id): {"value": v.value, "comment": v.comment}
                    for it in plan.items for v in it.votes if v.voter_id == me.id
                },
            }
            if me
            else None
        ),
    )


def _raise(e: svc.PlanError) -> None:
    raise HTTPException(status_code=e.status, detail=e.detail) from e


# --- owner ------------------------------------------------------------------------------------


@router.get("", response_model=list[PlanSummary])
async def list_plans(session: AsyncSession = Depends(get_session)):
    plans = (
        await session.execute(select(SharedPlan).order_by(SharedPlan.created_at.desc()))
    ).scalars().all()
    out = []
    for p in plans:
        _, fav = svc.plan_tally(p)
        out.append(PlanSummary(**_summary_fields(p, fav)))
    return out


@router.post("", response_model=PlanOut, status_code=201)
async def create_plan(body: CreatePlanIn, session: AsyncSession = Depends(get_session)):
    owner = body.owner_name or ((await load_preferences(session)).display_name or "")[:40] or "Organizator"
    try:
        plan = await svc.create_plan(
            session, title=body.title, owner_name=owner, note=body.note,
            offer_ids=list(dict.fromkeys(body.offer_ids)), closes_at=body.closes_at,
        )
    except svc.PlanError as e:
        _raise(e)
    await session.commit()
    return plan_out(await svc.reload(session, plan))


@router.get("/{plan_id}", response_model=PlanOut)
async def get_plan(plan_id: UUID, session: AsyncSession = Depends(get_session)):
    try:
        return plan_out(await svc.get_plan(session, plan_id))
    except svc.PlanError as e:
        _raise(e)


@router.patch("/{plan_id}", response_model=PlanOut)
async def update_plan(plan_id: UUID, body: UpdatePlanIn, session: AsyncSession = Depends(get_session)):
    try:
        plan = await svc.get_plan(session, plan_id)
        if body.title is not None:
            plan.title = body.title.strip() or plan.title
        if body.note is not None:
            plan.note = body.note.strip() or None
        if body.owner_name is not None and body.owner_name.strip():
            plan.owner_name = body.owner_name.strip()
            svc.owner_voter(plan).name = plan.owner_name
        if body.status is not None:
            plan.status = body.status
        if body.clear_closes_at:
            plan.closes_at = None
        elif body.closes_at is not None:
            plan.closes_at = body.closes_at
        if body.clear_chosen:
            plan.chosen_item_id = None
        elif body.chosen_item_id is not None:
            svc.find_item(plan, body.chosen_item_id)
            plan.chosen_item_id = body.chosen_item_id
    except svc.PlanError as e:
        _raise(e)
    await session.commit()
    return plan_out(await svc.reload(session, plan))


@router.delete("/{plan_id}", status_code=204)
async def delete_plan(plan_id: UUID, session: AsyncSession = Depends(get_session)):
    try:
        plan = await svc.get_plan(session, plan_id)
    except svc.PlanError as e:
        _raise(e)
    await session.delete(plan)
    await session.commit()
    return Response(status_code=204)


@router.post("/{plan_id}/rotate-link", response_model=PlanOut)
async def rotate_link(plan_id: UUID, session: AsyncSession = Depends(get_session)):
    """New link; the old one stops working (votes stay)."""
    try:
        plan = await svc.get_plan(session, plan_id)
    except svc.PlanError as e:
        _raise(e)
    plan.token = svc.new_token()
    await session.commit()
    return plan_out(await svc.reload(session, plan))


@router.post("/{plan_id}/items", response_model=PlanOut)
async def add_item(plan_id: UUID, body: AddItemIn, session: AsyncSession = Depends(get_session)):
    try:
        plan = await svc.get_plan(session, plan_id)
        await svc.add_item(session, plan, body.offer_id, body.note)
    except svc.PlanError as e:
        _raise(e)
    await session.commit()
    return plan_out(await svc.reload(session, plan))


@router.patch("/{plan_id}/items/{item_id}", response_model=PlanOut)
async def update_item(
    plan_id: UUID, item_id: UUID, body: ItemNoteIn, session: AsyncSession = Depends(get_session)
):
    try:
        plan = await svc.get_plan(session, plan_id)
        item = svc.find_item(plan, item_id)
    except svc.PlanError as e:
        _raise(e)
    if body.note is not None:
        item.note = body.note.strip() or None
    if body.position is not None:
        item.position = body.position
    await session.commit()
    return plan_out(await svc.reload(session, plan))


@router.delete("/{plan_id}/items/{item_id}", response_model=PlanOut)
async def remove_item(plan_id: UUID, item_id: UUID, session: AsyncSession = Depends(get_session)):
    try:
        plan = await svc.get_plan(session, plan_id)
        item = svc.find_item(plan, item_id)
    except svc.PlanError as e:
        _raise(e)
    if plan.chosen_item_id == item.id:
        plan.chosen_item_id = None
    plan.items.remove(item)
    await session.delete(item)
    await session.commit()
    return plan_out(await svc.reload(session, plan))


@router.put("/{plan_id}/votes/{item_id}", response_model=PlanOut)
async def owner_vote(
    plan_id: UUID, item_id: UUID, body: VoteIn, session: AsyncSession = Depends(get_session)
):
    try:
        plan = await svc.get_plan(session, plan_id)
        await svc.cast_vote(session, plan, svc.owner_voter(plan), item_id, body.value, body.comment)
    except svc.PlanError as e:
        _raise(e)
    await session.commit()
    return plan_out(await svc.reload(session, plan))


@router.delete("/{plan_id}/voters/{voter_id}", response_model=PlanOut)
async def remove_voter(plan_id: UUID, voter_id: UUID, session: AsyncSession = Depends(get_session)):
    """Remove a guest and their votes (e.g. a link that reached the wrong person)."""
    try:
        plan = await svc.get_plan(session, plan_id)
    except svc.PlanError as e:
        _raise(e)
    voter = next((v for v in plan.voters if v.id == voter_id and not v.is_owner), None)
    if voter is None:
        raise HTTPException(status_code=404, detail="Nie ma takiej osoby.")
    plan.voters.remove(voter)
    await session.delete(voter)
    await session.commit()
    return plan_out(await svc.reload(session, plan))


# --- guests (no login) ------------------------------------------------------------------------


def _limit(request: Request, token: str) -> None:
    if not svc.public_write_limiter.hit(f"{client_key(request)}|{token}"):
        raise HTTPException(status_code=429, detail="Za dużo zmian naraz. Spróbuj za kilka minut.")


@public_router.get("/{token}", response_model=PublicPlanOut)
async def public_plan(
    token: str,
    x_voter_key: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
):
    try:
        plan = await svc.plan_by_token(session, token)
    except svc.PlanError as e:
        _raise(e)
    return public_out(plan, x_voter_key)


@public_router.post("/{token}/join")
async def public_join(
    token: str, body: JoinIn, request: Request, session: AsyncSession = Depends(get_session)
):
    """Start voting under a name. Returns the key the browser keeps (X-Voter-Key)."""
    _limit(request, token)
    try:
        plan = await svc.plan_by_token(session, token)
        voter = await svc.join(session, plan, body.name)
    except svc.PlanError as e:
        _raise(e)
    await session.commit()
    return {"voter_key": voter.voter_key, "name": voter.name}


@public_router.patch("/{token}/me")
async def public_rename(
    token: str,
    body: JoinIn,
    request: Request,
    x_voter_key: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
):
    _limit(request, token)
    try:
        plan = await svc.plan_by_token(session, token)
        voter = svc.voter_by_key(plan, x_voter_key)
        if voter is None:
            raise svc.PlanError(401, "Najpierw wpisz imię.")
        voter.name = svc.clean_name(body.name)
    except svc.PlanError as e:
        _raise(e)
    await session.commit()
    return {"name": voter.name}


@public_router.put("/{token}/votes/{item_id}", response_model=PublicPlanOut)
async def public_vote(
    token: str,
    item_id: UUID,
    body: VoteIn,
    request: Request,
    x_voter_key: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
):
    _limit(request, token)
    try:
        plan = await svc.plan_by_token(session, token)
        voter = svc.voter_by_key(plan, x_voter_key)
        if voter is None:
            raise svc.PlanError(401, "Najpierw wpisz imię.")
        await svc.cast_vote(session, plan, voter, item_id, body.value, body.comment)
    except svc.PlanError as e:
        _raise(e)
    await session.commit()
    plan = await svc.reload(session, plan)
    voter = svc.voter_by_key(plan, x_voter_key)
    if voter is not None:
        await svc.notify_owner(session, plan, voter)
    return public_out(plan, x_voter_key)
