import time
import csv
import re
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# ── Setup ─────────────────────────────────────────────────────────────────────
options = Options()
options.add_argument("--start-maximized")
options.add_argument("--disable-blink-features=AutomationControlled")
options.add_experimental_option("excludeSwitches", ["enable-automation"])
options.add_experimental_option("useAutomationExtension", False)

driver = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()),
    options=options
)
driver.execute_cdp_cmd(
    "Page.addScriptToEvaluateOnNewDocument",
    {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"}
)

wait = WebDriverWait(driver, 20)

# ── Config ────────────────────────────────────────────────────────────────────
KEYWORD      = "bluetooth headphones"
MAX_PAGES    = 6          # scrape up to this many search pages
MAX_PRODUCTS = 120        # hard cap (6 pages × ~20 cards = ~120)
OUTPUT_FILE  = "amazon_output.csv"

HEADERS = ["name", "price", "rating",
           "weight", "frequency_range",
           "bluetooth_version", "bluetooth_range"]

with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerow(HEADERS)

count = 0
seen  = set()   # track visited ASINs to prevent duplicates

# ── Popup handler ─────────────────────────────────────────────────────────────
def handle_popup():
    for pid in ["sp-cc-accept", "a-autoid-0-announce"]:
        try:
            driver.find_element(By.ID, pid).click()
            time.sleep(1)
        except:
            pass

# ── Get clean product URL from ASIN ──────────────────────────────────────────
def get_clean_link(card):
    try:
        asin = card.get_attribute("data-asin")
        if asin and len(asin) == 10:
            return f"https://www.amazon.in/dp/{asin}"
    except:
        pass
    try:
        for a in card.find_elements(By.XPATH, './/a[@href]'):
            href = a.get_attribute("href") or ""
            if "amazon.in" in href and "/dp/" in href and "aax" not in href:
                m = re.search(r'(https://www\.amazon\.in(?:/[^/?#]*)*/dp/[A-Z0-9]{10})', href)
                if m:
                    return m.group(1)
    except:
        pass
    return None

# ── Extract all rows from Product Information via JavaScript ──────────────────
def extract_product_info():
    # Step 1: Scroll to Product Information
    try:
        el = driver.find_element(By.ID, "prodDetails")
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        time.sleep(1.5)
    except:
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.55)")
        time.sleep(1.5)

    # Step 2: JS-click every expander in prodDetails
    clicked = driver.execute_script("""
        var count = 0;
        var root = document.getElementById('prodDetails') ||
                   document.getElementById('productDetails_feature_div');
        if (!root) return 0;
        var selectors = [
            '.a-expander-header',
            '.a-expander-prompt',
            '[data-action="a-expander-toggle"]',
            '.a-expander-extend-button',
            'span.a-expander-prompt'
        ];
        selectors.forEach(function(sel) {
            root.querySelectorAll(sel).forEach(function(el) {
                try { el.click(); count++; } catch(e) {}
            });
        });
        return count;
    """)
    print(f"    JS clicked {clicked} expander(s)")
    time.sleep(3)

    # Step 3: JS-read every th->td pair in prodDetails
    pairs = driver.execute_script("""
        var results = [];
        var root = document.getElementById('prodDetails') ||
                   document.getElementById('productDetails_feature_div');
        if (!root) return results;
        root.querySelectorAll('tr').forEach(function(row) {
            var th = row.querySelector('th');
            var td = row.querySelector('td');
            if (!th || !td) return;
            var label = (th.innerText || '').replace(/[\\u200e\\u200f\\u00a0\\u202f]/g, '').trim();
            var value = (td.innerText || '').replace(/[\\u200e\\u200f\\u00a0\\u202f]/g, '').trim();
            if (!label || !value || label === value) return;
            results.push([label, value]);
        });
        return results;
    """)

    data = {}
    for pair in (pairs or []):
        if len(pair) == 2:
            label = pair[0].lower().strip().rstrip(':')
            value = pair[1].strip()
            if label and value:
                data[label] = value

    # Step 4: Also read productOverview table (compact top spec table)
    overview_pairs = driver.execute_script("""
        var results = [];
        var el = document.getElementById('productOverview_feature_div');
        if (!el) return results;
        el.querySelectorAll('tr').forEach(function(row) {
            var cells = row.querySelectorAll('td');
            if (cells.length >= 2) {
                var label = (cells[0].innerText||'').replace(/[\\u200e\\u200f\\u00a0]/g,'').trim().toLowerCase();
                var value = (cells[cells.length-1].innerText||'').replace(/[\\u200e\\u200f\\u00a0]/g,'').trim();
                if (label && value && label !== value) results.push([label, value]);
            }
        });
        return results;
    """)
    for pair in (overview_pairs or []):
        if len(pair) == 2:
            label = pair[0].lower().strip().rstrip(':')
            value = pair[1].strip()
            if label and value and label not in data:
                data[label] = value

    return data

