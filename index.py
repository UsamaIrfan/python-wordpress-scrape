#!/usr/bin/env python3
"""
wp_to_woo_csv.py

Usage:
    python wp_to_woo_csv.py --base https://nadperfumes.com --out products.csv
Or:
    python wp_to_woo_csv.py --urls urls.txt --out products.csv

Notes:
- The script will:
  1) Try to query /sitemap.xml to find product URLs (filters links with '/product' or '/products').
  2) If sitemap not available, it will try WP REST: /wp-json/wp/v2/product
  3) If you provide a file of product URLs with --urls, it will use those.
- It attempts to detect simple variable products if the product page contains JSON for variations (common in WooCommerce themes).
- Resulting CSV header matches the sample you provided.
- Limitations: scraping is heuristic — not all themes store data the same. Review/adjust selectors if needed.
"""
import argparse
import csv
import glob
import json
import re
import sys
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

CSV_HEADER = [
"ID","Type","SKU","Name","Published","Is featured?","Visibility in catalog","Short description","Description",
"Date sale price starts","Date sale price ends","Tax status","Tax class","In stock?","Stock","Backorders allowed?",
"Sold individually?","Weight (lbs)","Length (in)","Width (in)","Height (in)","Allow customer reviews?","Purchase note",
"Sale price","Regular price","Categories","Tags","Shipping class","Images","Download limit","Download expiry days",
"Parent","Grouped products","Upsells","Cross-sells","External URL","Button text","Position",
"Attribute 1 name","Attribute 1 value(s)","Attribute 1 visible","Attribute 1 global",
"Attribute 2 name","Attribute 2 value(s)","Attribute 2 visible","Attribute 2 global","Meta: _wpcom_is_markdown",
"Download 1 name","Download 1 URL","Download 2 name","Download 2 URL"
]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; wp-scraper/1.0; +https://example.com)"}

def fetch(url, retries=3, **kwargs):
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=20, **kwargs)
            r.raise_for_status()
            return r
        except requests.exceptions.Timeout:
            print(f"[WARN] Timeout on attempt {attempt + 1} for {url}", file=sys.stderr)
            if attempt == retries - 1:
                print(f"[ERROR] Max retries reached for {url}", file=sys.stderr)
                return None
        except Exception as e:
            print(f"[WARN] Failed to fetch {url} on attempt {attempt + 1}: {e}", file=sys.stderr)
            if attempt == retries - 1:
                return None
        
        # Wait a bit before retrying
        import time
        time.sleep(2)
    return None

def parse_sitemap(base_url):
    sitemap_url = urljoin(base_url, "/sitemap.xml")
    r = fetch(sitemap_url)
    if not r:
        return []
    try:
        soup = BeautifulSoup(r.text, "xml")
    except Exception as e:
        print(f"[WARN] XML parser not available, trying with lxml: {e}", file=sys.stderr)
        try:
            soup = BeautifulSoup(r.text, "lxml-xml")
        except Exception as e2:
            print(f"[WARN] lxml-xml parser failed, falling back to html parser: {e2}", file=sys.stderr)
            soup = BeautifulSoup(r.text, "html.parser")
    
    locs = [loc.text.strip() for loc in soup.find_all("loc")]
    print(f"[DEBUG] Found {len(locs)} total URLs in sitemap")
    
    # Filter likely product links - be more inclusive
    product_links = [u for u in locs if '/product' in u or '/products' in u or '/shop/' in u or '/parfum' in u or '/perfume' in u]
    print(f"[DEBUG] Filtered to {len(product_links)} potential product URLs")
    
    # If no specific product URLs found, let's see what we have
    if not product_links and locs:
        print("[DEBUG] Sample URLs found in sitemap:")
        for i, loc in enumerate(locs[:10]):  # show first 10 URLs
            print(f"  {loc}")
        if len(locs) > 10:
            print(f"  ... and {len(locs) - 10} more")
    
    return product_links

