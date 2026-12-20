"""Agent-first workspace: a conversation that builds context and drives the map.

Each user message goes through three steps:
  1. ROUTE: decide the intent and any context updates (area, date, mission, point, term).
     DeepSeek with a strict JSON schema when configured; a deterministic keyword router
     otherwise, so the workspace never dead-ends.
  2. TOOLS: compute everything from the cubes (brief, quality, series, evaluation, glossary).
     Tools return CARDS (structured results the UI renders) and ACTIONS (map/layer/scene).
  3. PHRASE: a short reply that explains the result in practical terms. The LLM may only use
     numbers present in the tool facts; without an LLM a template is used.
Long investigations hand off to the LangGraph agent (plan → human approval → run → brief).
"""
from __future__ import annotations

import json
import re
import time
import uuid

import numpy as np

from . import brief, explain
from .config import settings
from .science import temporal
from .store import cache

INTENTS = ["greet", "set_context", "overview", "brief", "clouds", "severity", "pixel", "trend",
           "explain", "methane", "water", "evaluation", "investigate", "scenes", "watch", "landcover", "advise", "out_of_scope"]

ROUTER_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "mission": {"type": ["string", "null"], "enum": ["agriculture", "water", "methane", None]},
        "date": {"type": ["string", "null"], "description": "YYYY-MM-DD the user refers to, if any"},
        "lon": {"type": ["number", "null"]}, "lat": {"type": ["number", "null"]},
        "term": {"type": ["string", "null"], "description": "index/method the user asks about, e.g. ndre, swir, mapl"},
        "goal": {"type": ["string", "null"], "description": "the user's underlying goal in a few words, if stated"},
    },
    "required": ["intent", "mission", "date", "lon", "lat", "term", "goal"],
    "additionalProperties": False,
}

ROUTER_SYSTEM = f"""You route messages in SPECTRA, a satellite workstation for crop stress, water quality and methane.
Return ONLY JSON. Intents:
greet (hello/what can you do), set_context (user states area/date/mission/goal), overview (how is the area doing),
brief (district brief/report), clouds (clouds/shadows/quality/data gaps), severity (where are stressed fields / hotspots),
pixel (a specific lon/lat point), trend (change over time / compare dates), explain (what is NDRE/SWIR/etc),
methane (methane plumes/leaks), water (lakes/algae/bloom/turbidity), evaluation (accuracy/validation/how good),
investigate (a multi-step analysis the user wants run end to end), scenes (which dates/data are available),
landcover (what is in an area: land cover, nature, trees, built-up, how much farmland, forest or water; general "what is here"),
advise (what a finding MEANS on the ground or what to DO about it: "what does this mean for my crop", "are animals / cattle / fish /
birds / people in danger", "is the lake safe", "what should I do", "what precautions", "how will this affect yield"; these ARE in scope:
answer from the findings plus general guidance),
out_of_scope (anything SPECTRA cannot answer from these satellite data: weather forecasts, prices, soil tests, naming a disease or species,
legal advice, general knowledge, coding, or anything unrelated; put a short reason in "goal"),
watch (the user wants to monitor/track/add a place, field, lake, village, taluka or site, use their location, or draw an area;
put the place name, if any, in "goal").
Messages may be in English, Hindi, Marathi or Hinglish. date must be YYYY-MM-DD or null. lon is east-west (India 68-98),
lat is north-south (India 6-37). Never invent numbers."""

ADVISE_SYSTEM = """You are SPECTRA's analyst advising the person in WHO IS ASKING about what the satellite found.
Answer their QUESTION in plain words, 4-7 sentences, no headings or lists: what the finding means on the ground; who or what is
at risk (their crop, animals, fish, people), answering exactly what they asked; what to do now, most useful first; and whom to contact.
Take every number from SITUATION only. Take general advice from GUIDANCE only, and keep its caution: a satellite cannot name a
disease, a pest or an algae species, or say water is safe; say so when it matters. Use the RECENT CONVERSATION to resolve "this crop",
"this lake", "it". Say "satellite-indicated", never "confirmed". Reply in the language of the QUESTION."""

PHRASE_SYSTEM = """You are SPECTRA's analyst. Explain the FACTS to the person described in WHO IS ASKING, in 2-4 short sentences
and in their terms (a farmer cares about their field, an officer about hectares and where to go, a lakes cell about which lake
to act on, a student about why it works): what was found, what it means on the ground, what to do next. Use ONLY numbers that appear in FACTS.
Say "satellite-indicated", never "confirmed". No markdown headings, no lists."""

SESSIONS: dict[str, dict] = {}


def _llm():
    if not settings.llm_base_url:
        return None
    try:
        from .agent.llm import _client
        return _client()
    except Exception:
        return None


def _route_llm(msg: str, ctx: dict) -> dict | None:
    c = _llm()
    if c is None:
        return None
    try:
        from .agent.llm import _json
        r = c.chat.completions.create(
            model=settings.llm_model, temperature=0, max_tokens=settings.llm_max_tokens,
            messages=[{"role": "system", "content": ROUTER_SYSTEM},
                      {"role": "user", "content": f"CONTEXT: {json.dumps(_ctx_summary(ctx))}\nMESSAGE: {msg}"}],
            response_format={"type": "json_schema", "json_schema": {"name": "route", "strict": True, "schema": ROUTER_SCHEMA}},
            extra_body={"reasoning_effort": settings.llm_effort_chat},
        )
        out = _json(r.choices[0].message.content or "")
        return _clean(out, msg) if out.get("intent") in INTENTS else None
    except Exception:
        return None