# ── Map raw fields to CSV columns ─────────────────────────────────────────────
def map_columns(info: dict):
    print(f"    ALL fields ({len(info)}):")
    for k, v in info.items():
        print(f"      [{k}] = [{v}]")

    def find(*keywords):
        """Return value of first label containing any keyword."""
        for label, val in info.items():
            for kw in keywords:
                if kw in label:
                    return val
        return ""

    # Weight
    weight_raw = find("item weight", "net weight", "weight")

    # Frequency
    freq_raw = find("frequency range", "frequency response",
                    "audio frequency", "frequency")

    # Bluetooth version — also checks "product features" for "Wireless, Bluetooth 5.3, ..."
    bt_ver_raw = find("bluetooth version", "bluetooth v",
                      "product features", "connectivity technology",
                      "wireless technology", "wireless standard")

    # Bluetooth range — priority search, reject any label containing "age"
    range_raw = ""
    range_priority = [
        "wireless range", "bluetooth range",
        "operating range", "transmission distance",
        "effective range", "working range",
    ]
    for priority_kw in range_priority:
        for label, val in info.items():
            if priority_kw in label and "age" not in label:
                range_raw = val
                break
        if range_raw:
            break
    # Fallback: plain "range" but still guard against "age range"
    if not range_raw:
        for label, val in info.items():
            if "range" in label and "age" not in label:
                range_raw = val
                break

    # ── Clean weight ──────────────────────────────────────────────────────────
    weight = ""
    if weight_raw:
        m = re.search(r'(\d[\d.]*)\s*(g|kg|grams?)\b', weight_raw.lower())
        if m:
            unit = re.sub(r'rams?$', '', m.group(2))  # grams → g
            weight = m.group(1) + unit

    # ── Clean frequency ───────────────────────────────────────────────────────
    # Requires BOTH a low and high bound with a unit; skips partial/typo-only inputs
    freq = ""
    if freq_raw:
        raw = (freq_raw.lower()
               .replace("hertz",     "hz")
               .replace("kilohertz", "khz")
               .replace("hetrz",     "hz")   # Amazon typo
               .replace("kilo hz",   "khz"))

        m = re.search(
            r'(\d{1,5})\s*(?:hz)?\s*[-–~to]+\s*(\d{1,6})\s*(k?hz)',
            raw
        )
        if m:
            low  = m.group(1)
            high = m.group(2)
            unit = m.group(3).upper()   # HZ or KHZ
            freq = f"{low}Hz-{high}{unit}"
        # No match → leave freq empty rather than store garbage

    # ── Clean Bluetooth version ───────────────────────────────────────────────
    bt_ver = ""
    if bt_ver_raw:
        raw_bt = bt_ver_raw.lower()
        m = re.search(r'(?:bluetooth|bt)\s*v?(\d+\.?\d*)', raw_bt)
        if m:
            bt_ver = m.group(1)
        else:
            m = re.search(r'\b(\d+\.\d+)\b', bt_ver_raw)
            if m:
                bt_ver = m.group(1)

    # ── Clean Bluetooth range ─────────────────────────────────────────────────
    bt_range = ""
    if range_raw:
        m = re.search(
            r'(\d{1,3})\s*m(?:eters?)?\b(?!\s*(?:s\b|hz|ms|min|sec|illi))',
            range_raw.lower()
        )
        if m:
            val = int(m.group(1))
            if 5 <= val <= 200:
                bt_range = f"{val}m"
        if not bt_range:
            # Store raw only if it doesn't look like an age/demographic string
            if not re.search(r'\b(adult|teen|child|kid|year|age)\b', range_raw.lower()):
                bt_range = range_raw.strip()

    return weight, freq, bt_ver, bt_range

# ── Start ─────────────────────────────────────────────────────────────────────
driver.get(f"https://www.amazon.in/s?k={KEYWORD.replace(' ', '+')}")
time.sleep(5)
handle_popup()