def try_wp_rest(base_url, max_products=None):
    # Try WP REST product endpoint (public) - get ALL products by pagination
    links = []
    
    # First, try to get total count
    candidates = [
        "/wp-json/wp/v2/product",
        "/?rest_route=/wp/v2/product",
    ]
    
    working_endpoint = None
    total_products = 0
    
    for endpoint in candidates:
        test_url = urljoin(base_url, f"{endpoint}?per_page=1")
        print(f"[DEBUG] Testing endpoint: {test_url}")
        r = fetch(test_url)
        
        if r and r.headers.get("content-type", "").startswith("application/json"):
            try:
                data = r.json()
                if isinstance(data, list) and len(data) > 0:
                    working_endpoint = endpoint
                    # Try to get total from headers
                    total_header = r.headers.get('X-WP-Total')
                    if total_header:
                        total_products = int(total_header)
                        print(f"[INFO] Found working endpoint: {endpoint}")
                        print(f"[INFO] Total products available: {total_products}")
                    break
            except Exception as e:
                print(f"[DEBUG] Failed endpoint {endpoint}: {e}")
                continue
    
    if not working_endpoint:
        print("[WARN] No working REST endpoints found")
        return []
    
    # If no total found, estimate by trying larger page sizes
    if not total_products:
        print("[INFO] Estimating total products...")
        test_url = urljoin(base_url, f"{working_endpoint}?per_page=100")
        r = fetch(test_url)
        if r:
            try:
                data = r.json()
                if len(data) == 100:
                    # Likely more than 100, let's estimate
                    total_products = 1000  # Set a reasonable limit for estimation
                    print(f"[INFO] Estimated products: {total_products} (will discover actual count)")
                else:
                    total_products = len(data)
                    print(f"[INFO] Found {total_products} total products")
            except Exception:
                total_products = 500  # fallback estimate
    
    # Apply max_products limit if specified
    if max_products and max_products < total_products:
        total_products = max_products
        print(f"[INFO] Limited to {max_products} products as requested")
    
    # Now fetch all products with pagination
    per_page = 100
    page = 1
    
    while len(links) < total_products:
        url = urljoin(base_url, f"{working_endpoint}?per_page={per_page}&page={page}")
        print(f"[DEBUG] Fetching page {page}: {url}")
        
        r = fetch(url)
        if not r or not r.headers.get("content-type", "").startswith("application/json"):
            break
            
        try:
            data = r.json()
            if not isinstance(data, list) or len(data) == 0:
                break
                
            page_links = []
            for item in data:
                if isinstance(item, dict):
                    if "link" in item:
                        page_links.append(item["link"])
                    elif "guid" in item and isinstance(item["guid"], dict) and "rendered" in item["guid"]:
                        page_links.append(item["guid"]["rendered"])
                    elif "permalink" in item:
                        page_links.append(item["permalink"])
            
            links.extend(page_links)
            print(f"[DEBUG] Page {page}: found {len(page_links)} products (total: {len(links)})")
            
            # If we got fewer than per_page items, we're done
            if len(data) < per_page:
                break
                
            page += 1
            
        except Exception as e:
            print(f"[DEBUG] Failed to parse page {page}: {e}")
            break
    
    print(f"[INFO] Total product URLs discovered: {len(links)}")
    return links

def try_shop_page_crawl(base_url):
    """Try to find product links by crawling shop/store pages"""
    shop_urls = [
        urljoin(base_url, "/shop/"),
        urljoin(base_url, "/store/"),
        urljoin(base_url, "/products/"),
        urljoin(base_url, "/parfums/"),
        urljoin(base_url, "/perfumes/"),
        base_url  # sometimes products are on homepage
    ]
    
    links = []
    for shop_url in shop_urls:
        print(f"[DEBUG] Checking shop page: {shop_url}")
        r = fetch(shop_url)
        if not r:
            continue
            
        soup = BeautifulSoup(r.text, "html.parser")
        
        # Look for product links in various common selectors
        product_selectors = [
            "a[href*='/product']",
            "a[href*='/products']", 
            ".product a",
            ".woocommerce-loop-product__link",
            ".product-item a",
            ".shop-item a",
            ".product-card a"
        ]
        
        for selector in product_selectors:
            for link in soup.select(selector):
                href = link.get('href')
                if href:
                    full_url = urljoin(base_url, href)
                    if '/product' in full_url or '/products' in full_url:
                        links.append(full_url)
    
    # Remove duplicates
    return list(set(links))