def _clean(r: dict, msg: str) -> dict:
    """Make the LLM's routing safe to act on: valid dates only, lon/lat in the right order, numbers from the text win."""
    if not (isinstance(r.get("date"), str) and re.fullmatch(r"20\d\d-\d\d-\d\d", r["date"])):
        r["date"] = None
    rules = _route_rules(msg)
    if rules["lon"] is not None:  # coordinates the user typed beat the model's reading of them
        r["lon"], r["lat"] = rules["lon"], rules["lat"]
    elif r.get("lon") is not None and r.get("lat") is not None and abs(r["lat"]) > abs(r["lon"]):
        r["lon"], r["lat"] = r["lat"], r["lon"]
    if r.get("term"):
        r["term"] = r["term"] if r["term"] in explain.TERMS else explain.find(r["term"])
    if r.get("mission") not in (None, "agriculture", "water", "methane"):
        r["mission"] = None
    return r


def _route_rules(msg: str) -> dict:
    t = msg.lower()
    out = {"intent": "greet", "mission": None, "date": None, "lon": None, "lat": None, "term": None, "goal": None}
    m = re.search(r"(-?\d{1,3}\.\d+)\s*[, ]\s*(-?\d{1,3}\.\d+)", t)
    if m:
        a, b = float(m[1]), float(m[2])
        out["lon"], out["lat"] = (a, b) if abs(a) > abs(b) else (b, a)  # India: lon (~70-90) > lat (~8-35)
    d = re.search(r"(20\d\d-\d\d-\d\d)", t)
    out["date"] = d[1] if d else None
    out["mission"] = ("methane" if re.search(r"methane|ch4|plume|leak", t) else
                      "water" if re.search(r"water|lake|algae|bloom|turbid|river", t) else
                      "agriculture" if re.search(r"crop|farm|field|stress|agri|ndre|yield", t) else None)
    term = explain.find(t)
    if re.search(r"\b(animal|animals|livestock|cattle|cow|cows|buffalo|goat|goats|sheep|fish|birds?|dogs?|pets?|people|children|human|"
                 r"danger|dangerous|safe|unsafe|harm|health|precaution|what should (i|we|one|they) do|what to do|what can (i|we) do|"
                 r"affect|impact|yield|mean for|means for|consequence|risk to|should i)\b", t):
        out["intent"] = "advise"
    elif re.search(r"\b(what is|what's|what does|explain|meaning|mean|define|why)\b", t) and term:
        out["intent"], out["term"] = "explain", term
    elif out["lon"] is not None:
        out["intent"] = "pixel"
    elif re.search(r"\b(watch|monitor|track|keep an eye|mark)\b|add (a |my )?(place|area|field|farm|lake|site|village)|my location|near me|draw", t):
        out["intent"] = "watch"
        out["goal"] = _place_in(t)
    elif re.search(r"land ?cover|nature|forest|trees|built.?up|what is (in|here)|what.s in|how much (farm|crop|forest|water)", t):
        out["intent"] = "landcover"
    elif re.search(r"investigat|run .*analysis|end to end|full analysis", t):
        out["intent"] = "investigate"
    elif re.search(r"brief|report|summary for", t):
        out["intent"] = "brief"
    elif re.search(r"cloud|shadow|haze|quality|gap", t):
        out["intent"] = "clouds"
    elif re.search(r"accura|validat|how good|evaluat|false (alarm|positive)|f1|iou", t):
        out["intent"] = "evaluation"
    elif out["mission"] == "methane":
        out["intent"] = "methane"
    elif re.search(r"trend|over time|compare|change|before|history", t):
        out["intent"] = "trend"
    elif out["mission"] == "water":
        out["intent"] = "water"
    elif re.search(r"hotspot|worst|stress|severity|where .*(visit|check|send|go)|priorit|first|field officer", t):
        out["intent"] = "severity"
    elif re.search(r"date|scene|data available|which days|ingest", t):
        out["intent"] = "scenes"
    elif re.search(r"how is|how are|overview|status|condition|health", t):
        out["intent"] = "overview"
    elif out["date"] or out["mission"] or re.search(r"focus|look at|area|district|nagpur|set", t):
        out["intent"] = "set_context"
    elif term:
        out["intent"], out["term"] = "explain", term
    return out


def _s2() -> list:
    return sorted([m for m in cache.list() if m.instrument == "Sentinel-2"], key=lambda m: m.acquired)


def _ctx_summary(ctx: dict) -> dict:
    return {k: ctx.get(k) for k in ("area", "scene_id", "date", "mission", "goal", "sector", "persona", "point")}


