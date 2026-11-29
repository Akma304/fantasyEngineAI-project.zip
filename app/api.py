"""FastAPI layer (thin): `uvicorn app.api:app --reload`  ->  http://127.0.0.1:8000/docs

All logic lives in app/engine; this file only validates input and serialises.
"""
from __future__ import annotations

import os
from typing import Optional

from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .data.entry import EntryError
from .data.loader import LiveDataError
from .engine.core import FantasyEngine

app = FastAPI(title="FANTASY ENGINE AI", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

_engine: Optional[FantasyEngine] = None


def engine() -> FantasyEngine:
    global _engine
    if _engine is None:
        try:
            _engine = FantasyEngine()
        except LiveDataError as exc:                      # FEAI_REQUIRE_LIVE=1 and FPL unreachable
            raise HTTPException(503, str(exc))
    return _engine


@app.get("/healthz")
def healthz():
    return {"ok": True}


class Move(BaseModel):
    out_id: int
    in_id: int


class HitRequest(BaseModel):
    moves: list[Move] = Field(min_length=1)
    free_transfers: int = Field(1, ge=0, le=5)
    horizon: int = Field(5, ge=1, le=10)


class ChipRequest(BaseModel):
    squad_ids: list[int] = Field(min_length=15, max_length=15)
    available_chips: list[str] = ["WC", "FH", "BB", "TC"]
    horizon: int = Field(8, ge=1, le=12)


class SquadRequest(BaseModel):
    squad_ids: list[int] = Field(min_length=15, max_length=15)
    bank: float = Field(0.0, ge=0)
    free_transfers: int = Field(1, ge=0, le=5)
    available_chips: list[str] = ["WC", "FH", "BB", "TC"]
    horizon: int = Field(5, ge=1, le=10)


def _check_ids(ids: list[int]) -> None:
    known = engine().ctx.players
    bad = [i for i in ids if i not in known]
    if bad:
        raise HTTPException(422, f"unknown player ids: {bad}")


@app.get("/api/meta")
def meta():
    return engine().meta()


@app.post("/api/refresh")
def refresh():
    global _engine
    try:
        _engine = FantasyEngine()
    except LiveDataError as exc:
        raise HTTPException(503, str(exc))
    return _engine.meta()


@app.get("/api/players")
def players(q: str = "", pos: Optional[int] = Query(None, ge=1, le=4), limit: int = Query(30, le=1000)):
    e = engine()
    rows = [p for p in e.ctx.players.values()
            if (not q or q.lower() in p.name.lower()) and (pos is None or p.pos == pos)]
    rows.sort(key=lambda p: -p.points)
    return [{"id": p.id, "name": p.name, "team": e.ctx.teams[p.team_id].short, "pos": p.pos_name,
             "price": p.price, "ownership": p.ownership, "points": p.points, "form": p.form}
            for p in rows[:limit]]


@app.get("/api/captain")
def captain(gw: Optional[int] = None, top: int = Query(10, le=40),
            strategy: str = Query("balanced", pattern="^(balanced|protect|chase)$")):
    return engine().captain(gw, top, strategy)


@app.get("/api/traps")
def traps(gw: Optional[int] = None, horizon: int = Query(4, ge=1, le=8), top: int = Query(15, le=50)):
    return engine().traps(gw, horizon, top)


@app.get("/api/differentials")
def differentials(gw: Optional[int] = None, horizon: int = Query(4, ge=1, le=8),
                  max_ownership: float = Query(10.0, gt=0, le=30), pos: Optional[int] = Query(None, ge=1, le=4),
                  max_price: Optional[float] = None, top: int = Query(15, le=50)):
    return engine().differentials(gw=gw, horizon=horizon, max_ownership=max_ownership,
                                  pos=pos, max_price=max_price, top=top)


@app.get("/api/entry/{team_id}")
def entry(team_id: int = Path(ge=1, le=99_999_999)):
    try:
        return engine().import_entry(team_id)
    except EntryError as e:
        raise HTTPException(e.status, e.message)


@app.get("/api/matches")
def matches(gw: Optional[int] = None):
    return engine().matches(gw)


@app.get("/api/autosquad")
def autosquad():
    return engine().auto_squad()


@app.post("/api/hit")
def hit(req: HitRequest):
    _check_ids([i for m in req.moves for i in (m.out_id, m.in_id)])
    return engine().hit([(m.out_id, m.in_id) for m in req.moves], req.free_transfers, req.horizon)


@app.post("/api/chips")
def chips(req: ChipRequest):
    _check_ids(req.squad_ids)
    return engine().chips(req.squad_ids, req.available_chips, None, req.horizon)


@app.post("/api/squad")
def squad(req: SquadRequest):
    _check_ids(req.squad_ids)
    return engine().analyze_squad(req.squad_ids, req.bank, req.free_transfers,
                                  req.available_chips, req.horizon)


# Dashboard (step 2) will be served from /frontend when it exists.
_fe = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.isdir(_fe) and os.listdir(_fe):
    app.mount("/", StaticFiles(directory=_fe, html=True), name="frontend")
