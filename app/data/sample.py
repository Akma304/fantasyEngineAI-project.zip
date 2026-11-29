"""Synthetic demo dataset in the *exact* shape of the FPL API.

!! Everything here is randomly generated (fake clubs "T01".."T20", fake players).
!! It exists only so the engine/UI run offline and in tests. Never use it for
!! real FPL decisions - ``LeagueData.source`` is "demo" so the UI can warn.

The calendar contains one blank GW (30) and one double GW (31) on purpose, so
the chip planner has something to find.
"""
from __future__ import annotations

import math
import random

NEXT_GW = 9
N_TEAMS = 20
POS_SLOTS = [  # (position, nominal start rate)
    (1, 1.0), (1, 0.0),
    (2, .97), (2, .95), (2, .92), (2, .85), (2, .35),
    (3, .95), (3, .90), (3, .85), (3, .70), (3, .30),
    (4, .95), (4, .80), (4, .30),
]
BASE_XG = {1: 0.0, 2: 0.06, 3: 0.20, 4: 0.42}
BASE_XA = {1: 0.0, 2: 0.07, 3: 0.17, 4: 0.14}
GOAL = {1: 10, 2: 6, 3: 5, 4: 4}
CS = {1: 4, 2: 4, 3: 1, 4: 0}


def _poisson(rng: random.Random, lam: float) -> int:
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit or k > 40:
            return k
        k += 1