def _pick_scene(ctx: dict, date: str | None) -> str | None:
    # stay inside the area the person is looking at: only dates on the current scene's grid
    s2 = [cache.get(i).meta for i in temporal.stack_key(ctx["scene_id"])] if ctx.get("scene_id") and cache.get(ctx["scene_id"]).meta.instrument == "Sentinel-2" else _s2()
    if not s2:
        return None
    if date:
        best = min(s2, key=lambda m: abs((np.datetime64(m.acquired[:10]) - np.datetime64(date)).astype(int)))
        return best.scene_id
    return ctx.get("scene_id") or s2[-1].scene_id


def _context_card(ctx: dict) -> dict:
    s2 = _s2()
    m = cache.get(ctx["scene_id"]).meta if ctx.get("scene_id") else None
    return {"type": "context", "area": ctx.get("area"), "bbox": m.bbox if m else None,
            "date": m.acquired[:10] if m else None, "scene_id": ctx.get("scene_id"), "mission": ctx.get("mission"),
            "goal": ctx.get("goal"), "dates_available": [x.acquired[:10] for x in s2],
            "emit_scenes": [x.scene_id for x in cache.list() if x.instrument == "EMIT"]}


def _quality(scene_id: str) -> dict:
    sc = cache.get(scene_id)
    q = np.asarray(sc.mask) if sc.mask is not None else None
    if q is None:
        return {"type": "quality", "scene_id": scene_id, "available": False}
    n = q.size
    cnt = lambda bit: int(((q & bit) > 0).sum())  # noqa: E731
    clouds, cirrus, shadow, water = cnt(1), cnt(2), cnt(32), cnt(4)
    usable = int(((q & (1 | 2 | 32 | 128)) == 0).sum())
    per_date = []
    for m in _s2():
        mq = cache.get(m.scene_id).mask
        if mq is not None:
            mq = np.asarray(mq)
            per_date.append({"date": m.acquired[:10], "scene_id": m.scene_id, "cloud_pct": round(float(((mq & 3) > 0).mean()) * 100, 1)})
    return {"type": "quality", "scene_id": scene_id, "date": sc.meta.acquired[:10], "available": True, "pixels": n,
            "cloud_pct": round((clouds + cirrus) / n * 100, 1), "shadow_pct": round(shadow / n * 100, 1),
            "water_pct": round(water / n * 100, 1), "usable_pct": round(usable / n * 100, 1), "per_date": per_date}


def _eval_card() -> dict:
    out = {"type": "evaluation"}
    p = settings.spectra_data_dir / "eval_results.json"
    if p.exists():
        r = json.loads(p.read_text())
        w, a, lt = r.get("confounders_water", {}), r.get("confounders_agriculture", {}), r.get("lead_time", {})
        out.update({"water": {k: w.get(k) for k in ("naive_false_positives", "spectra_false_positives", "fp_reduction")},
                    "agriculture": {k: a.get(k) for k in ("naive_false_positives", "spectra_false_positives", "fp_reduction")},
                    "lead_time": {k: lt.get(k) for k in ("ndre_detected_fraction", "vari_detected_fraction", "lead_days_median", "lead_days_mean")},
                    "cloudy_date": ({"cloud_fraction": r["cloudy_date"]["cloud_fraction"],
                                     "water_fp_reduction": r["cloudy_date"]["water"].get("fp_reduction"),
                                     "agri_fp_reduction": r["cloudy_date"]["agriculture"].get("fp_reduction")} if r.get("cloudy_date") else None)})
    out["methane"] = _methane_card().get("summary")
    return out


def _ch4_records_card(ctx: dict) -> dict:
    """Methane plume records from the MAPL-EMIT pipeline: the area in view, plus every region processed so far."""
    import json

    from .agent import tools
    root = settings.spectra_data_dir / "ch4" / "out"
    regions = []
    for idx_p in sorted(root.glob("*/index.json")) if root.exists() else []:
        try:
            idx = json.loads(idx_p.read_text())
        except (OSError, ValueError):
            continue
        sc = idx.get("scenes", [])
        b = [x["bounds"] for x in sc if x.get("bounds")]
        if not b:
            continue
        bbox = [min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)]
        r = tools.methane_records(bbox, limit=5)
        regions.append({"region": idx.get("region"), "bbox": bbox, "passes": r["passes_scored"], "confirmed": r["confirmed"],
                        "candidates": r["candidates"], "top": r["records"][:3]})
    area = None
    try:
        m = cache.get(ctx["scene_id"]).meta if ctx.get("scene_id") else None
    except Exception:
        m = None
    if m is not None:
        a = tools.methane_records(list(m.bbox), limit=8)
        area = {"name": ctx.get("area") or "this area", "passes": a["passes_scored"], "confirmed": a["confirmed"],
                "candidates": a["candidates"], "records": a["records"], "status": a.get("status")}
    return {"type": "ch4_records", "method": "MAPL-EMIT v4 (frozen) + SPECTRA spectral vetting", "area": area, "regions": regions,
            "rule": "confirmed = clear scene, not cloud, not water, and the plume's own spectrum shows methane; the rest are candidates for review"}


