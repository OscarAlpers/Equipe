import re, time, requests, pandas as pd
from bs4 import BeautifulSoup

BASE = "https://swd.com.au"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SWDTool/1.0; +you@example.com)"}
TIMEOUT = 20
SLEEP = 0.8          # be polite
MAX_SEARCH_PAGES = 8 # depth per search

SKUS = [
    "C0176","C0199","C0707","C0708","C0813","C0842F","C0843F","C0856F","C0928","C1035","C1195","C1234","C1237",
    "C1254","C1281","C1282","C1333","C1344","C1519","C1542","C1648","C1655","C1659","C1671","C1672","C1689",
    "C1705","C1820","C1827","C1830","C1849","C1850","C1870","C1880","C1895","C1896","C1930","C1970","C2050",
    "C2053","C2057","C2069","C2071C","C2086","C2087","C2146","C2152","C2221","C2235","C2268","C2269","C2280",
    "C2282","C2290","C2314","C2342","C2362","C2363","C2410","C2456","C2456FK","C2457","C2519","C2522","C2525",
    "C2582","C2646","C2646K","C2671","C2672","C2674","C2677","C2678","C2689","C2734","C2736","C2782","C2817",
    "C2829","C2843","C2848","C2892","C2953","C2T156MDA","C3018","C3127","C3194","C3448","C3450","C3477","C3876",
    "C3885","C3889","C3898","C3911","C3918K","C3963","C3980","C3993","C4051","C4056","C4100","C4100-NR","C4113",
    "C4186","C4242","C4387","C4473","C4523","C4533","C4537","C4537P","C4603","C4757","C4843","C5033","C5090",
    "C5095","C5165","C5184","C5290","C5481","C5484","C5485","C5504","C5530","C5546","C5547","C5628","C5740",
    "C5851","C5866","C5877","C5892","C5971","C6003","C6543","C6564","C6912","C7038","C7125","C7176","C7302",
    "C7420","C7469","C7486","C7489","C7490","C7515","C7566","C7588","C7589","C7593","C7641","C7777","C7778",
    "C7869","C7928","C7930","C7969","C8216","C9011","C9054","C9094","C9095","C9098","C9118","C9121","C9191",
    "C9204","C9215","C9400","C9412","C9481","C9684","C9754","C9770","C9784"
]

def get(session, url, params=None):
    for attempt in range(1, 4):
        r = session.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(SLEEP * attempt); continue
        r.raise_for_status()
        return r
    r.raise_for_status()

def search_handles(session, query):
    """Collect product handles from HTML search results for a query across pages."""
    handles = set()
    for page in range(1, MAX_SEARCH_PAGES + 1):
        r = get(session, f"{BASE}/search", params={"q": query, "page": page})
        soup = BeautifulSoup(r.text, "html.parser")
        found = 0
        for a in soup.select("a[href^='/products/']"):
            href = a.get("href", "")
            if "/products/" not in href: continue
            handle = href.split("/products/")[-1].split("?")[0].strip("/")
            if handle and handle not in handles:
                handles.add(handle); found += 1
        if found == 0:
            break
        time.sleep(SLEEP)
    return handles

def extract_title(soup):
    h1 = soup.find("h1")
    if h1: return h1.get_text(strip=True)
    og = soup.find("meta", property="og:title")
    if og and og.get("content"): return og["content"].strip()
    t = soup.find("title")
    return t.get_text(strip=True) if t else ""

def clean_text(html_fragment):
    soup = BeautifulSoup(html_fragment, "html.parser")
    for tag in soup(["script","style","noscript"]): tag.decompose()
    for el in soup.find_all(["p","div","li","br","h1","h2","h3","h4","h5","h6"]):
        if el.name == "li": el.insert_before("\n- ")
        elif el.name == "br": el.insert_before("\n")
        else:
            el.insert_before("\n"); el.insert_after("\n")
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()

def extract_description(html):
    soup = BeautifulSoup(html, "html.parser")
    selectors = [
        '[itemprop="description"]', ".product__description", ".product-description",
        ".rte", "#tab-description", ".product__tabs .tab-content",
    ]
    for sel in selectors:
        for el in soup.select(sel):
            frag = el.decode()
            if len(frag) > 40:
                return clean_text(frag)
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            import json
            data = json.loads(script.text.strip())
            blocks = data if isinstance(data, list) else [data]
            for item in blocks:
                if isinstance(item, dict) and item.get("@type") == "Product":
                    desc = item.get("description")
                    if desc and desc.strip():
                        return clean_text(desc)
        except Exception:
            pass
    og = soup.find("meta", property="og:description")
    return og["content"].strip() if og and og.get("content") else ""

def page_contains_sku(html, sku):
    return sku.lower() in html.lower()

def main():
    session = requests.Session()

    # 1) Discover candidate product handles for each SKU via site search
    sku_to_handles = {sku: search_handles(session, sku) for sku in SKUS}

    # 2) Visit each unique handle once; write a row for each SKU that actually appears on the page
    all_handles = sorted({h for hs in sku_to_handles.values() for h in hs})
    rows, seen = [], set()
    for i, handle in enumerate(all_handles, start=1):
        url = f"{BASE}/products/{handle}"
        r = get(session, url); html = r.text
        soup = BeautifulSoup(html, "html.parser")
        title = extract_title(soup)
        description = extract_description(html)

        for sku, handles in sku_to_handles.items():
            if handle in handles and page_contains_sku(html, sku):
                key = (sku, handle)
                if key in seen: continue
                seen.add(key)
                rows.append({"SKU": sku, "Title": title, "Description": description, "Product URL": url})
        time.sleep(SLEEP)

    df = pd.DataFrame(rows, columns=["SKU","Title","Description","Product URL"]).drop_duplicates()
    df.sort_values(["SKU","Title"], inplace=True, ignore_index=True)

    # Save
    out_xlsx, out_csv = "swd_skus.xlsx", "swd_skus.csv"
    if df.empty:
        print("No rows found. (Try rerunning, or adjust MAX_SEARCH_PAGES/SLEEP.)")
    else:
        print(f"Found {len(df)} rows.")
    try:
        df.to_excel(out_xlsx, index=False); print(f"Saved {out_xlsx}")
    except Exception as e:
        print(f"Excel write failed ({e})")
    df.to_csv(out_csv, index=False); print(f"Saved {out_csv}")

if __name__ == "__main__":
    print(f"Starting scrape for {len(SKUS)} SKUs…")
    main()
