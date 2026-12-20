"""What a finding means on the ground, who or what is at risk, and what to do.

The situation (numbers) always comes from the engine. This file holds the general guidance that turns a finding into
advice: well-established, generic, and worded so it never claims more than a satellite can know. Each entry says who
to contact, because the satellite only says where to look.
"""
from __future__ import annotations

GUIDANCE: dict[str, dict] = {
    "crop_chlorophyll": {
        "means": "Leaves in these fields hold less chlorophyll than other crop fields on the same date.",
        "causes": "Most often a nutrient shortage (nitrogen first: older, lower leaves yellow first), a pest attack or a leaf disease. "
                  "In October to December it can also be normal ripening before harvest.",
        "crops": "If it is a nutrient or pest problem and it is left, yield drops in the weak patches; caught early, a top dressing or spray usually recovers it.",
        "animals": "Crop stress itself does not endanger animals. Fodder from a stressed crop is poorer. If a pesticide is sprayed, keep animals off the field for the waiting period on the label.",
        "people": "No direct risk to people.",
        "do": ["Walk the weak patch first and look at the leaves: yellow lower leaves point to nitrogen, holes or insects under leaves to pests, spots or patches to disease.",
               "Get a soil test (Soil Health Card scheme) before adding fertiliser.",
               "If the crop is close to harvest and the whole field is yellowing evenly, this is likely ripening, not stress."],
        "contact": "Krishi Vigyan Kendra (KVK) or the taluka agriculture officer; Kisan Call Centre 1800-180-1551.",
    },
    "crop_water": {
        "means": "Both leaf water and chlorophyll are falling in these fields: the pattern of a crop running short of water.",
        "causes": "Missed irrigation, a dry spell, or a canal turn that did not reach these fields.",
        "crops": "Water stress at flowering or grain filling cuts yield the most.",
        "animals": "No direct risk to animals.",
        "people": "No direct risk to people.",
        "do": ["Irrigate the weak patch first if water is available; early morning or evening loses less to evaporation.",
               "Mulch or light hoeing keeps the moisture that is there.",
               "Check whether the canal or borewell schedule skipped these fields."],
        "contact": "Taluka agriculture officer or the irrigation department for canal schedules.",
    },
    "algae_bloom": {
        "means": "The lake's water reads as very rich in algae (chlorophyll) on this date: a possible algal bloom.",
        "causes": "Sewage, detergent or fertiliser run-off feeding the algae, warm still water, low inflow.",
        "crops": "Avoid spray-irrigating vegetables that are eaten raw with this water until it is tested.",
        "animals": "Yes, animals can be at risk. Some blooms are blue-green algae (cyanobacteria) that make toxins which can sicken or kill cattle, goats, dogs and birds that drink the water, and blooms can cause fish die-offs when oxygen drops at night. A satellite cannot tell whether this bloom is toxic.",
        "people": "Avoid drinking it untreated, swimming, or washing in it; skin rashes and stomach illness are possible.",
        "do": ["Keep livestock and pets from drinking or wading here until a sample is tested; give them another water source.",
               "Take a water sample for a cyanobacteria and toxin test.",
               "Warn people who fish, wash or bathe at the lake; watch for dead fish along the shore.",
               "Look for the source: sewage outfalls and drains entering the lake."],
        "contact": "Municipal lakes cell, Maharashtra Pollution Control Board (MPCB) regional office, and a veterinary doctor if animals fall ill.",
    },
    "algae_high": {
        "means": "Algae are higher than usual in the lake, but not at the bloom-risk level.",
        "causes": "Nutrients from sewage or run-off; it can grow into a bloom in warm, still weather.",
        "crops": "No direct effect.",
        "animals": "Low risk now; watch for a bloom forming (green scum, bad smell, dead fish).",
        "people": "Low risk now.",
        "do": ["Watch the next satellite passes: SPECTRA flags it if it reaches bloom risk.",
               "Check drains and sewage inflows."],
        "contact": "Municipal lakes cell.",
    },
    "weed": {
        "means": "Green floating plants (often water hyacinth) cover part of the lake's open water.",
        "causes": "Nutrient-rich water from sewage and run-off.",
        "crops": "Can block irrigation intakes and channels.",
        "animals": "Dense mats lower the oxygen and light in the water, which harms fish; they also shelter mosquito breeding.",
        "people": "More mosquitoes near the lake.",
        "do": ["Remove the mats mechanically before they spread; compost or use them for biogas, do not leave them on the bank.",
               "Cut the nutrient inflow, or the weed returns."],
        "contact": "Municipal lakes cell.",
    },
    "methane": {
        "means": "A methane plume was seen over this source on a NASA EMIT pass.",
        "causes": "Landfills and dumpsites, sewage plants, coal mines, gas leaks, and some industry.",
        "crops": "No direct effect on crops at these levels.",
        "animals": "At the levels a satellite sees, methane is not poisonous to breathe in the open air, so animals nearby are not poisoned by it. Close to the source, landfill gas can carry other harmful gases and smells, and fires on dumpsites release smoke.",
        "people": "The direct danger is fire or explosion in enclosed spaces close to the source, and smoke from dumpsite fires. Methane also warms the climate about 80 times more than CO2 over 20 years.",
        "do": ["Report the plume to the pollution board with the date and place.",
               "At a landfill: check gas collection and capping, and stop open burning.",
               "Do not take naked flames into pits, sewers or closed rooms near the source."],
        "contact": "Maharashtra Pollution Control Board (MPCB) or the Central Pollution Control Board (CPCB); the municipal solid-waste department for a landfill.",
    },
    "healthy": {
        "means": "Nothing stands out on this date: the fields or lakes read as normal for this time of year.",
        "causes": "",
        "crops": "No action needed from the satellite reading.",
        "animals": "No risk seen.",
        "people": "No risk seen.",
        "do": ["Keep watching: SPECTRA checks each new pass and raises an alert if this changes."],
        "contact": "",
    },
}

CANNOT = ("A satellite shows where and how much, not why: it cannot name a disease, a pest or an algae species, or say whether "
          "water is safe to drink. Someone has to look, and a sample has to be tested.")


def pick(sector: str | None, facts: dict) -> list[str]:
    """Which guidance entries apply to what the engine found."""
    keys: list[str] = []
    crops, water, ch4 = facts.get("crops"), facts.get("water"), facts.get("methane")
    if crops:
        f = crops.get("field") or {}
        cause = ((f.get("likely_cause") or {}).get("hint")) or ""
        if cause.startswith("water"):
            keys.append("crop_water")
        elif cause == "chlorophyll" or (cause != "normal" and crops.get("stressed_ha", 0) > 0):
            keys.append("crop_chlorophyll")
    if water:
        lakes = water.get("lakes", [])
        if any(L.get("algae") == "bloom-risk" for L in lakes):
            keys.append("algae_bloom")
        elif any(L.get("algae") == "high" for L in lakes):
            keys.append("algae_high")
        if any((L.get("weed_pct") or 0) >= 5 for L in lakes):
            keys.append("weed")
    if ch4:
        keys.append("methane")
    return keys or ["healthy"]


def card(sector: str | None, facts: dict) -> dict:
    keys = pick(sector, facts)
    g = [GUIDANCE[k] | {"key": k} for k in keys]
    return {"type": "advice", "sector": sector, "situation": facts.get("situation", []), "guidance": g, "cannot": CANNOT}