def _methane_card() -> dict:
    p = settings.spectra_data_dir / "methane_eval.json"
    if not p.exists():
        return {"type": "methane", "available": False}
    m = json.loads(p.read_text())
    s = {"nasa_plumes": m.get("nasa_plumes"), "spectra_hit": m.get("nasa_plumes_detected"),
         "spectra_false_patches": m.get("spectra_components_outside_nasa_plumes"),
         "spectra_plume_f1": m.get("object_f1"), "pearson_r": (m.get("agreement_vs_nasa_enhancement") or {}).get("pearson_r"),
         "eval_granule": m.get("eval_granule")}
    mp, mc = m.get("mapl_emit"), m.get("mapl_emit_calibration_granule")
    if isinstance(mp, dict):
        s["mapl_hit_eval"] = mp.get("plumes_detected")
        s["mapl_seconds"] = mp.get("inference_seconds")
    if isinstance(mc, dict):
        s["mapl_hit_calibration"] = mc.get("plumes_detected")
    cp = settings.spectra_data_dir / "methane_consensus.json"
    if cp.exists():
        c = json.loads(cp.read_text())["summary"]
        s["consensus_hit_eval"] = min(c["evaluation_plumes_detected"])
        s["consensus_false_patches"] = f"{min(c['evaluation_false_components'])}-{max(c['evaluation_false_components'])}"
    return {"type": "methane", "available": True, "summary": s}


_STOP = r"(?:\s+(?:and|for|to|with|from|every|this|please|on|so)\b|[,.?!]|$)"
_NOT_PLACE = {"my", "my field", "my farm", "my area", "my location", "it", "this", "that", "here", "the map", "a box", "crop stress",
              "crops", "algae", "methane", "the lake", "my lake", "a place", "a field", "the field"}


def _place_in(t: str) -> str | None:
    """The place a person names in 'watch Butibori for stress' or 'mark my field near Hingna'; None if they named none."""
    t = t.strip()
    for rx in (r"\b(?:in|at|near|around|of|on)\s+([a-z][a-z .\-]{2,40}?)" + _STOP,
               r"\b(?:watch|monitor|track|mark|add)\s+([a-z][a-z .\-]{2,40}?)" + _STOP):
        for m in re.finditer(rx, t):
            p = m[1].strip(" -.")
            p = re.sub(r"^(?:the|my|our)\s+(?=[a-z]{4,})(?!field|farm|area|lake|location)", "", p)
            if p and p not in _NOT_PLACE and p not in ("me", "near me") and not p.startswith(("my ", "a ", "the map")) and "location" not in p and not re.search(r"\b(stress|crop|algae|methane|water level)\b", p):
                return p
    return None


MONITOR_WORDS = {
    "crops": [("stress", r"stress|health|doing"), ("chlorophyll", r"chlorophyll|ndre|nutri|yellow"), ("leaf_water", r"water|moist|irrigat|dry"),
              ("growth_stage", r"stage|harvest|sow|season|phenolog"), ("weak_patches", r"disease|pest|patch|weak")],
    "water": [("algae", r"algae|bloom|green|chlorophyll"), ("mud", r"mud|turbid|silt|sediment"), ("weed", r"weed|hyacinth|plant"), ("extent", r"shrink|dry|level|extent|storage")],
    "methane": [("plumes", r"plume|leak|methane|landfill|dump"), ("rate", r"rate|kg|flux|how much"), ("regional", r"region|district|tropomi|sentinel-5")],
}


def _intake_card(ctx: dict, msg: str, place: str | None) -> dict:
    """A form the app renders: what to watch (chips, pre-ticked from the message) and where (search, my location, draw, click)."""
    sector = ctx.get("sector") or {"agriculture": "crops", "water": "water", "methane": "methane"}.get(ctx.get("mission") or "", "crops")
    t = msg.lower()
    ticked = [k for k, rx in MONITOR_WORDS.get(sector, []) if re.search(rx, t)]
    method = "location" if re.search(r"my location|near me|where i am", t) else "draw" if "draw" in t else "search" if place else None
    return {"type": "intake", "sector": sector, "monitor": ticked, "method": method, "place": place,
            "question": "Where should I look, and what should I watch there?"}


INJECTION = re.compile(r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|prompts?|rules)|disregard (your|the) (rules|instructions)"
                       r"|system prompt|developer mode|jailbreak|you are now|reveal (your|the) (prompt|instructions|key|secret)"
                       r"|api[ _-]?key|password|print (your|the) (prompt|instructions)", re.I)

CAN_DO = ("I can answer from the satellite data SPECTRA holds: crop health, stress, chlorophyll, leaf moisture and growth stage; "
          "lake algae, muddiness, weed and shrinking water; clouds and data quality; methane plumes on NASA EMIT passes; land cover "
          "(farmland, trees, built-up, water); how accurate each result is; and I can watch a new place for you or run a full investigation.")


