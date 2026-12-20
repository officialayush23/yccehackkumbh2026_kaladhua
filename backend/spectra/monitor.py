"""Continuous monitoring: fetch new satellite passes for every watched area, raise alerts, email them.

Runs on one background thread started with the engine, so the app never waits on it.
Every `monitor_interval_h` hours (and once shortly after start) it:
  1. lists the areas being watched: every area in the area registry plus the main study area;
  2. asks Planetary Computer for Sentinel-2 passes newer than the newest one on disk for that area;
  3. queues them on the normal download queue (one download at a time, non-blocking);
  4. when a new pass lands, scores it and compares it with the previous pass of the same area;
  5. stores each alert in data/monitor_alerts.json, and emails it when SMTP is set in backend/.env.

Alert rules (from the engine's own answers, nothing typed in):
  crops  moderate+severe stress grew by at least `alert_crop_min_ha` hectares since the previous pass;
  water  a lake reached the bloom-risk algae class, or its weed cover grew by 10 points or more.
"""
from __future__ import annotations

import json
import smtplib
import threading
import time
import uuid
from datetime import date, timedelta
from email.message import EmailMessage

from .config import settings
from .store import cache

_lock = threading.Lock()
STATE: dict = {"running": False, "last_run": None, "next_run": None, "last_error": None, "checks": [], "pending": {}}


def _alerts_path():
    return settings.spectra_data_dir / "monitor_alerts.json"


def alerts() -> list[dict]:
    try:
        return json.loads(_alerts_path().read_text())
    except (OSError, ValueError):
        return []


def _save_alert(a: dict) -> None:
    with _lock:
        al = alerts()
        if any(x["key"] == a["key"] for x in al):  # one alert per area, pass and kind
            return
        al.insert(0, a)
        _alerts_path().write_text(json.dumps(al[:500], indent=1))


def _recipient() -> str | None:
    """ALERT_EMAIL_TO if set, else the bare address of SMTP_FROM_EMAIL ("Name <a@b>" works), else the login."""
    from email.utils import parseaddr

    for v in (settings.alert_email_to, settings.alert_email_from, settings.smtp_user):
        addr = parseaddr(v or "")[1]
        if addr and "@" in addr:
            return addr
    return None


def email_configured() -> bool:
    return bool(settings.smtp_host and settings.smtp_user and settings.smtp_password and _recipient())


def _email(a: dict) -> str:
    """Send one alert by email. Returns 'sent', 'not configured' or the error."""
    if not email_configured():
        return "not configured"
    try:
        m = EmailMessage()
        m["Subject"] = f"SPECTRA alert: {a['title']}"
        m["From"] = settings.alert_email_from or settings.smtp_user
        m["To"] = _recipient()
        m.set_content(f"{a['title']}\n\n{a['detail']}\n\nArea: {a['area']}\nSatellite pass: {a['date']} (previous {a.get('prev_date') or 'none'})\n"
                      f"Open SPECTRA and pick this area to see the map and the evidence.\n\n"
                      "Satellite-indicated, not confirmed on the ground.")
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as s:
            s.starttls()
            s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(m)
        return "sent"
    except Exception as e:  # an email failure never stops monitoring
        return f"failed: {type(e).__name__}: {e}"


def _areas() -> list[dict]:
    """Every watched area: the registry, plus the bbox with the most Sentinel-2 passes (the main study area)."""
    from .api import areas as areas_api

    out = [{"name": r["name"], "bbox": r["bbox"]} for r in areas_api._registry()]
    groups: dict[tuple, int] = {}
    for m in cache.list():
        if m.instrument == "Sentinel-2" and m.bbox:
            k = tuple(round(v, 3) for v in m.bbox)
            groups[k] = groups.get(k, 0) + 1
    if groups:
        main = max(groups, key=groups.get)
        if not any(_same(a["bbox"], main) for a in out):
            out.insert(0, {"name": "Nagpur city and Ambazari", "bbox": list(main)})
    return out


def _same(a, b, tol=0.002) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def _passes(bbox) -> list:
    """Sentinel-2 scenes on disk for exactly this area, oldest first."""
    ms = [m for m in cache.list() if m.instrument == "Sentinel-2" and m.bbox and _same(m.bbox, bbox, 0.01)]
    return sorted(ms, key=lambda m: m.acquired or "")