def extract_images(soup, base_url):
    imgs = []
    # typical WooCommerce gallery
    # look for <figure class="woocommerce-product-gallery__wrapper"> etc
    # fallback: all images within product content
    # try gallery first
    gallery = soup.select("figure.woocommerce-product-gallery__wrapper img, div.woocommerce-product-gallery img")
    if gallery:
        for img in gallery:
            src = img.get("data-src") or img.get("src") or img.get("data-large_image")
            if src:
                imgs.append(urljoin(base_url, src))
    else:
        # fallback: images in .product or article
        main = soup.select_one(".product, article, #main")
        if main:
            for img in main.find_all("img"):
                src = img.get("data-src") or img.get("src")
                if src:
                    imgs.append(urljoin(base_url, src))
    # dedupe preserving order
    seen = set()
    out = []
    for u in imgs:
        if u not in seen:
            out.append(u)
            seen.add(u)
    return out

def extract_text(element):
    if not element:
        return ""
    return element.get_text(" ", strip=True)

def parse_product_page(url, base_url):
    r = fetch(url)
    if not r:
        return None
    soup = BeautifulSoup(r.text, "html.parser")
    # Title
    title_el = soup.select_one("h1.product_title, h1.entry-title, h1")
    title = extract_text(title_el) if title_el else ""

    # SKU
    sku = ""
    sku_el = soup.select_one(".sku, span.sku, .product_meta .sku")
    if sku_el:
        sku = sku_el.get_text(strip=True)
    else:
        # sometimes SKU is in meta json-ld or in JS
        text = r.text
        m = re.search(r'"sku"\s*:\s*"([^"]+)"', text)
        if m:
            sku = m.group(1)

    # Short and long descriptions
    short_desc = ""
    sd = soup.select_one(".woocommerce-product-details__short-description, .short-description, .product .short-description")
    if sd:
        short_desc = sd.decode_contents().strip()
    # full description
    desc = ""
    ld = soup.select_one(".woocommerce-product-details__long-description, .woocommerce-Tabs-panel--description, .entry-content, .product .entry-content")
    if ld:
        desc = ld.decode_contents().strip()
    if not desc:
        # sometimes description is in meta description
        meta = soup.find("meta", {"name": "description"})
        if meta and meta.get("content"):
            desc = meta["content"]

    # prices
    sale_price = ""
    regular_price = ""
    price_el = soup.select_one(".price")
    if price_el:
        # remove tags like <del> for regular
        del_el = price_el.select_one("del")
        ins_el = price_el.select_one("ins")
        if del_el and ins_el:
            # typical structure: <del><span class="amount">reg</span></del> <ins><span class="amount">sale</span></ins>
            regular_price = re.sub(r"[^\d.,]", "", del_el.get_text())
            sale_price = re.sub(r"[^\d.,]", "", ins_el.get_text())
        else:
            # single price shown
            txt = price_el.get_text(" ", strip=True)
            # if there's '–' or '-' it might be a range
            # choose first numeric occurrence as regular
            m = re.search(r"[\d,.]+", txt.replace(",", ""))
            if m:
                regular_price = m.group(0)
    else:
        # try JSON LD
        m = re.search(r'\"offers\"\s*:\s*({.*?})\s*,', r.text, re.S)
        if m:
            try:
                offers = json.loads(m.group(1))
                if isinstance(offers, dict):
                    regular_price = offers.get("price", "") or regular_price
            except Exception:
                pass

    # categories & tags (from breadcrumbs or product_meta)
    categories = []
    tags = []
    # breadcrumbs
    bc = soup.select("nav.woocommerce-breadcrumb a, .breadcrumb a, .breadcrumbs a")
    if bc:
        # often first is home, last is product; categories in between
        for a in bc:
            href = a.get("href", "")
            txt = a.get_text(strip=True)
            if txt and txt.lower() not in ("home", "shop") :
                categories.append(txt)
    # product_meta
    for meta in soup.select(".product_meta a, .posted_in a"):
        txt = meta.get_text(strip=True)
        if txt and 'tag' not in meta.get('href', ''):
            if txt not in categories:
                categories.append(txt)
    for t in soup.select(".tagged_as a, .product_meta .tag a"):
        txt = t.get_text(strip=True)
        if txt:
            tags.append(txt)

    # images
    images = extract_images(soup, base_url)

    # attributes: parse selects with name like attribute_pa_color or attribute: parse tables
    attributes = {}
    # selects for variations/attributes
    for sel in soup.select("select[name^='attribute'], select[id^='pa_'], select[name*='attribute']"):
        name = sel.get("name") or sel.get("id") or "Attribute"
        name = re.sub(r'(^attribute_|^pa_|[_\[\]]+)', ' ', name).strip().title()
        vals = []
        for opt in sel.find_all("option"):
            v = opt.get_text(strip=True)
            if v and v.lower() not in ("choose an option", "select an option"):
                vals.append(v)
        if vals:
            attributes[name] = vals

    # also try to find attributes in a table
    for row in soup.select(".product_attributes tr"):
        tname = None
        tvals = []
        th = row.find("th")
        td = row.find("td")
        if th and td:
            tname = th.get_text(strip=True)
            tvals = [v.strip() for v in re.split(r',|\n|/', td.get_text()) if v.strip()]
            attributes[tname] = tvals

    # Try to extract variation JSON (common WooCommerce var stored in 'product_variations' or 'wc-product-data')
    variations = []
    text = r.text
    # search for "product_variations" or "product_variations = " patterns
    m = re.search(r'product_variations"\s*:\s*(\[[^\]]*\])', text)
    if not m:
        m = re.search(r'var\s+product_variations\s*=\s*(\[[^\]]*\])', text)
    if m:
        try:
            variations = json.loads(m.group(1))
        except Exception:
            # try to sanitize single quotes -> double
            try:
                txt = m.group(1).replace("'", '"')
                variations = json.loads(txt)
            except Exception:
                variations = []
    else:
        # try extracting wc variation data inside a script tag as JSON
        script_jsons = re.findall(r'var\s+product_data\s*=\s*({.*?});', text, re.S)
        if not script_jsons:
            script_jsons = re.findall(r'\"variations\"\s*:\s*(\[[^\]]*\])', text, re.S)
        # attempt to parse any JSON-like arrays
        if script_jsons:
            try:
                for s in script_jsons:
                    maybe = s
                    if maybe.strip().startswith('['):
                        variations = json.loads(maybe)
                        break
            except Exception:
                pass

    # If variations are present, build a structure
    parsed_variations = []
    if variations and isinstance(variations, list):
        for v in variations:
            # variation fields: sku, display_price, regular_price, attributes
            v_sku = v.get("sku") or v.get("variation_id") or ""
            v_price = v.get("display_price") or v.get("price") or v.get("regular_price") or ""
            v_reg = v.get("display_regular_price") or v.get("regular_price") or ""
            v_attrs = {}
            for k, val in v.get("attributes", {}).items():
                k_clean = k.replace("attribute_", "").replace("pa_", "").strip().title()
                v_attrs[k_clean] = val
            parsed_variations.append({
                "sku": v_sku,
                "sale_price": str(v_price) if v_price is not None else "",
                "regular_price": str(v_reg) if v_reg is not None else "",
                "attributes": v_attrs
            })

    product = {
        "url": url,
        "name": title,
        "sku": sku,
        "short_desc": short_desc,
        "description": desc,
        "sale_price": sale_price,
        "regular_price": regular_price,
        "categories": categories,
        "tags": tags,
        "images": images,
        "attributes": attributes,
        "variations": parsed_variations
    }
    return product