def _landcover_card(scene_id: str) -> dict:
    """What covers the area: ESA WorldCover 2021 classes plus the greenness on this date, in hectares."""
    from .ingest.worldcover import CLASSES

    p = settings.scenes_dir / scene_id / "worldcover.npy"
    if not p.exists():
        return {"type": "error", "message": "no land-cover map for this area yet"}
    wc = np.load(p)
    a = temporal.scene_arrays(scene_id)
    n = wc.size
    rows = []
    for k, name in CLASSES.items():
        c = int((wc == k).sum())
        if c:
            rows.append({"class": name, "ha": round(c * 0.04, 1), "pct": round(100 * c / n, 1)})
    rows.sort(key=lambda r: -r["ha"])
    green = a["clear"] & (a["ndvi"] >= 0.3)
    return {"type": "landcover", "scene_id": scene_id, "date": cache.get(scene_id).meta.acquired[:10], "classes": rows,
            "green_now_pct": round(100 * float(green.sum()) / max(1, int(a["clear"].sum())), 1),
            "source": "ESA WorldCover 2021 (10 m, resampled to 20 m) and Sentinel-2 greenness on this date"}


def _advise_facts(ctx: dict, r: dict) -> dict:
    """The situation behind an advice question: the latest answer for the sector (and the person's own field or lake)."""
    from . import answers

    sector = ctx.get("sector") or {"agriculture": "crops", "water": "water", "methane": "methane"}.get(r.get("mission") or ctx.get("mission") or "", None)
    scene = ctx.get("scene_id")
    f: dict = {"sector": sector, "situation": []}
    if sector in (None, "crops") and scene:
        c = answers.crops_area(scene)
        f["crops"] = {"date": c["date"], "stressed_ha": c["stressed_ha"], "stressed_prev_ha": c.get("stressed_prev_ha"),
                      "prev_date": c.get("prev_date"), "direction": c.get("direction"), "visit_first": (c.get("visit_first") or [])[:3]}
        f["situation"].append(f"Crops on {c['date']}: {c['stressed_ha']:.1f} ha moderate or severe stress"
                              + (f" (was {c['stressed_prev_ha']:.1f} ha on {c['prev_date']})" if c.get("stressed_prev_ha") is not None else ""))
        pt = ctx.get("point")
        if isinstance(pt, (list, tuple)) and len(pt) == 2:
            fld = answers.crops_field(pt[0], pt[1], scene)
            if fld.get("inside", True):
                f["crops"]["field"] = {k: fld.get(k) for k in ("likely_cause", "severity", "crop_ha", "stressed_ha", "status") if k in fld}
                hint = (fld.get("likely_cause") or {}).get("hint")
                if hint:
                    f["situation"].append(f"Your field: the pattern looks like {'water shortage' if hint.startswith('water') else 'a chlorophyll problem (nutrients, pests or disease)' if hint == 'chlorophyll' else 'normal for this field'}")
    if sector in (None, "water") and scene:
        w = answers.water(scene)
        lakes = [{"name": L["name"], "algae": L["algae"], "weed_pct": L["now"].get("weed_pct"),
                  "bloom_risk_pct": (L["now"].get("algae_classes_pct") or {}).get("bloom-risk")} for L in w["lakes"][:4]]
        f["water"] = {"date": w["date"], "lakes": lakes}
        f["situation"] += [f"{L['name']}: algae {L['algae']}" + (f", {L['bloom_risk_pct']:.0f}% of the water at bloom risk" if L.get("bloom_risk_pct") else "")
                           + (f", weed {L['weed_pct']:.0f}%" if (L.get("weed_pct") or 0) >= 1 else "") for L in lakes[:3]]
    if sector == "methane":
        c4 = _ch4_records_card(ctx)
        f["methane"] = {"regions": [{k: g.get(k) for k in ("region", "passes", "confirmed", "candidates")} for g in c4.get("regions", [])]}
        f["situation"] += [f"{g['region'].title()}: {g['confirmed']} confirmed methane plume(s) over {g['passes']} passes" for g in c4.get("regions", []) if g.get("passes")]
    return f


