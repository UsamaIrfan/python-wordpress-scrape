#!/usr/bin/env python3
import requests
from bs4 import BeautifulSoup

def check_site(url):
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        r = requests.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        
        soup = BeautifulSoup(r.text, "html.parser")
        
        print(f"Checking: {url}")
        print(f"Status: {r.status_code}")
        print(f"Title: {soup.title.string if soup.title else 'No title'}")
        
        # Look for links that might be products
        links = soup.find_all('a', href=True)
        product_links = []
        
        for link in links:
            href = link.get('href')
            text = link.get_text(strip=True)
            
            if any(word in href.lower() for word in ['product', 'parfum', 'perfume', 'fragrance']) or \
               any(word in text.lower() for word in ['perfume', 'parfum', 'fragrance', 'scent']):
                if href.startswith('http') or href.startswith('/'):
                    product_links.append((href, text))
        
        print(f"\nFound {len(product_links)} potential product links:")
        for href, text in product_links[:10]:  # Show first 10
            print(f"  {href} - '{text}'")
        
        # Also check for any navigation menus
        nav_links = soup.select('nav a, .menu a, .navigation a')
        print(f"\nNavigation links ({len(nav_links)} found):")
        for link in nav_links[:10]:
            href = link.get('href', '')
            text = link.get_text(strip=True)
            print(f"  {href} - '{text}'")
            
    except Exception as e:
        print(f"Error checking {url}: {e}")

if __name__ == "__main__":
    check_site("https://nadperfumes.com")
    print("\n" + "="*50 + "\n")
    check_site("https://nadperfumes.com/lander")