def write_csv(products, out_path):
    """
    products: list of dicts. If product has 'variations' (non-empty), we create:
      - one parent variable row (Type=variable)
      - then child rows Type=variation with Parent column = parent_id
    Otherwise a single simple product row Type=simple
    """
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_HEADER)
        next_id = 1
        for p in products:
            pid = next_id
            next_id += 1
            if p.get("variations"):
                # parent variable
                row = build_row(pid, "variable", p)
                writer.writerow(row)
                parent_id = pid
                # write variations as separate rows
                for v in p["variations"]:
                    vid = next_id
                    next_id += 1
                    row_v = build_variation_row(vid, v, parent_id, p)
                    writer.writerow(row_v)
            else:
                # simple product
                row = build_row(pid, "simple", p)
                writer.writerow(row)

def safe_join_list(items):
    if not items:
        return ""
    # join with comma and space like your sample
    return ", ".join(items)

def build_row(id_num, ptype, p):
    # fill default empty values across header order
    # we only populate the most important fields; the rest remain empty
    images = safe_join_list(p.get("images", []))
    categories = " > ".join(p.get("categories", [])) if p.get("categories") else ""
    tags = safe_join_list(p.get("tags", []))
    attrs = p.get("attributes", {})
    # pick up to 2 attributes to place at Attribute 1/2 in CSV
    attr_keys = list(attrs.keys())
    a1_name = attr_keys[0] if len(attr_keys) > 0 else ""
    a1_vals = safe_join_list(attrs.get(a1_name, [])) if a1_name else ""
    a2_name = attr_keys[1] if len(attr_keys) > 1 else ""
    a2_vals = safe_join_list(attrs.get(a2_name, [])) if a2_name else ""
    row = [
        id_num,  # ID
        ptype,   # Type
        p.get("sku",""),  # SKU
        p.get("name",""),  # Name
        1,  # Published
        "", # Is featured?
        "visible", # Visibility in catalog
        p.get("short_desc",""), # Short description
        p.get("description",""), # Description
        "", "", "taxable", "",  # Date sale price start, end, tax status, tax class
        "", "", "", "", "", "", "", "", # stock and dimensions fields left blank
        1, # Allow customer reviews?
        "", # Purchase note
        p.get("sale_price",""), # Sale price
        p.get("regular_price",""), # Regular price
        categories, tags, "", images, "", "", "", "", "", "", "", "", # many blanks
        "", # Position
        a1_name, a1_vals, 1 if a1_name else "", 1 if a1_name else "",
        a2_name, a2_vals, 1 if a2_name else "", 1 if a2_name else "",
        1, # Meta: _wpcom_is_markdown
        "", "", "", ""  # download fields
    ]
    # Ensure length matches CSV_HEADER
    if len(row) < len(CSV_HEADER):
        row += [""] * (len(CSV_HEADER) - len(row))
    return row