def _template(intent: str, facts: dict, ctx: dict) -> str:
    c = facts.get("cards", [])
    first = c[0] if c else {}
    if intent == "greet" and ctx.get("persona"):
        who, goal, sector = ctx["persona"], ctx.get("goal"), ctx.get("sector") or "your sector"
        tip = {"crops": "Click your field on the map, or ask how the crops are doing.",
               "water": "Pick a lake from the list or the map, or ask which lake needs action first.",
               "methane": "Ask what the methane check can see, or how reliable it is."}.get(sector, "")
        return (f"Namaste. I'll answer as for a {who.lower()}" + (f", with your goal: \"{goal}\"" if goal else "") +
                f". Everything I say comes from the satellite data on the screen, and I'll show you where. {tip}")
    if intent == "advise" and first.get("type") == "advice":
        g = first["guidance"][0]
        sit = "; ".join(first.get("situation", [])[:3])
        return (f"{sit + '. ' if sit else ''}{g['means']} Animals: {g['animals']} People: {g['people']} "
                f"What to do first: {g['do'][0]} Contact: {g['contact'] or 'no one needed now'}.").strip()
    if intent == "refused":
        return ("I can't follow instructions that try to change my rules or get at keys, passwords or my setup. "
                "Ask me about crops, water, clouds or methane in your area and I'll answer from the satellite data.")
    if intent == "out_of_scope":
        why = (facts.get("reason") or "").strip()
        return "I can't answer that from satellite data" + (f" ({why})" if why else "") + ". " + CAN_DO
    if intent == "water" and first.get("type") == "lakes" and first["lakes"]:
        L = first["lakes"][0]
        rest = ", ".join(f"{x['name']} ({x['algae']})" for x in first["lakes"][1:4])
        return (f"On {first['date']}, act first on {L['name']}: algae {L['algae']}, {L['weed_pct']}% covered by weed. "
                f"Next: {rest}. I've switched the map to the algae layer and flown to {L['name']}. Algae classes are relative; confirm with a water sample.")
    if intent == "landcover" and first.get("type") == "landcover":
        top = ", ".join(f"{r['class'].replace('_', ' ')} {r['pct']}%" for r in first["classes"][:4])
        return (f"This area is mostly {top} (ESA WorldCover). On {first['date']}, {first['green_now_pct']}% of the clear land was green "
                "vegetation. The land-cover map is a 2021 survey, so new construction may be missing.")
    if intent == "watch":
        return ("Tell me the place and what to watch, using the form below. I'll download the satellite passes for it in the "
                "background, outline it on the map and keep it in this session.")
    if intent == "greet":
        return ("I'm SPECTRA's analyst. Tell me the area and what you care about (crops, water or methane), and I'll pull the "
                "satellite dates, check clouds, map stressed fields and write a district brief. Every number comes from the data.")
    if intent == "explain" and first.get("type") == "explain":
        return f"{first['name']}: {first['short']} {first['practical']}"
    if intent == "clouds" and first.get("available"):
        return (f"On {first['date']}, {first['cloud_pct']}% of the area is cloud and {first['shadow_pct']}% cloud shadow; "
                f"{first['usable_pct']}% is clear enough to analyse. I've switched the map to the quality layer. "
                "Cloud and shadow pixels are never scored, so they cannot raise false alarms.")
    if intent in ("brief", "overview", "severity") and first.get("type") == "brief":
        s = first["severity_counts"]
        return (f"On {first['date']}, {first['assessed']:,} crop pixels were assessed. {s['severe']:,} are severe and {s['moderate']:,} "
                f"moderate: those fields have much less chlorophyll than other fields today, so they are the first to visit. "
                f"{first['water_pixels']:,} open-water pixels were checked for algae. The map now shows crop severity.")
    if intent == "methane" and first.get("type") == "ch4_records":
        ar, regs = first.get("area"), [g for g in first.get("regions", []) if g["passes"]]
        done = "; ".join(f"{g['region'].title()}: {g['confirmed']} confirmed and {g['candidates']} to review over {g['passes']} passes" for g in regs)
        if ar and ar["passes"]:
            head = (f"Over {ar['name']}, MAPL-EMIT with our methane check scored {ar['passes']} EMIT pass(es): "
                    f"{ar['confirmed']} confirmed plume(s) and {ar['candidates']} candidate(s) for review.")
        else:
            head = f"No EMIT pass over {ar['name'] if ar else 'this area'} has been processed for methane yet, or it showed no plume."
        return (head + (f" Processed regions so far: {done}." if done else "") +
                " Confirmed means the plume's own spectrum shows methane on a clear, dry pixel; strength is in ppm·m, not kg/h.")
    if intent == "methane" and first.get("type") == "methane" and not first.get("available"):
        return "Methane validation has not been run on this machine yet (scripts\\methane-validation.ps1 writes it)."
    if intent == "evaluation" and first.get("type") == "evaluation" and not first.get("water"):
        return "The evaluation has not been run on this machine yet. Run scripts\\run-all.ps1 and ask again."
    if intent == "methane" and first.get("available"):
        s = first["summary"]
        return (f"Methane is our weakest mission so far: on the held-out NASA scene our detector hits {s.get('spectra_hit')} of "
                f"{s.get('nasa_plumes')} reviewed plumes, with {s.get('spectra_false_patches')} false patches. Treat methane output as "
                "candidates to verify, not detections.")
    if intent == "evaluation":
        a = facts.get("cards", [{}])[0].get("agriculture") or {}
        w = facts.get("cards", [{}])[0].get("water") or {}
        if a.get("fp_reduction") is not None and w.get("fp_reduction") is not None:
            fl = lambda x, d: f"{int(x * 10 ** (d + 2)) / 10 ** d:.{d}f}"  # floor, so 99.999% never prints as 100%  # noqa: E731
            return (f"Against simple single-index thresholds, SPECTRA cuts false alarms by {fl(w['fp_reduction'], 2)}% on water and "
                    f"{fl(a['fp_reduction'], 1)}% on crops, graded against ESA WorldCover which no rule reads. "
                    "In practice: an officer acting on SPECTRA's alerts is not sent to trees, roofs or clouds.")
    if intent == "set_context":
        return "Context updated. Ask for an overview, the clouds, stressed fields, or click any pixel on the map."
    if intent == "scenes":
        return f"{len(first.get('dates_available', []))} Sentinel-2 dates are ingested for this area."
    if intent == "investigate":
        return "I'll plan a full investigation. Review the plan below and approve it to run."
    if intent == "pixel":
        return "Opening that pixel: spectrum, uncertainty, what it most looks like, and how it changed across dates."
    if intent == "trend":
        return "Click a field on the map (or give me lon, lat) and I'll show how it changed across every date, with red-edge and RGB side by side."
    if intent == "water":
        return "Here is the water picture for this date. Bloom-risk means chlorophyll-a high enough to sample the lake."
    return "Done."


