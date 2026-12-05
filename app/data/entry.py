"""Import a manager's team from the official FPL API by Team ID (a.k.a. entry id).

Endpoints used (all public, no login):
  entry/{id}/                         -> name, overall rank/points
  entry/{id}/event/{gw}/picks/        -> the 15 picks, captain, bank, active chip
  entry/{id}/history/                 -> transfers per GW + chips used
  entry/{id}/transfers/               -> transfers (we apply the ones made for the NEXT gw)

What is exact vs estimated
  exact     : squad (incl. transfers already made for the next GW), captain/vice, bank
  estimated : free transfers (replayed from history) and chips still available -
              FPL does not expose them directly, so the UI lets the user edit both.
"""
from __future__ import annotations

import urllib.error
from typing import Any

CHIP_KEYS = {"wildcard": "WC", "freehit": "FH", "bboost": "BB", "3xc": "TC"}
FIRST_HALF_END_GW = 19      # confirmed on live bootstrap-static: chips set 1 = GW2-19, set 2 = GW20-38
MAX_BANKED_FT = 5


class EntryError(Exception):
    """User-facing (Arabic) message + suggested HTTP status."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.message, self.status = message, status


def fetch_entry(client, entry_id: int, next_gw: int) -> dict[str, Any]:
    """Download the raw bundle. Walks back past a Free-Hit GW (its picks are a one-week squad)."""
    if not 1 <= entry_id <= 99_999_999:
        raise EntryError("Team ID غير صالح")
    if next_gw < 2:
        raise EntryError("الموسم لم يبدأ بعد - لا توجد تشكيلة لاستيرادها")
    try:
        info = client.get_json(f"entry/{entry_id}", f"entry_{entry_id}")
        history = client.get_json(f"entry/{entry_id}/history", f"entry_{entry_id}_history")
        transfers = client.get_json(f"entry/{entry_id}/transfers", f"entry_{entry_id}_transfers")
        picks, gw = None, next_gw - 1
        while gw >= 1:
            picks = client.get_json(f"entry/{entry_id}/event/{gw}/picks", f"entry_{entry_id}_picks_{gw}")
            if picks.get("active_chip") != "freehit":
                break
            gw -= 1                                   # Free Hit squad is not the real squad
        else:
            raise EntryError("لم أجد تشكيلة صالحة لهذا الـ Team ID")
    except urllib.error.HTTPError as e:
        msg = {404: "Team ID غير موجود", 403: "FPL رفض الطلب (403) - جرّب لاحقاً",
               429: "طلبات كثيرة - انتظر دقيقة وأعد المحاولة",
               503: "FPL API قيد التحديث حالياً - جرّب لاحقاً"}.get(e.code, f"خطأ من FPL (HTTP {e.code})")
        raise EntryError(msg, 404 if e.code == 404 else 429 if e.code == 429 else 502)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise EntryError("تعذّر الاتصال بـ FPL API من هذا الجهاز", 502)
    return {"info": info, "history": history, "transfers": transfers, "picks": picks, "picks_gw": gw}


def estimate_free_transfers(history: dict, next_gw: int) -> int:
    """Replay free-transfer accrual: +1 per GW (max 5); WC/FH weeks consume none;
    hits mean the bank is empty (never negative)."""
    used = {r["event"]: r.get("event_transfers", 0) for r in history.get("current", [])}
    chip_at = {c["event"]: c["name"] for c in history.get("chips", [])}
    ft = 1
    for gw in range(2, next_gw):
        if chip_at.get(gw) in ("wildcard", "freehit"):
            ft = min(MAX_BANKED_FT, ft + 1)
        else:
            ft = min(MAX_BANKED_FT, max(ft - used.get(gw, 0), 0) + 1)
    return ft


def chips_available(history: dict, next_gw: int) -> tuple[list[str], list[dict]]:
    """Each chip can be used once per half-season (first half ends with GW19, second is GW20-38)."""
    lo, hi = (1, FIRST_HALF_END_GW) if next_gw <= FIRST_HALF_END_GW else (FIRST_HALF_END_GW + 1, 38)
    used_now = {c["name"] for c in history.get("chips", []) if lo <= c["event"] <= hi}
    avail = [v for k, v in CHIP_KEYS.items() if k not in used_now]
    used = [{"chip": CHIP_KEYS.get(c["name"], c["name"]), "gw": c["event"]} for c in history.get("chips", [])]
    return avail, used


def build_import(raw: dict, next_gw: int, known_players: set[int]) -> dict[str, Any]:
    info, picks = raw["info"], raw["picks"]
    squad = [p["element"] for p in sorted(picks["picks"], key=lambda p: p["position"])]
    cap = next((p["element"] for p in picks["picks"] if p.get("is_captain")), None)
    vice = next((p["element"] for p in picks["picks"] if p.get("is_vice_captain")), None)
    bank = picks.get("entry_history", {}).get("bank", 0) / 10
    warnings: list[str] = []

    pending = sorted((t for t in raw["transfers"] if t.get("event") == next_gw), key=lambda t: t.get("time", ""))
    for t in pending:                                # transfers already made for the upcoming GW
        if t["element_out"] in squad:
            squad[squad.index(t["element_out"])] = t["element_in"]
            bank += (t["element_out_cost"] - t["element_in_cost"]) / 10
            cap = t["element_in"] if cap == t["element_out"] else cap
            vice = t["element_in"] if vice == t["element_out"] else vice
    if pending:
        warnings.append(f"تم تطبيق {len(pending)} تحويل مسبق للجولة {next_gw} على التشكيلة.")
    if raw["picks_gw"] != next_gw - 1:
        warnings.append(f"استُخدمت تشكيلة GW{raw['picks_gw']} لأن الجولة التالية لها كانت Free Hit.")
    missing = [i for i in squad if i not in known_players]
    if missing:
        warnings.append(f"لاعبون غير موجودون في بيانات المحرك الحالية: {missing}")
        squad = [i for i in squad if i in known_players]

    avail, used = chips_available(raw["history"], next_gw)
    warnings.append("الـ Free Transfers والشيبس المتبقية تقدير من سجل تحويلاتك - راجعها وعدّلها يدوياً إن لزم.")
    return {
        "entry": {"id": info.get("id"), "name": info.get("name"),
                  "manager": f"{info.get('player_first_name', '')} {info.get('player_last_name', '')}".strip(),
                  "overall_rank": info.get("summary_overall_rank"), "overall_points": info.get("summary_overall_points")},
        "picks_gw": raw["picks_gw"], "squad_ids": squad, "captain_id": cap, "vice_id": vice,
        "bank": round(bank, 1), "free_transfers": estimate_free_transfers(raw["history"], next_gw),
        "chips_available": avail, "chips_used": used, "pending_transfers": len(pending),
        "warnings": warnings,
    }