def build_variation_row(vid, variant, parent_id, parent_product):
    # variant: dict with sku, sale_price, regular_price, attributes
    attrs = variant.get("attributes", {})
    # attribute names and values mapping - put first two in Attribute 1/2 columns
    attr_items = list(attrs.items())
    a1_name, a1_val = (attr_items[0] if len(attr_items) > 0 else ("",""))
    a2_name, a2_val = (attr_items[1] if len(attr_items) > 1 else ("",""))
    images = ""  # variations may have their own image in 'image' key in some JSONs - left blank
    # regular/ sale
    sale = variant.get("sale_price","")
    reg = variant.get("regular_price","")
    row = [
        vid, "variation", variant.get("sku",""), parent_product.get("name",""), 1, "", "visible",
        "", "", "", "", "taxable", "", "", "", "", "", "", "", "", "", 1, "", # many blanks
        sale, reg, "", "", "", "", parent_id, "", "", "", "", "", "", # many blanks
        "", a1_name.title() if a1_name else "", a1_val, 1 if a1_name else "", 1 if a1_name else "",
        a2_name.title() if a2_name else "", a2_val, 1 if a2_name else "", 1 if a2_name else "",
        1, "", "", "", ""
    ]
    if len(row) < len(CSV_HEADER):
        row += [""] * (len(CSV_HEADER) - len(row))
    return row

def get_already_scraped_urls(csv_pattern="*.csv"):
    """Get URLs that have already been scraped from existing CSV files."""
    scraped_urls = set()
    
    # Find all CSV files in current directory
    csv_files = glob.glob(csv_pattern)
    if not csv_files:
        return scraped_urls
    
    print(f"[INFO] Checking {len(csv_files)} existing CSV files for already scraped products...")
    
    for csv_file in csv_files:
        try:
            with open(csv_file, 'r', encoding='utf-8-sig', newline='') as f:
                # Skip if it's our output file or temp files
                if csv_file.endswith('_temp_') or 'final' in csv_file.lower() or 'consolidated' in csv_file.lower():
                    continue
                    
                reader = csv.DictReader(f)
                for row in reader:
                    # Look for URL in common column names
                    url = None
                    for col_name in ['url', 'URL', 'Product URL', 'Link', 'permalink']:
                        if col_name in row and row[col_name]:
                            url = row[col_name].strip()
                            break
                    
                    # If no direct URL column, try to reconstruct from name/sku
                    if not url and 'Name' in row and row['Name']:
                        # This is a fallback - we'll match by product name later
                        continue
                        
                    if url:
                        scraped_urls.add(url)
        except Exception as e:
            print(f"[WARN] Could not read {csv_file}: {e}")
            continue
    
    print(f"[INFO] Found {len(scraped_urls)} already scraped product URLs")
    return scraped_urls

