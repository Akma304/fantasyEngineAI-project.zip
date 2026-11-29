"""Data integration layer.

* ``FPLClient``      - fetches bootstrap-static + fixtures from the official API
                       with an on-disk cache (default TTL 30 min).
* ``parse_*``        - converts raw FPL JSON into our dataclasses. Works with any
                       structured JSON that follows the same field names.
* ``load_league``    - live -> cache -> demo fallback. ``LeagueData.source`` says
                       which one you got so the UI can warn when it is demo data.
                       With ``require_live`` (env FEAI_REQUIRE_LIVE=1) the demo
                       fallback is disabled and ``LiveDataError`` is raised instead.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from typing import Any, Optional

from .. import config as C
from ..models import Fixture, LeagueData, Player, Team


def _f(v: Any, default: float = 0.0) -> float:
    """FPL returns many numbers as strings ("3.45") or null."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _i(v: Any) -> Optional[int]:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------
def parse_teams(boot: dict) -> list[Team]:
    return [
        Team(
            id=t["id"], name=t["name"], short=t["short_name"],
            str_att_home=_f(t.get("strength_attack_home"), 1200),
            str_att_away=_f(t.get("strength_attack_away"), 1200),
            str_def_home=_f(t.get("strength_defence_home"), 1200),
            str_def_away=_f(t.get("strength_defence_away"), 1200),
        )
        for t in boot["teams"]
    ]


def parse_players(boot: dict) -> list[Player]:
    out = []
    for e in boot["elements"]:
        out.append(Player(
            id=e["id"], name=e.get("web_name", str(e["id"])), team_id=e["team"],
            pos=e["element_type"], price=_f(e.get("now_cost")) / 10.0,
            ownership=_f(e.get("selected_by_percent")),
            form=_f(e.get("form")), points=int(e.get("total_points") or 0),
            minutes=int(e.get("minutes") or 0), starts=int(e.get("starts") or 0),
            goals=int(e.get("goals_scored") or 0), assists=int(e.get("assists") or 0),
            xg=_f(e.get("expected_goals")), xa=_f(e.get("expected_assists")),
            xgi=_f(e.get("expected_goal_involvements")),
            xgc=_f(e.get("expected_goals_conceded")),
            bps=int(e.get("bps") or 0), clean_sheets=int(e.get("clean_sheets") or 0),
            threat=_f(e.get("threat")),
            status=e.get("status", "a"),
            chance_next=_i(e.get("chance_of_playing_next_round")),
            news=e.get("news") or "",
            pen_order=_i(e.get("penalties_order")),
            corner_order=_i(e.get("corners_and_indirect_freekicks_order")),
            dfk_order=_i(e.get("direct_freekicks_order")),
            transfers_in_event=int(e.get("transfers_in_event") or 0),
            transfers_out_event=int(e.get("transfers_out_event") or 0),
        ))
    return out


def parse_fixtures(raw: list[dict]) -> list[Fixture]:
    return [
        Fixture(
            gw=f["event"], home=f["team_h"], away=f["team_a"],
            finished=bool(f.get("finished") or f.get("finished_provisional")),
            home_fdr=int(f.get("team_h_difficulty") or 3),
            away_fdr=int(f.get("team_a_difficulty") or 3),
        )
        for f in raw if f.get("event")        # postponed fixtures have event=None
    ]


def next_gw_from_events(boot: dict) -> int:
    for ev in boot.get("events", []):
        if ev.get("is_next"):
            return ev["id"]
    for ev in boot.get("events", []):          # mid-GW: is_current but no is_next
        if ev.get("is_current"):
            return ev["id"]
    return 1


def build_league(boot: dict, fixtures_raw: list[dict], source: str) -> LeagueData:
    return LeagueData(
        players=parse_players(boot), teams=parse_teams(boot),
        fixtures=parse_fixtures(fixtures_raw),
        next_gw=next_gw_from_events(boot), source=source,
    )


# --------------------------------------------------------------------------
# HTTP client + cache
# --------------------------------------------------------------------------
class LiveDataError(RuntimeError):
    """Real FPL data is required but could not be obtained."""


class FPLClient:
    def __init__(self, base: str = C.FPL_BASE, cache_dir: str = C.CACHE_DIR,
                 ttl: int = C.CACHE_TTL_SECONDS, timeout: int = 12):
        self.base, self.cache_dir, self.ttl, self.timeout = base, cache_dir, ttl, timeout

    def _cache_path(self, key: str) -> str:
        return os.path.join(self.cache_dir, f"{key}.json")

    def _read_cache(self, key: str, allow_stale: bool) -> Optional[Any]:
        path = self._cache_path(key)
        if not os.path.exists(path):
            return None
        if not allow_stale and time.time() - os.path.getmtime(path) > self.ttl:
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def _get(self, endpoint: str, key: str, ttl: Optional[int] = None,
             allow_stale: bool = True) -> tuple[Any, str]:
        """Return (json, "cache"|"live"). Fresh cache wins; on network failure a stale
        cache is used only when ``allow_stale`` (league data yes, per-manager data no)."""
        max_age = self.ttl if ttl is None else ttl
        path = self._cache_path(key)
        if os.path.exists(path) and time.time() - os.path.getmtime(path) <= max_age:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh), "cache"
        req = urllib.request.Request(
            f"{self.base}/{endpoint}/",
            headers={"User-Agent": "Mozilla/5.0 (FantasyEngineAI)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.load(r)
        except Exception:
            stale = self._read_cache(key, allow_stale=True) if allow_stale else None
            if stale is not None:
                return stale, "cache"
            raise
        os.makedirs(self.cache_dir, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
        return data, "live"

    def get_json(self, endpoint: str, key: str, ttl: Optional[int] = None) -> Any:
        """Short-lived, never-stale fetch (used for per-manager data)."""
        return self._get(endpoint, key, ttl=C.ENTRY_CACHE_TTL if ttl is None else ttl, allow_stale=False)[0]

    def bootstrap(self):
        return self._get("bootstrap-static", "bootstrap")

    def fixtures(self):
        return self._get("fixtures", "fixtures")


def load_league(offline: bool = C.FORCE_OFFLINE, client: Optional[FPLClient] = None,
                require_live: Optional[bool] = None) -> LeagueData:
    """live/cache -> demo fallback (or LiveDataError when ``require_live``)."""
    require_live = C.REQUIRE_LIVE if require_live is None else require_live
    if offline:
        if require_live:
            raise LiveDataError("وضع Offline مفعّل لكن النظام مضبوط على البيانات الحقيقية فقط")
        note = "وضع Offline - بيانات تجريبية"
    else:
        try:
            client = client or FPLClient()
            boot, s1 = client.bootstrap()
            fx, s2 = client.fixtures()
            return build_league(boot, fx, "live" if "live" in (s1, s2) else "cache")
        except Exception as exc:  # network blocked, API down, schema change...
            if require_live:
                raise LiveDataError(f"تعذر جلب بيانات FPL الحقيقية ({type(exc).__name__})") from exc
            note = f"تعذر الوصول إلى FPL API ({type(exc).__name__}) - تم استخدام بيانات تجريبية"
    from .sample import generate_sample
    boot, fx = generate_sample()
    league = build_league(boot, fx, "demo")
    league.notes.append(note)
    return league
