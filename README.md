# FANTASY ENGINE AI — backend + dashboard

```
fantasy-engine-ai/
├── app/
│   ├── config.py            # ALL tunables (captain weights 25/35/15/15/10, thresholds, chip limits)
│   ├── models.py            # Player / Team / Fixture / LeagueData dataclasses
│   ├── data/
│   │   ├── entry.py         # import a manager's team by Team ID (picks, bank, pending transfers, FT/chips estimate)
│   │   ├── loader.py        # FPL API client (+30-min disk cache), parsers, live→cache (→demo unless FEAI_REQUIRE_LIVE=1)
│   │   └── sample.py        # SYNTHETIC offline dataset (1 BGW @GW30, 1 DGW @GW31)
│   ├── engine/
│   │   ├── context.py       # fixtures, team xG model, shrinkage, percentiles
│   │   ├── xpts.py          # expected-points model (common currency)
│   │   ├── captaincy.py     # captain/vice matrix + EO estimate + protect/chase strategy
│   │   ├── traps.py         # hype & trap detector (+ BUY_LOW underperformers)
│   │   ├── differentials.py # <10% / <5% ownership finder
│   │   ├── hits.py          # -4 hit EV, risk (P>0), break-even GWs
│   │   ├── chips.py         # WC / FH / BB / TC planner over BGW/DGW timeline
│   │   ├── squad.py         # best XI, bench order, club limits, transfer candidates
│   │   └── core.py          # FantasyEngine facade
│   ├── api.py               # FastAPI (thin) — /docs gives Swagger UI
│   ├── serve.py             # zero-dependency server (same endpoints + serves frontend/)
│   └── cli.py               # zero-dependency CLI
├── tests/                   # 34 unit tests (stdlib unittest)
└── frontend/                # dashboard: index.html · style.css · app.js (vanilla, RTL Arabic, no build step)
```

## Run
```bash
python -m unittest discover -s tests            # no dependencies needed
python -m app.cli captain                        # live FPL data if reachable, else DEMO data
FEAI_OFFLINE=1 python -m app.cli chips           # force demo data
python -m app.cli hit 101 202 --ft 1             # evaluate swapping player 101 -> 202

python -m app.serve --port 8000                  # dashboard + API, NO pip install needed → http://127.0.0.1:8000

# or, with FastAPI (Swagger docs at /docs):
pip install -r requirements.txt
uvicorn app.api:app --reload
```
`GET /api/meta` returns `is_demo: true` whenever synthetic data is in use.

## Endpoints
`GET /api/meta · /api/entry/{team_id} · /api/matches · /api/autosquad · /api/players · /api/captain?strategy=balanced|protect|chase · /api/traps · /api/differentials`
`POST /api/hit · /api/chips · /api/squad` (squad = 15 player ids)

## Model notes (read before trusting it)
* xPts is a **transparent heuristic**, not a trained model; tune constants in `config.py` and back-test on past seasons.
* FPL doesn't publish np-xG; for first-choice penalty takers it is estimated (`PEN_XG_PER_GAME`).
* Captain share / EO is a softmax estimate, not real captaincy data (the public API only exposes ownership).
* Free Hit value ignores budget & club caps (15 % haircut applied).
* Per-90 rates are Bayesian-shrunk toward positional averages (450-min prior) to stop small samples dominating.

## Dashboard tabs
نظرة عامة (5-part verdict: Recommendation / Data / Trap / Differential / Tactical) · فريقي (squad builder + XI/bench pitch) ·
التحويلات (ranked moves + interactive -4 hit calculator) · الكابتن (matrix, balanced/protect/chase) · Traps & Gems ·
الشيبس (chip timeline chart) · المباريات (xG, CS %, win/draw/loss per match). Squad is remembered in the browser (localStorage).

## Import by Team ID
`GET /api/entry/{team_id}` (or the "جلب فريقي" box in the Squad tab; CLI: `python -m app.cli entry 1234567`).
* **Exact:** 15 players, captain/vice, bank, and any transfers you already made for the next GW (applied on top of last GW's picks; a Free-Hit week is skipped).
* **Estimated (editable in the UI):** free transfers (replayed from your history, capped at 5) and chips left (each chip once per half-season, split at GW19). FPL doesn't expose either directly.
* With demo data the endpoint returns a clearly-labelled fake squad so you can try the flow offline.

## Real data only / deployment
`FEAI_REQUIRE_LIVE=1` disables the synthetic dataset: if FPL can't be reached the API answers `503`.
`GET /healthz` is a health probe that never calls FPL. See **DEPLOY.md** (Arabic) for Render/Docker,
phone install (PWA), the optional APK route and all environment variables. Tests: `python -m unittest discover -s tests`.