def main():
    parser = argparse.ArgumentParser(description="Scrape WordPress/WooCommerce and build CSV for WooCommerce import")
    parser.add_argument("--base", help="Base site URL, e.g. https://nadperfume.com", required=False)
    parser.add_argument("--urls", help="Text file with product URLs (one per line). If provided, uses those.", required=False)
    parser.add_argument("--out", help="Output CSV file path", required=True)
    parser.add_argument("--max-products", type=int, help="Maximum number of products to scrape (default: unlimited)")
    parser.add_argument("--skip-existing", action="store_true", help="Skip products that are already in existing CSV files")
    parser.add_argument("--resume", action="store_true", help="Resume from existing progress (implies --skip-existing)")
    args = parser.parse_args()

    product_urls = []
    base_url = args.base.rstrip("/") if args.base else None
    
    # Get already scraped URLs if resume or skip-existing is enabled
    already_scraped = set()
    if args.resume or args.skip_existing:
        already_scraped = get_already_scraped_urls()

    if args.urls:
        with open(args.urls, "r", encoding="utf-8") as f:
            product_urls = [l.strip() for l in f if l.strip()]
        if not base_url:
            parsed = urlparse(product_urls[0])
            base_url = f"{parsed.scheme}://{parsed.netloc}"

    if not product_urls:
        if not base_url:
            print("Error: provide --base or --urls", file=sys.stderr)
            sys.exit(1)
        print(f"[INFO] Trying sitemap at {base_url}/sitemap.xml ...")
        product_urls = parse_sitemap(base_url)
        if product_urls:
            print(f"[INFO] Found {len(product_urls)} links from sitemap (filtered).")
        else:
            print("[INFO] No sitemap links found; trying WP REST endpoints ...")
            product_urls = try_wp_rest(base_url, args.max_products)
            if product_urls:
                print(f"[INFO] Found {len(product_urls)} links from WP REST.")
            else:
                print("[INFO] No REST API links found; trying to crawl shop pages ...")
                product_urls = try_shop_page_crawl(base_url)
                if product_urls:
                    print(f"[INFO] Found {len(product_urls)} links from shop page crawling.")
                else:
                    print("[WARN] No product links discovered automatically.")
                    print("Please provide a file with product URLs using --urls, or add product page URLs to scrape.")
                    sys.exit(1)

    # de-duplicate and filter out already scraped URLs
    seen = set()
    filtered = []
    skipped_existing = 0
    
    for u in product_urls:
        if u not in seen:
            if u in already_scraped:
                skipped_existing += 1
                continue
            filtered.append(u)
            seen.add(u)
    
    product_urls = filtered
    
    if skipped_existing > 0:
        print(f"[INFO] Skipped {skipped_existing} already scraped products")
    
    if not product_urls:
        print("[INFO] No new products to scrape. All products have been scraped already.")
        return

    print(f"[INFO] Scraping {len(product_urls)} new product pages...")
    products = []
    failed_urls = []
    
    for i, url in enumerate(product_urls, 1):
        print(f"[{i}/{len(product_urls)}] {url}")
        p = parse_product_page(url, base_url)
        if p:
            products.append(p)
        else:
            failed_urls.append(url)
            print(f"[WARN] Failed to scrape: {url}")
        
        # Save progress every 10 products
        if len(products) % 10 == 0 and products:
            temp_file = args.out.replace('.csv', f'_temp_{len(products)}.csv')
            print(f"[INFO] Saving progress to {temp_file}")
            write_csv(products, temp_file)
    
    # Save final results
    if products:
        print(f"[INFO] Writing final CSV to {args.out} ...")
        write_csv(products, args.out)
        print(f"[SUCCESS] Scraped {len(products)} products successfully!")
        
        if failed_urls:
            failed_file = args.out.replace('.csv', '_failed_urls.txt')
            with open(failed_file, 'w') as f:
                for url in failed_urls:
                    f.write(url + '\n')
            print(f"[INFO] {len(failed_urls)} failed URLs saved to {failed_file}")
    else:
        print("[WARN] No products were successfully scraped.")

    print("[DONE] Scraping completed.")

if __name__ == "__main__":
    main()
