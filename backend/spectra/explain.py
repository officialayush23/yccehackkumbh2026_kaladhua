"""One source of truth for what every index, model and method means.

Used by the agent (explain), the Methodology page and the district brief, so the three never
disagree. Each entry: what it is, the formula with the bands we actually use, what it measures
physically, what a value means in the field, our thresholds, and where it fails.
"""
from __future__ import annotations

TERMS: dict[str, dict] = {
    "spectrum": {
        "name": "Reflectance spectrum", "group": "basics",
        "short": "How much sunlight a surface reflects at each wavelength, 380–2500 nm.",
        "formula": "reflectance(λ) = reflected light / incoming light, 0–1",
        "measures": "Every material absorbs at its own wavelengths: chlorophyll at ~680 nm, water at 1450 and 1940 nm, methane at ~2300 nm. The curve is a fingerprint.",
        "practical": "A camera records 3 numbers per pixel (red, green, blue). NASA EMIT records 285, Sentinel-2 records 12. The extra numbers show stress, water quality and gas that a photo cannot.",
        "pitfalls": "Thin cloud, haze and shadow change the whole curve; that is why every reading is checked against the quality mask first.",
    },
    "vis": {
        "name": "Visible (VIS), 400–700 nm", "group": "bands",
        "short": "Blue, green and red light: what eyes and cameras see.",
        "formula": "Sentinel-2 B02 (490 nm), B03 (560 nm), B04 (665 nm)",
        "measures": "Chlorophyll absorbs blue and red and reflects some green, so healthy leaves look green.",
        "practical": "By the time a field looks yellow in RGB, chlorophyll is already badly down. Visible light alone is late.",
        "pitfalls": "Sensitive to soil colour, shadow and haze.",
    },
    "red_edge": {
        "name": "Red edge, 700–750 nm", "group": "bands",
        "short": "The steep jump between red absorption and near-infrared reflection in green leaves.",
        "formula": "Sentinel-2 B05 (705 nm), B06 (740 nm), B07 (783 nm)",
        "measures": "Where the jump sits and how steep it is depends on chlorophyll content. Less chlorophyll moves it to shorter wavelengths (the 'blue shift').",
        "practical": "The red edge changes when chlorophyll starts falling, often before the leaf colour visibly changes. It is our main early-stress signal.",
        "pitfalls": "Needs canopy: over bare soil or roofs the red edge is meaningless, which is why bare and built-up pixels are rejected first.",
    },
    "nir": {
        "name": "Near-infrared (NIR), 750–1000 nm", "group": "bands",
        "short": "Light reflected strongly by the internal leaf structure.",
        "formula": "Sentinel-2 B08 (833 nm), B8A (865 nm)",
        "measures": "Healthy leaf cells scatter NIR. Damaged, wilting or sparse canopy reflects less.",
        "practical": "High NIR with low red = dense green canopy. A drop in NIR across dates = canopy loss (harvest, damage, lodging).",
        "pitfalls": "Water and wet soil absorb NIR, so floods and irrigation can look like canopy loss.",
    },
    "swir": {
        "name": "Shortwave infrared (SWIR), 1000–2500 nm", "group": "bands",
        "short": "Light absorbed by water in leaves and soil, and by gases such as methane.",
        "formula": "Sentinel-2 B11 (1610 nm), B12 (2190 nm); EMIT has ~150 SWIR bands",
        "measures": "Leaf and soil water absorb strongly at 1450 and 1940 nm and around them. Methane absorbs in narrow lines near 2300 nm.",
        "practical": "SWIR tells you whether a crop is drying out (water stress), separates water from land, and is the only place methane is visible from space.",
        "pitfalls": "Bands at 1340–1450, 1790–1960 and above 2450 nm are dominated by water vapour in the air; those EMIT bands are marked unusable and greyed out in every chart.",
    },
    "ndvi": {
        "name": "NDVI, Normalized Difference Vegetation Index", "group": "agriculture",
        "short": "How much green canopy is there.",
        "formula": "NDVI = (NIR − Red) / (NIR + Red) = (B8A − B04) / (B8A + B04)",
        "measures": "Contrast between NIR reflected by leaves and red absorbed by chlorophyll.",
        "practical": "Below 0.2: bare soil, roofs, water. 0.2–0.5: sparse or young crop. Above 0.6: dense healthy canopy. We only assess crop stress where NDVI > 0.3 (canopy present).",
        "pitfalls": "Saturates over dense canopy, so it shows stress late; that is why we use NDRE for stress and NDVI only for 'is there canopy'.",
    },
    "ndre": {
        "name": "NDRE, Normalized Difference Red-Edge index", "group": "agriculture",
        "short": "Chlorophyll in the canopy, read from the red edge.",
        "formula": "NDRE = (RE3 − RE1) / (RE3 + RE1) = (B07 783 nm − B05 705 nm) / (B07 + B05)",
        "measures": "How steep the red edge is, which tracks leaf chlorophyll and nitrogen.",
        "practical": "A field whose NDRE is far below other fields on the same day (robust z ≤ −1.5) is losing chlorophyll: nitrogen shortage, water stress, pests or disease. Visit it before it shows in RGB.",
        "pitfalls": "Also falls at normal harvest and senescence, so a drop is compared with other fields on the same date and with the field's own history.",
    },
    "ndmi": {
        "name": "NDMI, Normalized Difference Moisture Index", "group": "agriculture",
        "short": "Water content of the canopy.",
        "formula": "NDMI = (NIR − SWIR1) / (NIR + SWIR1) = (B8A − B11) / (B8A + B11)",
        "measures": "SWIR at 1610 nm is absorbed by leaf water; NIR is not.",
        "practical": "A falling NDMI while NDVI stays high means the crop is short of water before it wilts: check irrigation.",
        "pitfalls": "Soil moisture under sparse canopy also changes it.",
    },
    "vari": {
        "name": "VARI, Visible Atmospherically Resistant Index", "group": "agriculture",
        "short": "A greenness index from RGB only: what a camera or drone can compute.",
        "formula": "VARI = (Green − Red) / (Green + Red − Blue) = (B03 − B04) / (B03 + B04 − B02)",
        "measures": "Greenness from visible light only.",
        "practical": "Our baseline for 'detect before RGB': if NDRE flags a field on a date when VARI does not, the spectral sensor saw it first.",
        "pitfalls": "Unstable when the denominator is near zero (very dark or grey surfaces).",
    },
    "ndci": {
        "name": "NDCI, Normalized Difference Chlorophyll Index", "group": "water",
        "short": "Chlorophyll-a (algae) in water.",
        "formula": "NDCI = (RE1 − Red) / (RE1 + Red) = (B05 705 nm − B04 665 nm) / (B05 + B04)",
        "measures": "Algae absorb at 665 nm and their cells scatter at 705 nm, so the ratio rises with chlorophyll-a.",
        "practical": "Over water only: below 0 low; 0–0.1 moderate; 0.1–0.2 high; above 0.2 bloom risk. These are SPECTRA thresholds for a relative proxy, not mg/m³. A lake turning bloom-risk across dates means sampling and possibly a drinking-water alert.",
        "pitfalls": "Trees and fields also have a red edge, so raw NDCI 'finds algae' on land: 62,612 false pixels in our Nagpur test until the water mask is applied.",
    },
    "ndti": {
        "name": "NDTI, Normalized Difference Turbidity Index", "group": "water",
        "short": "Suspended sediment (muddiness).",
        "formula": "NDTI = (Red − Green) / (Red + Green) = (B04 − B03) / (B04 + B03)",
        "measures": "Sediment reflects red more than clear water does.",
        "practical": "Rising NDTI after rain or construction upstream means runoff or dredging reaching the water body.",
        "pitfalls": "Shallow water with a visible bottom looks turbid.",
    },
    "mndwi": {
        "name": "MNDWI, Modified Normalized Difference Water Index", "group": "water",
        "short": "Is this pixel open water.",
        "formula": "MNDWI = (Green − SWIR1) / (Green + SWIR1) = (B03 − B11) / (B03 + B11)",
        "measures": "Water reflects some green and absorbs almost all SWIR.",
        "practical": "MNDWI > 0 and Sentinel-2's own water class together define the water mask; the shoreline is eroded by one pixel so mixed land-water pixels are not scored.",
        "pitfalls": "Dark roofs and deep shadow can look watery, hence the second check with SCL.",
    },
    "rep": {
        "name": "Red-edge position (REP)", "group": "agriculture",
        "short": "The wavelength where the red edge is steepest.",
        "formula": "argmax of d(reflectance)/dλ between 680 and 750 nm (EMIT), linear interpolation for Sentinel-2",
        "measures": "Chlorophyll content: more chlorophyll pushes the edge to longer wavelengths.",
        "practical": "A REP shifting to shorter wavelengths over weeks is an early sign of nutrient stress.",
        "pitfalls": "Needs fine spectral sampling: much better on EMIT than on Sentinel-2.",
    },
    "continuum_removal": {
        "name": "Continuum removal", "group": "methods",
        "short": "Flattening a spectrum so absorption features can be measured on their own.",
        "formula": "CR(λ) = reflectance(λ) / hull(λ), hull = upper convex hull of the spectrum",
        "measures": "Depth and width of absorption features (chlorophyll at 680 nm, water at 970 nm, minerals in SWIR).",
        "practical": "Lets us compare absorption strength between pixels whose overall brightness differs (sunlit vs. shaded slopes).",
        "pitfalls": "Noisy bands make false dips; bad bands are removed first.",
    },
    "sam": {
        "name": "Spectral Angle Mapper (SAM)", "group": "methods",
        "short": "How similar two spectra are in shape, ignoring brightness.",
        "formula": "angle = arccos( (x · r) / (‖x‖ ‖r‖) ), small angle = similar material",
        "measures": "Compares the clicked pixel with reference spectra (crop, water, built-up, bare soil, tree) taken from the same scene.",
        "practical": "Answers 'what does this pixel most look like', which is how the microscope says 'this is a roof, not a stressed field'.",
        "pitfalls": "Mixed pixels (half roof, half tree) sit between references.",
    },
    "scl": {
        "name": "Sentinel-2 Scene Classification Layer (SCL)", "group": "confounders",
        "short": "ESA's per-pixel quality flag: cloud, cirrus, shadow, water, snow, vegetation, soil.",
        "formula": "SCL classes 3 shadow · 6 water · 8–9 cloud · 10 cirrus → SPECTRA quality bits",
        "measures": "Which pixels are unusable or a different surface type before any index is computed.",
        "practical": "Clouds are bright in every band and have huge NDCI/NDVI artefacts; shadows look like stressed or wet fields. Masking them removed all 20,810 cloud false alarms on our cloudy test date.",
        "pitfalls": "Misses some thin cirrus and cloud edges; multi-date differencing catches part of what is left.",
    },
    "multitemporal": {
        "name": "Multi-temporal differencing", "group": "confounders",
        "short": "Using every date we have to tell crops from things that never change.",
        "formula": "active = max(NDVI over dates) ≥ 0.5  AND  max − min ≥ 0.2",
        "measures": "Whether a pixel greens up and is harvested (crop) or stays the same (roof, road, quarry, bare soil, evergreen).",
        "practical": "A bright roof has low NDRE on every date, like a stressed crop on one date. Across dates it never changes, so it is dropped. This step removed about half of the false alarms left after masking in our ablation.",
        "pitfalls": "Needs at least 3 clear dates; grassland with seasonal change can still pass.",
    },
    "robust_z": {
        "name": "Robust z-score and severity", "group": "methods",
        "short": "How unusual a value is compared with its peers, resistant to outliers.",
        "formula": "z = (x − median) / (1.4826 × MAD). Severity: z ≤ −2.5 severe · ≤ −1.5 moderate · ≤ −1.0 watch",
        "measures": "For crops: a field's NDRE against all assessed fields on the same date.",
        "practical": "'Severe' means this field is far below what other fields look like today, so check it first. It is a ranking for field visits, not a yield-loss estimate.",
        "pitfalls": "Relative: if every field is stressed, few are flagged as unusual.",
    },
    "lead_time": {
        "name": "Lead time over RGB ('detect before RGB')", "group": "methods",
        "short": "How many days earlier the red edge flags stress than an RGB-only index.",
        "formula": "onset = first date with z ≤ −1.5 on two consecutive clear dates; lead = onset(VARI) − onset(NDRE)",
        "measures": "Whether spectral data warns earlier than a camera would.",
        "practical": "Positive lead = days of warning gained for a farmer or extension officer. Our Oct–Dec Nagpur result: red-edge catches more change (95.3% vs 92.1%) but is not consistently earlier (median 0 days), because this is harvest season and revisits are 5–10 days apart.",
        "pitfalls": "Limited by revisit time and clouds; needs a growing season to show its full value.",
    },
    "matched_filter": {
        "name": "Methane matched filter", "group": "methane",
        "short": "Finds the methane absorption fingerprint in each EMIT pixel's radiance.",
        "formula": "α = (x − μ)ᵀ Σ⁻¹ t / (tᵀ Σ⁻¹ t), per detector column, 2122–2488 nm; t = μ ⊙ unit CH4 absorption",
        "measures": "Methane enhancement in ppm·m: extra methane along the light path compared with the background.",
        "practical": "A connected patch of high enhancement, shaped like a plume and starting at a facility, is a candidate leak to send an inspection team to.",
        "pitfalls": "Dark or SWIR-absorbing surfaces (some roofs, solar panels, wet soil) mimic methane. Today our setting finds 0 of NASA's 2 reviewed plumes on the held-out granule.",
    },
    "mapl": {
        "name": "MAPL-EMIT (Google Research + NASA JPL)", "group": "methane",
        "short": "A pretrained vision transformer that maps methane plumes from EMIT radiance.",
        "formula": "Swin transformer on 256×256×285 radiance tiles + geometry → plume mask, concentration, source",
        "measures": "Plume probability and concentration using spatial shape as well as spectrum.",
        "practical": "Used as a second, independent detector. A plume both detectors find is more trustworthy. Run on a Modal T4 GPU, about 160 s per scene.",
        "pitfalls": "Its output scale on our granules (1–4 inside plumes) does not match NASA's ppm·m (350–500): unverified until resolved. Hit 2/2 plumes on the calibration scene, 0/2 on the held-out scene.",
    },
    "uncertainty": {
        "name": "Per-pixel uncertainty", "group": "methods",
        "short": "NASA's own error estimate for every reflectance and methane value.",
        "formula": "EMIT L2A RFLUNCERT (1σ per band), L2B CH4UNCERT and CH4SENS",
        "measures": "How far the true value could be from the reported one.",
        "practical": "Shown as the shaded band around the spectrum. If a 'stress' dip is smaller than the band, it is not evidence.",
        "pitfalls": "Sentinel-2 has no per-pixel uncertainty; its numbers are shown without a band.",
    },
    "worldcover": {
        "name": "ESA WorldCover 2021 (answer key)", "group": "confounders",
        "short": "Independent 10 m land-cover map used only to grade our results.",
        "formula": "classes: 10 tree · 20 shrub · 30 grass · 40 cropland · 50 built-up · 60 bare · 80 water",
        "measures": "Whether a flagged pixel is really cropland or water.",
        "practical": "Lets us count false alarms honestly. No SPECTRA decision reads it.",
        "pitfalls": "2021 map; some land changed since.",
    },
}