def _schedule(rng: random.Random) -> list[list[tuple[int, int]]]:
    """Double round robin (circle method): 38 rounds of 10 (home, away) pairs."""
    arr = list(range(1, N_TEAMS + 1))
    rounds = []
    for r in range(N_TEAMS - 1):
        pairs = [(arr[i], arr[N_TEAMS - 1 - i]) for i in range(N_TEAMS // 2)]
        rounds.append([(b, a) for a, b in pairs] if r % 2 else pairs)
        arr = [arr[0], arr[-1]] + arr[1:-1]
    rng.shuffle(rounds)
    return rounds + [[(b, a) for a, b in rd] for rd in rounds]


def generate_sample(seed: int = 7):
    rng = random.Random(seed)
    played = NEXT_GW - 1

    # ---- teams ----------------------------------------------------------
    teams, qa, qd = [], {}, {}
    for tid in range(1, N_TEAMS + 1):
        qa[tid], qd[tid] = rng.gauss(0, 1), rng.gauss(0, 1)
        a, d = 1200 + 55 * qa[tid], 1200 + 55 * qd[tid]
        teams.append({
            "id": tid, "name": f"Demo Team {tid:02d}", "short_name": f"T{tid:02d}",
            "strength_attack_home": round(a + 25), "strength_attack_away": round(a - 25),
            "strength_defence_home": round(d + 25), "strength_defence_away": round(d - 25),
        })

    # ---- players --------------------------------------------------------
    elements, pid = [], 0
    for tid in range(1, N_TEAMS + 1):
        team_players = []
        xgc90 = min(2.4, max(0.7, 1.4 * (1 - 0.18 * qd[tid])))
        for slot, (pos, sr) in enumerate(POS_SLOTS):
            pid += 1
            sr = min(1.0, max(0.0, sr + rng.uniform(-.08, .08))) if sr else 0.0
            minutes = int(played * 90 * sr * rng.uniform(.9, 1.0))
            if 0 < sr < .9:
                minutes += int(played * rng.uniform(0, 22))
            talent = math.exp(rng.gauss(0, .40)) * (1.25 if slot in (7, 12) else 1.0)
            games = minutes / 90
            xg90 = BASE_XG[pos] * talent * (1 + .22 * qa[tid]) * rng.uniform(.8, 1.2)
            xa90 = BASE_XA[pos] * talent * (1 + .15 * qa[tid]) * rng.uniform(.8, 1.2)
            xg, xa = xg90 * games, xa90 * games
            goals, assists = _poisson(rng, xg), _poisson(rng, xa)
            xgc = xgc90 * games * rng.uniform(.9, 1.1)
            cs = sum(rng.random() < math.exp(-xgc90) for _ in range(round(games))) if pos <= 3 else 0
            apps = min(played, max(1, round(minutes / 75))) if minutes else 0
            bps = int(games * (14 + 8 * (pos == 2) + 6 * min(talent, 1.6)) + goals * 24 + assists * 9)
            pts = apps * 2 + goals * GOAL[pos] + assists * 3 + cs * CS[pos] + bps // 30
            ppg = pts / max(1, apps)
            price = {1: 4.5, 2: 4.5, 3: 5.0, 4: 6.0}[pos] + (5.5 if pos >= 3 else 2.2) * (talent - .7) + pts * .035
            price = round(min(13.5, max(4.0, price)) * 10) / 10
            own = min(55.0, max(.2, .4 + max(0, pts - 18) * .9 * rng.uniform(.6, 1.4))) if sr > .5 else rng.uniform(.2, 2)
            status, chance, news = "a", None, ""
            roll = rng.random()
            if sr > .5 and roll < .05:
                status, chance, news = "i", rng.choice([0, 25, 50]), "Knock - assessed"
            elif sr > .5 and roll < .09:
                status, chance, news = "d", rng.choice([50, 75]), "Late fitness test"
            p = {
                "id": pid, "web_name": f"T{tid:02d} {['', 'GK', 'DEF', 'MID', 'FWD'][pos]}{slot}",
                "team": tid, "element_type": pos, "now_cost": int(price * 10),
                "selected_by_percent": f"{own:.1f}", "form": f"{max(0, ppg * rng.uniform(.55, 1.5)):.1f}",
                "total_points": pts, "minutes": minutes, "starts": min(apps, round(minutes / 80)),
                "goals_scored": goals, "assists": assists,
                "expected_goals": f"{xg:.2f}", "expected_assists": f"{xa:.2f}",
                "expected_goal_involvements": f"{xg + xa:.2f}",
                "expected_goals_conceded": f"{xgc:.2f}", "bps": bps, "clean_sheets": cs,
                "threat": f"{xg * 350:.1f}",
                "status": status, "chance_of_playing_next_round": chance, "news": news,
                "penalties_order": None, "corners_and_indirect_freekicks_order": None,
                "direct_freekicks_order": None,
                "transfers_in_event": int(rng.uniform(0, 60000) * own / 20),
                "transfers_out_event": int(rng.uniform(0, 40000) * own / 20),
                "_xg90": xg90, "_xa90": xa90,
            }
            team_players.append(p)
        # set-piece hierarchy per team
        attackers = sorted((p for p in team_players if p["element_type"] >= 3 and p["minutes"] > 300),
                           key=lambda p: -p["_xg90"])
        for order, p in enumerate(attackers[:2], 1):
            p["penalties_order"] = order
        creators = sorted((p for p in team_players if p["element_type"] in (2, 3) and p["minutes"] > 300),
                          key=lambda p: -p["_xa90"])
        for order, p in enumerate(creators[:2], 1):
            p["corners_and_indirect_freekicks_order"] = order
        mids = [p for p in team_players if p["element_type"] == 3 and p["minutes"] > 300]
        if mids:
            rng.choice(mids)["direct_freekicks_order"] = 1
        for p in team_players:
            p.pop("_xg90"), p.pop("_xa90")
        elements.extend(team_players)

    # ---- fixtures -------------------------------------------------------
    rounds = _schedule(rng)
    moved = rounds[29][:4]                       # GW30 -> BGW for 8 clubs
    rounds[29] = rounds[29][4:]
    rounds[30] = rounds[30] + moved              # GW31 -> DGW for those clubs
    overall = {t["id"]: (t["strength_attack_home"] + t["strength_defence_home"]) for t in teams}
    lo, hi = min(overall.values()), max(overall.values())
    fdr = lambda opp: 2 + round(3 * (overall[opp] - lo) / (hi - lo))
    fixtures = [
        {"event": gw, "team_h": h, "team_a": a, "finished": gw < NEXT_GW,
         "team_h_difficulty": fdr(a), "team_a_difficulty": fdr(h)}
        for gw, rd in enumerate(rounds, 1) for h, a in rd
    ]
    events = [{"id": g, "is_next": g == NEXT_GW, "is_current": g == NEXT_GW - 1, "finished": g < NEXT_GW}
              for g in range(1, 39)]
    return {"events": events, "teams": teams, "elements": elements}, fixtures