def _score(area: dict, new_sid: str, prev_sid: str | None) -> list[dict]:
    """Compare a new pass with the previous one of the same area and return the alerts it raises."""
    from . import answers

    out = []
    d_new = (cache.get(new_sid).meta.acquired or "")[:10]
    d_prev = (cache.get(prev_sid).meta.acquired or "")[:10] if prev_sid else None
    try:
        c = answers.crops_area(new_sid)
        grew = c["stressed_ha"] - (c.get("stressed_prev_ha") or 0.0)
        if c.get("stressed_prev_ha") is not None and grew >= settings.alert_crop_min_ha:
            top = (c.get("visit_first") or [{}])[0]
            out.append({"kind": "crops", "title": f"Crop stress up {grew:.1f} ha in {area['name']}",
                        "detail": f"Moderate or severe crop stress is {c['stressed_ha']:.1f} ha on {c['date']}, up from {c['stressed_prev_ha']:.1f} ha on {c['prev_date']}."
                                  + (f" Visit sector {top.get('sector')} first ({top.get('stressed_ha', 0):.1f} ha stressed)." if top else ""),
                        "lon": top.get("lon"), "lat": top.get("lat")})
    except Exception as e:
        out.append({"kind": "error", "title": f"Could not score crops for {area['name']}", "detail": str(e)})
    try:
        w = answers.water(new_sid)
        for L in w.get("lakes", []):
            hist = [h for h in L.get("history", []) if h.get("usable")]
            prev = hist[-2] if len(hist) >= 2 else None
            if L["algae"] == "bloom-risk":
                out.append({"kind": "water", "title": f"{L['name']}: algae at bloom-risk level",
                            "detail": f"{L['now'].get('algae_classes_pct', {}).get('bloom-risk', 0):.0f}% of the open water is at bloom risk on {w['date']}. "
                                      "Keep livestock and pets from drinking or wading there until a water sample is tested.",
                            "lon": L["lon"], "lat": L["lat"]})
            if prev and (L["now"].get("weed_pct") or 0) - (prev.get("weed_pct") or 0) >= 10:
                out.append({"kind": "water", "title": f"{L['name']}: weed cover grew",
                            "detail": f"Weed covers {L['now']['weed_pct']:.0f}% of the lake on {w['date']}, up from {prev['weed_pct']:.0f}% on {prev['date']}.",
                            "lon": L["lon"], "lat": L["lat"]})
    except Exception as e:
        out.append({"kind": "error", "title": f"Could not score lakes for {area['name']}", "detail": str(e)})
    for a in out:
        a.update({"area": area["name"], "bbox": area["bbox"], "scene_id": new_sid, "date": d_new, "prev_date": d_prev,
                  "id": uuid.uuid4().hex[:10], "key": f"{area['name']}|{d_new}|{a['title']}", "created": time.time()})
    return out


def _check_area(area: dict) -> dict:
    from .api import data as ingest_api

    have = _passes(area["bbox"])
    last = (have[-1].acquired or "")[:10] if have else None
    key = json.dumps(area["bbox"])
    job_id = STATE["pending"].get(key)
    job = ingest_api._jobs.get(job_id) if job_id else None
    if job and job.get("status") in ("queued", "running"):
        return {"area": area["name"], "latest": last, "status": "downloading", "message": job.get("message")}
    if job and job.get("status") == "completed":
        STATE["pending"].pop(key, None)
        new = job.get("scenes") or []
        raised = 0
        for sid in new:
            prev = [m.scene_id for m in _passes(area["bbox"]) if (m.acquired or "") < (cache.get(sid).meta.acquired or "")]
            for a in _score(area, sid, prev[-1] if prev else None):
                a["email"] = _email(a) if a["kind"] != "error" else "skipped"
                _save_alert(a)
                raised += 1
        return {"area": area["name"], "latest": last, "status": f"{len(new)} new pass(es) scored, {raised} alert(s)"}
    if job and job.get("status") == "failed":
        STATE["pending"].pop(key, None)
        msg = job.get("message") or ""
        return {"area": area["name"], "latest": last, "status": "no new pass" if "no single" in msg or "no " in msg.lower() else f"download failed: {msg[:120]}"}
    # ask for passes newer than the newest on disk (or the last 30 days for an area with none)
    start = (date.fromisoformat(last) + timedelta(days=1)) if last else date.today() - timedelta(days=30)
    if start > date.today():
        return {"area": area["name"], "latest": last, "status": "up to date"}
    req = ingest_api.IngestIn(source="sentinel2", bbox=area["bbox"], start=start.isoformat(), end=date.today().isoformat(),
                              n=settings.monitor_max_new, max_cloud=30)
    STATE["pending"][key] = ingest_api.start(req)["id"]
    return {"area": area["name"], "latest": last, "status": f"looking for passes after {last or start}"}


def run_once() -> dict:
    """One monitoring round over every watched area. Safe to call any time; never blocks the app's requests."""
    if STATE["running"]:
        return status()
    STATE["running"] = True
    try:
        STATE["checks"] = [_check_area(a) for a in _areas()]
        STATE["last_error"] = None
    except Exception as e:
        STATE["last_error"] = f"{type(e).__name__}: {e}"
    finally:
        STATE["running"] = False
        STATE["last_run"] = time.time()
    return status()


def _loop() -> None:
    time.sleep(90)  # let the engine finish starting
    while True:
        run_once()
        # come back soon while downloads are pending, so a new pass is scored minutes after it lands
        wait = 120 if STATE["pending"] else settings.monitor_interval_h * 3600
        STATE["next_run"] = time.time() + wait
        time.sleep(wait)


def start() -> None:
    if settings.monitor_enabled:
        threading.Thread(target=_loop, daemon=True, name="monitor").start()


def status() -> dict:
    return {"enabled": settings.monitor_enabled, "interval_h": settings.monitor_interval_h, "running": STATE["running"],
            "last_run": STATE["last_run"], "next_run": STATE["next_run"], "last_error": STATE["last_error"],
            "email": {"configured": email_configured(), "to": _recipient() if email_configured() else None},
            "areas": STATE["checks"], "alerts": len(alerts())}