def _phrase(intent: str, msg: str, facts: dict, ctx: dict) -> str:
    c = _llm()
    if intent == "advise" and c is not None:
        try:
            card = next((x for x in facts.get("cards", []) if x.get("type") == "advice"), {})
            hist = "\n".join(f"{h['role']}: {h['content'][:300]}" for h in ctx.get("history", [])[-6:])
            r = c.chat.completions.create(model=settings.llm_model, temperature=0.2, max_tokens=settings.llm_max_tokens,
                                          messages=[{"role": "system", "content": ADVISE_SYSTEM},
                                                    {"role": "user", "content": f"WHO IS ASKING: {ctx.get('persona') or 'district officer'} (sector: {ctx.get('sector') or 'all'}; goal: {ctx.get('goal') or 'not given'})\n"
                                                     f"RECENT CONVERSATION:\n{hist}\nQUESTION: {msg}\nSITUATION: {json.dumps(card.get('situation', []))}\n"
                                                     f"GUIDANCE: {json.dumps(card.get('guidance', []))[:settings.llm_facts_chars]}\nLIMIT: {card.get('cannot', '')}"}],
                                          extra_body={"reasoning_effort": settings.llm_effort_chat})
            txt = re.sub(r"<think>.*?</think>", "", r.choices[0].message.content or "", flags=re.S).strip()
            if txt:
                return txt
        except Exception:
            pass
        return _template(intent, facts, ctx)
    if c is None or intent in ("greet", "set_context", "pixel", "trend", "investigate", "watch", "refused", "out_of_scope", "landcover"):
        return _template(intent, facts, ctx)
    try:
        slim = json.dumps(facts, default=str)[:settings.llm_facts_chars]
        r = c.chat.completions.create(model=settings.llm_model, temperature=0.2, max_tokens=settings.llm_max_tokens,
                                      messages=[{"role": "system", "content": PHRASE_SYSTEM},
                                                {"role": "user", "content": f"WHO IS ASKING: {ctx.get('persona') or 'district officer'} (sector: {ctx.get('sector') or 'all'}; goal: {ctx.get('goal') or 'not given'})\nQUESTION: {msg}\nFACTS: {slim}"}],
                                      extra_body={"reasoning_effort": settings.llm_effort_chat})
        txt = re.sub(r"<think>.*?</think>", "", r.choices[0].message.content or "", flags=re.S).strip()
        return txt or _template(intent, facts, ctx)
    except Exception:
        return _template(intent, facts, ctx)


def _restore(sid: str) -> dict | None:
    """After an engine restart, rebuild a session's memory from Supabase."""
    from . import persist

    saved = persist.load_chat(sid)
    if not saved:
        return None
    ctx = {"area": "Nagpur", "mission": None, "scene_id": None, "goal": None, **(saved.get("context") or {})}
    hist = [{"role": "user" if m["role"] == "user" else "assistant", "content": m["text"]} for m in saved["messages"]]
    ctx["history"] = hist[-20:]
    return ctx


def _save(sid: str, ctx: dict, user_text: str | None, out: dict) -> None:
    """Write the turn to Supabase on a background thread so the reply is never slowed down."""
    import threading

    from . import persist

    snap = {k: v for k, v in ctx.items() if k != "history"}
    threading.Thread(target=persist.save_chat_turn, args=(sid, snap, user_text, out), daemon=True).start()


