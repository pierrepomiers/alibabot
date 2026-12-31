"""Keep-alive Supabase, déclenché par /health (même logique que garybot-api).

Le free tier Supabase met le projet en pause après ~7 jours sans activité.
/health (pingé par UptimeRobot) déclenche une petite lecture en arrière-plan.
"""
from __future__ import annotations

import os
import threading
import time

import httpx

PING_INTERVAL = 6 * 3600  # après un succès
PING_RETRY = 15 * 60  # après un échec
PING_TIMEOUT = 10

_lock = threading.Lock()
_next_ping = 0.0  # time.monotonic() à partir duquel un ping est permis


def _ping() -> bool:
    """Lit une ligne de `catalog_snapshots`. Ne lève jamais, ne logue jamais la clé."""
    url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        print("[SUPABASE] ✗ SUPABASE_URL ou SUPABASE_SERVICE_ROLE_KEY manquante", flush=True)
        return False
    try:
        r = httpx.get(
            f"{url}/rest/v1/catalog_snapshots?select=id&limit=1",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=PING_TIMEOUT,
            follow_redirects=False,
        )
    except Exception as e:
        # Type seul : le message de certaines exceptions contient les headers.
        print(f"[SUPABASE] ✗ {type(e).__name__}", flush=True)
        return False
    ok = r.status_code == 200
    print(f"[SUPABASE] {'✓' if ok else '✗'} HTTP {r.status_code}", flush=True)
    return ok


def _ping_job() -> None:
    global _next_ping
    if _ping():
        with _lock:
            _next_ping = time.monotonic() + PING_INTERVAL


def maybe_ping_supabase() -> None:
    """Lance le ping en arrière-plan s'il est dû. Non bloquant, ne lève jamais."""
    global _next_ping
    with _lock:
        now = time.monotonic()
        if now < _next_ping:
            return
        # Créneau réservé avant le ping : pas de doublon si /health est appelé
        # pendant celui-ci. Seul un succès repousse l'échéance à 6 h.
        _next_ping = now + PING_RETRY
    try:
        threading.Thread(target=_ping_job, daemon=True).start()
    except Exception as e:
        print(f"[SUPABASE] ✗ {type(e).__name__}", flush=True)