GROUPS = [
    ("basics", "Basics"), ("bands", "Where in the spectrum"), ("agriculture", "Crops (Mission A)"),
    ("water", "Water (Mission B)"), ("methane", "Methane (Mission C)"), ("confounders", "Rejecting look-alikes"),
    ("methods", "Methods"),
]


def find(text: str) -> str | None:
    t = text.lower()
    alias = {"ndri": "ndre", "red edge": "red_edge", "red-edge": "red_edge", "near infrared": "nir", "shortwave": "swir",
             "visible": "vis", "rgb": "vari", "chlorophyll": "ndci", "algae": "ndci", "bloom": "ndci", "turbid": "ndti",
             "moisture": "ndmi", "water index": "mndwi", "cloud": "scl", "shadow": "scl", "quality": "scl",
             "temporal": "multitemporal", "differencing": "multitemporal", "severity": "robust_z", "z-score": "robust_z",
             "lead": "lead_time", "before rgb": "lead_time", "matched filter": "matched_filter", "methane": "matched_filter",
             "mapl": "mapl", "uncertain": "uncertainty", "worldcover": "worldcover", "spectral angle": "sam", "continuum": "continuum_removal"}
    for k in sorted(TERMS, key=len, reverse=True):
        if k.replace("_", " ") in t or f" {k} " in f" {t} ":
            return k
    for a, k in alias.items():
        if a in t:
            return k
    return None
