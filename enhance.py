import re
import csv
import sys
from pathlib import Path

INPUT_FILE  = "amazon_output_page7_12.csv"
OUTPUT_FILE = "amazon_enhanced1.csv"

# ── BRAND DB ───────────────────────────────────
BRAND_DB = [
    ("bose","Bose",4,10,"usa"),
    ("sony","Sony",4,10,"japan"),
    ("sennheiser","Sennheiser",4,10,"germany"),
    ("apple","Apple",4,10,"usa"),
    ("jbl","JBL",4,9,"usa"),
    ("noise","Noise",3,8,"india"),
    ("realme","Realme",3,8,"china"),
    ("oneplus","OnePlus",3,7,"china"),
    ("samsung","Samsung",3,9,"south korea"),
    ("boat","boAt",2,9,"india"),
    ("ptron","pTron",2,6,"india"),
]

COUNTRY_SCORE = {
    "germany":5,"japan":5,"usa":4,"south korea":4,
    "china":3,"india":2
}

BRAND_TIER_LABEL = {1:"budget",2:"mid",3:"premium",4:"luxury"}

# ── HELPERS ────────────────────────────────────
def clean(x): return (x or "").strip()
def name_lower(x): return x.lower()

def extract_brand(name):
    nl = name_lower(name)
    for kw, disp, tier, pop, country in BRAND_DB:
        if re.search(rf'\b{kw}\b', nl):
            return disp, tier, pop, country
    return name.split()[0],1,3,"unknown"

def extract_battery(name):
    m = re.search(r'(\d{2,3})\s*(h|hr|hrs|hours)', name, re.I)
    return m.group(1) if m else ""

def extract_driver(name):
    m = re.search(r'(\d+(?:\.\d+)?)\s*mm', name, re.I)
    return m.group(1) if m else ""

def extract_latency(name):
    m = re.search(r'(\d{2,3})\s*ms', name, re.I)
    return m.group(1) if m else ""

def has_anc(n): return int(bool(re.search(r'anc|noise\s*cancell', n, re.I)))
def has_fast(n): return int(bool(re.search(r'fast\s*charg', n, re.I)))

def extract_form_factor(n):
    nl = n.lower()
    if "tws" in nl or "earbuds" in nl: return "tws"
    if "neckband" in nl: return "neckband"
    if "over" in nl: return "over-ear"
    if "on-ear" in nl: return "on-ear"
    if "in-ear" in nl: return "in-ear"
    return "unknown"

def is_wireless(n): return int(bool(re.search(r'wireless|bluetooth|tws', n, re.I)))
def is_tws(n): return int(bool(re.search(r'tws|earbuds', n, re.I)))
def has_mic(n): return int(bool(re.search(r'mic', n, re.I)))
def has_ipx(n): return int(bool(re.search(r'ipx', n, re.I)))
def has_spatial(n): return int(bool(re.search(r'spatial|dolby|3d', n, re.I)))
def has_lhdc(n): return int(bool(re.search(r'lhdc', n, re.I)))
def has_aptx(n): return int(bool(re.search(r'aptx', n, re.I)))
def dual_pair(n): return int(bool(re.search(r'dual|multipoint', n, re.I)))

def clean_price(p):
    try: return int(re.sub(r'[^\d]', '', str(p)))
    except: return ""

def clean_rating(r):
    try: return float(str(r).split()[0])
    except: return ""

def extract_reviews(r):
    try: return int(re.sub(r'[^\d]', '', str(r)))
    except: return ""

def price_band(p):
    if not p: return ""
    if p<1000: return "budget"
    if p<3000: return "mid"
    if p<7000: return "upper-mid"
    return "premium"

def rating_band(r):
    if not r: return ""
    if r<3.5: return "low"
    if r<4.0: return "medium"
    if r<4.5: return "high"
    return "top"

def spec_score(row):
    fields = ["weight","frequency_range","bluetooth_version",
              "bluetooth_range","battery_life_hours",
              "driver_size_mm","audio_latency_ms"]
    return sum(1 for f in fields if row.get(f))

# ── MAIN ───────────────────────────────────────
def enhance(inp, outp):
    with open(inp, newline='', encoding='utf-8') as fin, \
         open(outp, 'w', newline='', encoding='utf-8') as fout:

        reader = csv.DictReader(fin)
        writer = csv.DictWriter(fout,
            fieldnames=reader.fieldnames + [
                "brand","brand_tier","brand_tier_label","brand_popularity",
                "country_of_origin","country_score",
                "battery_life_hours","driver_size_mm","audio_latency_ms",
                "anc","fast_charging",
                "form_factor","is_wireless","is_tws","has_mic",
                "has_ipx","has_spatial_audio","has_lhdc","has_aptx","dual_pairing",
                "price_numeric","price_band",
                "rating_numeric","rating_band",
                "reviews_count",
                "spec_completeness"
            ])
        writer.writeheader()

        for row in reader:
            name = clean(row.get("name",""))

            brand,tier,pop,country = extract_brand(name)

            out = dict(row)
            out.update({
                "brand":brand,
                "brand_tier":tier,
                "brand_tier_label":BRAND_TIER_LABEL.get(tier,""),
                "brand_popularity":pop,

                "country_of_origin":country,
                "country_score":COUNTRY_SCORE.get(country,1),

                "battery_life_hours":extract_battery(name),
                "driver_size_mm":extract_driver(name),
                "audio_latency_ms":extract_latency(name),

                "anc":has_anc(name),
                "fast_charging":has_fast(name),

                "form_factor":extract_form_factor(name),
                "is_wireless":is_wireless(name),
                "is_tws":is_tws(name),
                "has_mic":has_mic(name),
                "has_ipx":has_ipx(name),
                "has_spatial_audio":has_spatial(name),
                "has_lhdc":has_lhdc(name),
                "has_aptx":has_aptx(name),
                "dual_pairing":dual_pair(name),

                "price_numeric":clean_price(row.get("price")),
                "price_band":price_band(clean_price(row.get("price"))),

                "rating_numeric":clean_rating(row.get("rating")),
                "rating_band":rating_band(clean_rating(row.get("rating"))),

                "reviews_count":extract_reviews(row.get("reviews"))
            })

            out["spec_completeness"] = spec_score(out)

            writer.writerow(out)

    print("✅ DONE")

# ── RUN ────────────────────────────────────────
if __name__ == "__main__":
    enhance(INPUT_FILE, OUTPUT_FILE)