wait.until(EC.presence_of_element_located(
    (By.XPATH, '//div[@data-component-type="s-search-result"]')
))

# ── Main loop — iterate pages ─────────────────────────────────────────────────
for page_num in range(1, MAX_PAGES + 1):

    if count >= MAX_PRODUCTS:
        print(f"\nReached MAX_PRODUCTS ({MAX_PRODUCTS}). Stopping.")
        break

    print(f"\n{'='*60}")
    print(f"  PAGE {page_num} of {MAX_PAGES}  |  Products scraped so far: {count}")
    print(f"{'='*60}")

    # Wait for cards to load
    try:
        wait.until(EC.presence_of_element_located(
            (By.XPATH, '//div[@data-component-type="s-search-result"]')
        ))
    except:
        print("  No results found on this page. Stopping.")
        break

    cards = driver.find_elements(
        By.XPATH, '//div[@data-component-type="s-search-result"]'
    )
    print(f"  Cards found on page {page_num}: {len(cards)}")

    for card in cards:
        if count >= MAX_PRODUCTS:
            break

        # Skip already-seen ASINs (prevents duplicates)
        asin = card.get_attribute("data-asin") or ""
        if asin in seen:
            print(f"  [skip] ASIN {asin} already scraped.")
            continue
        seen.add(asin)

        # Name
        try:
            name = card.find_element(By.XPATH, './/h2').text.strip()
            if not name:
                continue
        except:
            continue

        # Price
        try:
            price = card.find_element(
                By.XPATH, './/span[@class="a-price-whole"]'
            ).text.replace(",", "").strip()
        except:
            price = ""

        # Rating
        rating = ""
        for xp in ['.//span[@class="a-icon-alt"]',
                   './/span[contains(@aria-label,"out of 5 stars")]']:
            try:
                r   = card.find_element(By.XPATH, xp)
                raw = r.get_attribute("innerHTML") or r.get_attribute("aria-label") or ""
                rating = raw.split(" out of")[0].strip()
                if rating:
                    break
            except:
                pass

        link = get_clean_link(card)
        if not link:
            print(f"  [skip] Could not get link for: {name[:50]}")
            continue

        print(f"\n  [{count+1}] {name[:70]}")

        main_window = driver.current_window_handle
        driver.execute_script("window.open(arguments[0]);", link)
        driver.switch_to.window(driver.window_handles[-1])
        time.sleep(3)
        handle_popup()

        if "privacy" in driver.current_url.lower() or \
           "signin"  in driver.current_url.lower():
            print("  [skip] Redirected to login/privacy page.")
            driver.close()
            driver.switch_to.window(main_window)
            continue

        try:
            wait.until(EC.presence_of_element_located((By.ID, "dp")))
        except:
            pass

        # Scroll to load all lazy sections
        driver.execute_script("window.scrollTo(0,0)")
        for _ in range(20):
            driver.execute_script("window.scrollBy(0, 500)")
            time.sleep(0.2)
        time.sleep(1)

        raw_info = extract_product_info()
        weight, freq, bt_ver, bt_range = map_columns(raw_info)

        try:
            driver.close()
        except:
            pass
        try:
            driver.switch_to.window(main_window)
        except:
            driver.switch_to.window(driver.window_handles[0])

        with open(OUTPUT_FILE, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([
                name, price, rating,
                weight, freq, bt_ver, bt_range
            ])

        print(f"  → weight={weight or '–'} | freq={freq or '–'} | "
              f"bt={bt_ver or '–'} | range={bt_range or '–'}")

        count += 1
        time.sleep(2)

    # ── Go to next page (unless this was the last page) ───────────────────────
    if page_num < MAX_PAGES and count < MAX_PRODUCTS:
        try:
            next_btn = wait.until(EC.element_to_be_clickable(
                (By.XPATH, '//a[contains(@class,"s-pagination-next")]')
            ))
            driver.execute_script("arguments[0].click();", next_btn)
            print(f"\n  → Moving to page {page_num + 1}...")
            time.sleep(5)
            handle_popup()
        except:
            print("\n  No 'Next' button found. No more pages available.")
            break

print(f"\n{'='*60}")
print(f"Done! Scraped {count} products across up to {MAX_PAGES} pages.")
print(f"Output saved to: {OUTPUT_FILE}")
print(f"{'='*60}")
driver.quit()