"""Seed the demo account with one ready session per persona (idempotent).

Each session carries the persona, a goal, the analysis area, the map layer and, where the role
works at one spot, a real field or lake picked from the data. Tracked places go to watch_items.
Run after the scenes are on disk:  python -m scripts.seed_demo --email spectra.demo.check@gmail.com
"""
from __future__ import annotations

import argparse
import json
import os
import uuid

for _v in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
    os.environ.pop(_v, None)

import numpy as np
import psycopg

from spectra import answers
from spectra.api import areas as areas_api
from spectra.config import settings
from spectra.science import temporal
from spectra.store import cache

CITY = [79.0, 21.05, 79.12, 21.17]


def city_area() -> dict:
    a = next(a for a in areas_api.areas() if a["instrument"] == "Sentinel-2" and a["bbox"] == CITY)
    return a


def stressed_field(scene_id: str) -> tuple[float, float]:
    """The centre of the largest moderate-or-severe crop patch on the latest date: a real field to demo with."""
    from scipy import ndimage

    sev = temporal.severity_map(scene_id)["severity"]
    lab, n = ndimage.label(ndimage.binary_opening(sev >= 3))
    if n == 0:
        lab, n = ndimage.label(sev >= 2)
    sizes = ndimage.sum(np.ones_like(lab), lab, index=range(1, n + 1))
    k = int(np.argmax(sizes)) + 1
    r, c = ndimage.center_of_mass(lab == k)
    lon, lat = cache.get(scene_id).rc_to_lonlat(int(r), int(c))
    return round(lon, 5), round(lat, 5)


def personas(area: dict) -> list[dict]:
    latest = area["latest"]
    field = stressed_field(latest)
    lakes = {L["name"]: L for L in answers.water(latest)["lakes"]}
    futala = lakes.get("Futala Lake") or next(iter(lakes.values()))
    emit = next((a for a in areas_api.areas() if a["instrument"] != "Sentinel-2"), None)
    sq = lambda lon, lat, d=0.006: [round(lon - d, 4), round(lat - d, 4), round(lon + d, 4), round(lat + d, 4)]  # noqa: E731
    return [
        {"key": "crops:farmer", "sector": "crops", "persona": "farmer", "title": "My field near Nagpur", "goal": "Know if my crop needs water",
         "state": {"area_id": area["id"], "layer": "severity", "point": list(field)},
         "watch": [{"kind": "field", "name": "My field", "bbox": sq(*field, 0.0015), "monitor": ["stress", "leaf_water", "weak_patches"]}]},
        {"key": "crops:officer", "sector": "crops", "persona": "officer", "title": "Field visits this week", "goal": "Plan this week's field visits",
         "state": {"area_id": area["id"], "layer": "severity"},
         "watch": [{"kind": "area", "name": "Nagpur city fringe", "bbox": CITY, "monitor": ["stress", "chlorophyll", "growth_stage"]}]},
        {"key": "crops:state", "sector": "crops", "persona": "state", "title": "Season trend, Nagpur", "goal": "Watch the trend across the season",
         "state": {"area_id": area["id"], "layer": "severity"}, "watch": []},
        {"key": "crops:researcher", "sector": "crops", "persona": "researcher", "title": "Red-edge method check", "goal": "Check the method against ground truth",
         "state": {"area_id": area["id"], "layer": "ndre"}, "watch": []},
        {"key": "water:lakes_cell", "sector": "water", "persona": "lakes_cell", "title": "Which lake to clean first", "goal": "Decide which lake to clean first",
         "state": {"area_id": area["id"], "layer": "algae"},
         "watch": [{"kind": "lake", "name": n, "bbox": sq(L["lon"], L["lat"]), "monitor": ["algae", "weed", "mud"]} for n, L in lakes.items() if L["named"]]},
        {"key": "water:pollution_board", "sector": "water", "persona": "pollution_board", "title": "Lake inspections", "goal": "Target inspections",
         "state": {"area_id": area["id"], "layer": "mud"}, "watch": []},
        {"key": "water:resident", "sector": "water", "persona": "resident", "title": f"{futala['name']} committee", "goal": "Know if my lake is improving",
         "state": {"area_id": area["id"], "layer": "weed", "lake": futala["name"]},
         "watch": [{"kind": "lake", "name": futala["name"], "bbox": sq(futala["lon"], futala["lat"]), "monitor": ["weed", "algae"]}]},
        {"key": "water:researcher", "sector": "water", "persona": "researcher", "title": "Algae index check", "goal": "Compare indices across dates",
         "state": {"area_id": area["id"], "layer": "algae"}, "watch": []},
        {"key": "methane:pollution_board", "sector": "methane", "persona": "pollution_board", "title": "Landfill methane checks", "goal": "Check known sites after each pass",
         "state": {"area_id": emit["id"] if emit else None, "layer": "rgb"},
         "watch": [{"kind": "site", "name": "Bhandewadi dumpsite", "bbox": sq(79.142, 21.140, 0.02), "monitor": ["plumes", "rate"]}]},
        {"key": "methane:researcher", "sector": "methane", "persona": "researcher", "title": "Methane detector validation", "goal": "Check the method against ground truth",
         "state": {"area_id": emit["id"] if emit else None, "layer": "swir"}, "watch": []},
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--reset", action="store_true", help="delete this account's demo sessions first")
    a = ap.parse_args()
    area = city_area()
    rows = personas(area)
    with psycopg.connect(settings.supabase_db_url) as c:
        uid = c.execute("select id from auth.users where email = %s", (a.email,)).fetchone()
        if not uid:
            raise SystemExit(f"no Supabase user {a.email}")
        uid = uid[0]
        if a.reset:
            c.execute("delete from public.chat_sessions where user_id = %s and state ? 'demo'", (uid,))
        for p in rows:
            have = c.execute("select id from public.chat_sessions where user_id = %s and state->>'demo' = %s", (uid, p["key"])).fetchone()
            if have:
                print("exists", p["key"], have[0])
                continue
            sid = str(uuid.uuid4())
            state = {**p["state"], "demo": p["key"]}
            c.execute("insert into public.chat_sessions (id, user_id, sector, persona, goal, title, state, context) values (%s,%s,%s,%s,%s,%s,%s,%s)",
                      (sid, uid, p["sector"], p["persona"], p["goal"], p["title"], json.dumps(state),
                       json.dumps({"area": "Nagpur", "sector": p["sector"], "goal": p["goal"]})))
            for w in p["watch"]:
                b = w["bbox"]
                c.execute("insert into public.watch_items (user_id, session_id, sector, kind, name, geom, bbox, monitor, source, area_id) "
                          "values (%s,%s,%s,%s,%s, ST_MakeEnvelope(%s,%s,%s,%s,4326), %s, %s, 'agent', %s)",
                          (uid, sid, p["sector"], w["kind"], w["name"], *b, json.dumps(b), w["monitor"], p["state"].get("area_id")))
            print("created", p["key"], sid)
        c.commit()


if __name__ == "__main__":
    main()