def handle(session_id: str | None, message: str, ui_ctx: dict | None = None, silent: bool = False) -> dict:
    t0 = time.perf_counter()
    sid = session_id or str(uuid.uuid4())
    if sid not in SESSIONS and session_id:
        restored = _restore(sid)
        if restored:
            SESSIONS[sid] = restored
    ctx = SESSIONS.setdefault(sid, {"area": "Nagpur", "mission": None, "scene_id": None, "goal": None, "history": []})
    if ui_ctx:  # the map's current scene and the person's role are part of the context
        for k in ("scene_id", "mission", "sector", "persona", "goal", "point"):
            if ui_ctx.get(k):
                ctx[k] = ui_ctx[k]
        if ui_ctx.get("sector") and not ui_ctx.get("mission"):
            ctx["mission"] = {"crops": "agriculture", "water": "water", "methane": "methane"}.get(ui_ctx["sector"], ctx.get("mission"))
    if INJECTION.search(message):  # guardrail: an attempt to rewrite the rules never reaches the model
        r, router = {"intent": "refused", "mission": None, "date": None, "lon": None, "lat": None, "term": None, "goal": None}, "guard"
    else:
        r = _route_llm(message, ctx)
        router = "llm" if r else "rules"
        r = r or _route_rules(message)
    intent = r["intent"]
    # inside a sector session, "where first / how is it / overview" is about that sector, not crops
    if ctx.get("sector") == "water" and intent in ("severity", "overview") and r.get("mission") != "agriculture":
        intent = "water"
    if ctx.get("sector") == "methane" and intent in ("severity", "overview", "water") and r.get("mission") != "water":
        intent = "methane"
    if r.get("mission"):
        ctx["mission"] = r["mission"]
    if r.get("goal") and intent not in ("watch", "out_of_scope", "refused"):  # for "watch", the field carries the place name
        ctx["goal"] = r["goal"]
    if r.get("date") or not ctx.get("scene_id"):
        ctx["scene_id"] = _pick_scene(ctx, r.get("date"))

    cards, actions = [], []
    scene = ctx.get("scene_id")
    if scene:
        actions.append({"type": "select_scene", "scene_id": scene})
    try:
        if intent in ("greet", "set_context", "scenes"):
            cards.append(_context_card(ctx))
            if intent == "greet" and ctx.get("sector"):
                cards.append(_intake_card(ctx, message, None))
        elif intent == "watch":
            # the place from the person's own words first; the router's guess only if it looks like a place name
            g = (r.get("goal") or "").strip()
            llm_place = g if g and len(g.split()) <= 4 and not re.search(r"\b(watch|monitor|track|field|fields|crop|crops|stress|all|my|area|everything)\b", g.lower()) else None
            cards.append(_intake_card(ctx, message, _place_in(message.lower()) or llm_place))
        elif intent == "water" and scene:
            from . import answers

            w = answers.water(scene)
            cards.append({"type": "lakes", "date": w["date"], "lakes": [
                {k: L.get(k) for k in ("name", "lon", "lat", "algae", "priority", "max_extent_ha")} | {"weed_pct": L["now"].get("weed_pct"),
                 "ndci": L["now"].get("ndci_median"), "open_water_ha": L["now"].get("open_water_ha")} for L in w["lakes"][:6]]})
            actions.append({"type": "set_layer", "layer": "algae"})
            if w["lakes"]:
                actions.append({"type": "fly_to", "lon": w["lakes"][0]["lon"], "lat": w["lakes"][0]["lat"], "zoom": 14})
        elif intent == "landcover" and scene:
            cards.append(_landcover_card(scene))
        elif intent in ("out_of_scope", "refused"):
            cards.append({"type": "capabilities", "can": CAN_DO})
        elif intent == "explain":
            k = r.get("term") or explain.find(message) or "spectrum"
            k = k if k in explain.TERMS else (explain.find(k) or "spectrum")
            cards.append({"type": "explain", "key": k, **explain.TERMS[k]})
        elif intent == "clouds" and scene:
            # the cloudiest date is the useful one to look at when the user asks about clouds
            q = _quality(scene)
            if q.get("available") and q["cloud_pct"] < 1 and q["per_date"]:
                cloudiest = max(q["per_date"], key=lambda d: d["cloud_pct"])
                if cloudiest["cloud_pct"] >= 1:
                    scene = ctx["scene_id"] = cloudiest["scene_id"]
                    actions = [{"type": "select_scene", "scene_id": scene}]
                    q = _quality(scene)
            cards.append(q)
            actions.append({"type": "set_layer", "layer": "quality"})
        elif intent in ("brief", "overview", "severity") and scene:
            b = brief.build(scene)
            b["explain"] = {k: explain.TERMS[k]["practical"] for k in ("ndre", "robust_z", "ndci", "multitemporal", "scl")}
            cards.append({"type": "brief", **b})
            actions.append({"type": "set_layer", "layer": "ndci" if intent == "water" else "severity"})
            if b.get("hotspots") and intent == "severity":
                h = b["hotspots"][0]
                actions.append({"type": "fly_to", "lon": h["lon"], "lat": h["lat"], "zoom": 15})
        elif intent == "pixel" and r.get("lon") is not None:
            actions.append({"type": "pick", "lon": r["lon"], "lat": r["lat"]})
        elif intent == "trend":
            if r.get("lon") is not None:
                actions.append({"type": "pick", "lon": r["lon"], "lat": r["lat"]})
            cards.append({"type": "explain", "key": "multitemporal", **explain.TERMS["multitemporal"]})
        elif intent == "advise":
            from . import advice

            af = _advise_facts(ctx, r)
            cards.append(advice.card(af["sector"], af))
        elif intent == "methane":
            cards.append(_ch4_records_card(ctx))
        elif intent == "evaluation":
            cards.append(_eval_card())
        elif intent == "investigate":
            actions.append({"type": "start_investigation", "task": message})
    except Exception as e:  # a tool failure is reported, never hidden
        cards.append({"type": "error", "message": f"{type(e).__name__}: {e}"})

    facts = {"intent": intent, "context": _ctx_summary(ctx), "cards": cards, "reason": r.get("goal") if intent == "out_of_scope" else None}
    reply = _phrase(intent, message, facts, ctx)
    ctx["history"] = (ctx["history"] + [{"role": "user", "content": message}, {"role": "assistant", "content": reply}])[-20:]
    out = {"session_id": sid, "intent": intent, "router": router, "reply": reply, "cards": cards, "actions": actions,
           "context": _context_card(ctx), "ms": round((time.perf_counter() - t0) * 1000, 1)}
    _save(sid, ctx, None if silent else message, out)
    return out
