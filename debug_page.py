import sys, requests
from bs4 import BeautifulSoup, Tag, NavigableString

if sys.stdout.encoding != "utf-8":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

url = (
    "https://navbharattimes.indiatimes.com/state/rajasthan/jaipur/"
    "pravasi-rajasthani-diwas-in-jaipur-know-the-big-decisions-of-cm-bhajanlal-sharma/"
    "articleshow/125886043.cms"
)
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/123.0.0.0 Safari/537.36",
    "Accept-Language": "hi-IN,hi;q=0.9",
}
resp = requests.get(url, headers=headers, timeout=20)
soup = BeautifulSoup(resp.text, "html.parser")

# Find EVERY element that has meaningful text content
# Print a flat tree of ALL elements with their text
print("=== FULL CONTENT WALK ===")
found_sections = {}

for el in soup.find_all(True):
    cls = " ".join(el.get("class", []))
    t = el.get_text(strip=True)
    if el.name in ["p", "h1","h2","h3","h4","li","blockquote","span","div"] and len(t) > 50:
        parent_cls = " ".join(el.parent.get("class", [])) if el.parent else ""
        inner_check = any(c.name in ["p","h2","h3"] for c in el.children if isinstance(c, Tag))
        # Only show leaf-ish nodes (not big wrapper divs)
        if not inner_check or el.name in ["p","blockquote","span"]:
            key = (el.name, cls[:40])
            if key not in found_sections:
                found_sections[key] = 0
            found_sections[key] += 1
            if found_sections[key] <= 3:
                print(f"\n  {el.name} | class='{cls[:50]}' | parent='{parent_cls[:40]}'")
                print(f"  TEXT ({len(t)} chars): {t[:200]}")
