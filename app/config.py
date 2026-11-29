"""Central tunables for FANTASY ENGINE AI.

Every magic number used by the scoring engine lives here so it can be
calibrated (or back-tested) without touching algorithm code.
"""
import os

# --------------------------------------------------------------------------
# Captaincy matrix weights (must sum to 1.0) - per the "ULTIMATE" spec.
# --------------------------------------------------------------------------
CAPTAIN_WEIGHTS = {
    "form": 0.25,        # recent FPL form (percentile among outfield players)
    "opponent": 0.35,    # opponent defensive vulnerability
    "venue": 0.15,       # home / away bias
    "set_piece": 0.15,   # penalties, corners, direct free kicks
    "ceiling": 0.10,     # underlying upside (np-xG + xA per 90, shrunk)
}
assert abs(sum(CAPTAIN_WEIGHTS.values()) - 1.0) < 1e-9

VENUE_SCORE = {"home": 100.0, "away": 40.0}
DGW_EXTRA_FIXTURE_VALUE = 0.8     # 2nd fixture in a DGW is worth ~80% of the 1st

# --------------------------------------------------------------------------
# FPL scoring rules (points)
# --------------------------------------------------------------------------
GOAL_PTS = {1: 10, 2: 6, 3: 5, 4: 4}
CS_PTS = {1: 4, 2: 4, 3: 1, 4: 0}
ASSIST_PTS = 3
# Crude per-game expectation of defensive-contribution points (position based).
DEF_CONTRIB = {1: 0.0, 2: 0.6, 3: 0.25, 4: 0.05}

# --------------------------------------------------------------------------
# Expected-goals model
# --------------------------------------------------------------------------
HOME_ADV = 1.12              # multiplicative xG boost for the home side
DATA_WEIGHT_MAX = 0.70       # max weight on observed xG vs FPL strength ratings
DATA_WEIGHT_FULL_AT = 10     # matches played at which data weight is maximal
SHRINK_MINUTES = 450         # prior strength (in minutes) for per-90 shrinkage
PEN_XG_PER_GAME = 0.078      # approx. penalty xG per game for a 1st taker
PEN_RATE = 0.10              # penalties awarded per team per game
PEN_CONV = 0.78              # penalty conversion rate

PRIORS = {  # fallback per-90 priors when data is thin
    1: {"np_xg90": 0.0, "xa90": 0.0, "bps90": 20.0},
    2: {"np_xg90": 0.05, "xa90": 0.07, "bps90": 22.0},
    3: {"np_xg90": 0.15, "xa90": 0.15, "bps90": 18.0},
    4: {"np_xg90": 0.35, "xa90": 0.12, "bps90": 20.0},
}

# --------------------------------------------------------------------------
# Hype / Trap detector
# --------------------------------------------------------------------------
TRAP_MIN_MINUTES = 270
TRAP_Z_THRESHOLD = 1.0
TRAP_SCORE_TRAP = 55
TRAP_SCORE_WATCH = 40

# --------------------------------------------------------------------------
# Differentials
# --------------------------------------------------------------------------
DIFF_MAX_OWNERSHIP = 10.0
DIFF_PUNT_OWNERSHIP = 5.0

# --------------------------------------------------------------------------
# Hit calculator
# --------------------------------------------------------------------------
HIT_COST = 4
FT_BANK_VALUE = 1.0          # pts of value lost by spending a free transfer
HIT_MIN_NET = 2.0            # min expected net gain to recommend a hit
HIT_MIN_PROB = 0.58
FREE_MIN_NET = 1.0
FREE_MIN_PROB = 0.55

# --------------------------------------------------------------------------
# Chips
# --------------------------------------------------------------------------
BB_MIN_VALUE = 18.0
TC_MIN_VALUE = 11.0
FH_MIN_VALUE = 15.0
FH_REALISM = 0.85            # haircut: Free-Hit ideal XI ignores budget/club caps
WC_FLAGGED_MIN = 4

# --------------------------------------------------------------------------
# Data source
# --------------------------------------------------------------------------
FPL_BASE = "https://fantasy.premierleague.com/api"
CACHE_DIR = os.environ.get("FEAI_CACHE_DIR", os.path.join(os.path.dirname(__file__), "..", ".cache"))
CACHE_TTL_SECONDS = int(os.environ.get("FEAI_CACHE_TTL", "1800"))
FORCE_OFFLINE = os.environ.get("FEAI_OFFLINE", "0") == "1"
# Real-data-only mode: never fall back to the synthetic demo dataset. If live data
# can't be fetched (and no cached real copy exists) the server answers 503 instead.
REQUIRE_LIVE = os.environ.get("FEAI_REQUIRE_LIVE", "0") == "1"
ENGINE_REFRESH_SECONDS = int(os.environ.get("FEAI_REFRESH", "900"))   # server reloads league data this often

# --------------------------------------------------------------------------
# Team import (entry endpoints)
# --------------------------------------------------------------------------
ENTRY_CACHE_TTL = 300        # seconds; a manager's squad changes often
