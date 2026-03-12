# -*- coding: utf-8 -*-
"""
NBT / Times of India Article Scraper  –  Terminal version
Usage:
    python scraper.py                      -> scrapes the default URL
    python scraper.py <url>                -> pass any NBT/ToI article URL
    python scraper.py <url> --gdocs        -> scrape + push to Google Docs
    python scraper.py --gdocs              -> default URL + push to Google Docs
"""

import sys
import re
import textwrap
import requests
from bs4 import BeautifulSoup, NavigableString, Tag

# Force UTF-8 output on Windows (Hindi / Devanagari text)
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

DEFAULT_URL = (
    "https://navbharattimes.indiatimes.com/state/rajasthan/jaipur/"
    "pravasi-rajasthani-diwas-in-jaipur-know-the-big-decisions-of-cm-bhajanlal-sharma/"
    "articleshow/125886043.cms"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "hi-IN,hi;q=0.9,en-IN;q=0.8,en;q=0.7",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://www.google.com/",
}

SKIP_CLASSES = {
    "ad", "advertisement", "subscribe", "recommended", "also_read",
    "next_article", "share", "social", "comment", "newsletter",
    "widget", "promo", "story-ad", "advertorial",
}


def is_junk(el):
    cls = " ".join(el.get("class", [])).lower()
    return any(s in cls for s in SKIP_CLASSES)


def extract_blocks(container):
    """
    Walk every child of `container`, yield (tag_type, text) pairs.
    Handles bare text nodes AND proper HTML tags.
    """
    blocks = []

    def walk(node):
        for child in node.children:
            if isinstance(child, NavigableString):
                t = str(child).strip()
                if len(t) > 20:
                    blocks.append(("p", t))
            elif isinstance(child, Tag):
                if is_junk(child):
                    continue
                if child.name in ("script", "style", "noscript", "iframe",
                                  "nav", "aside", "footer"):
                    continue
                if child.name in ("h1", "h2", "h3", "h4"):
                    t = child.get_text(strip=True)
                    if t:
                        blocks.append((child.name, t))
                elif child.name == "p":
                    t = child.get_text(separator=" ", strip=True)
                    if len(t) > 20:
                        blocks.append(("p", t))
                elif child.name in ("ul", "ol"):
                    for li in child.find_all("li", recursive=False):
                        t = li.get_text(separator=" ", strip=True)
                        if t:
                            blocks.append(("li", t))
                elif child.name == "blockquote":
                    t = child.get_text(separator=" ", strip=True)
                    if t:
                        blocks.append(("blockquote", t))
                elif child.name == "br":
                    pass
                else:
                    walk(child)

    walk(container)

    # Deduplicate
    seen = set()
    result = []
    for tag, txt in blocks:
        if txt not in seen:
            seen.add(txt)
            result.append((tag, txt))
    return result


def scrape_article(url):
    print("\n[*] Fetching: " + url + "\n")
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except requests.exceptions.RequestException as e:
        print("[ERROR] " + str(e))
        sys.exit(1)

    soup = BeautifulSoup(resp.text, "html.parser")

    # Title
    title = ""
    for sel in ["h1.heading", "h1[class*='article']", "h1[class*='story']", "h1"]:
        el = soup.select_one(sel)
        if el:
            title = el.get_text(strip=True)
            break
    if not title:
        og = soup.find("meta", property="og:title")
        title = og.get("content", "N/A").strip() if og else "N/A"

    # Description
    description = ""
    for sel in ["div.synopsis", "h2._h", "div[class*='synopsis']"]:
        el = soup.select_one(sel)
        if el:
            description = el.get_text(separator=" ", strip=True)
            break
    if not description:
        og_desc = soup.find("meta", property="og:description")
        description = og_desc.get("content", "").strip() if og_desc else ""

    # Author & date from byline
    author, date = "", ""
    byline = soup.select_one("div.bl")
    if byline:
        raw = byline.get_text(" ", strip=True)
        m = re.search(r"Authored by[:\s]+(.+?)[\|·]", raw)
        if m:
            author = m.group(1).strip()
    if not author:
        for sel in ["a.author", "span[class*='author']"]:
            el = soup.select_one(sel)
            if el:
                author = el.get_text(strip=True)
                break
    d_meta = soup.find("meta", {"itemprop": "datePublished"})
    if d_meta:
        date = d_meta.get("content", "").strip()

    # Main content — try each container in order
    blocks = []
    for sel in [
        "div.story-card-container",
        "div[class*='story-card']",
        "div.col8.articleshow",
        "div[class*='articleshow']",
        "article",
        "div[itemprop='articleBody']",
    ]:
        el = soup.select_one(sel)
        if el:
            blocks = extract_blocks(el)
            blocks = [(t, txt) for t, txt in blocks if len(txt) > 15]
            if len(blocks) >= 2:
                break

    return {
        "url":         url,
        "title":       title,
        "description": description,
        "author":      author,
        "date":        date,
        "blocks":      blocks,
    }


def print_result(data):
    W   = 80
    SEP = "=" * W
    THN = "-" * W

    print("\n" + SEP)
    print("  SCRAPED ARTICLE")
    print(SEP)

    print("\n[TITLE]\n" + THN)
    print(textwrap.fill(data["title"], width=W))

    if data.get("author"):
        print("\n[AUTHOR]\n" + THN)
        print(data["author"])

    if data.get("date"):
        print("\n[DATE]\n" + THN)
        print(data["date"])

    if data.get("description"):
        print("\n[DESCRIPTION]\n" + THN)
        print(textwrap.fill(data["description"], width=W))

    print("\n[MAIN CONTENT]\n" + THN)

    if data["blocks"]:
        for tag, txt in data["blocks"]:
            if tag in ("h2", "h3", "h4"):
                print("\n>> " + txt)
                print()
            elif tag == "li":
                print("  - " + textwrap.fill(txt, width=W - 4,
                                              subsequent_indent="    "))
            elif tag == "blockquote":
                print("  | " + textwrap.fill(txt, width=W - 4,
                                              subsequent_indent="  | "))
            else:
                print(textwrap.fill(txt, width=W))
                print()
    else:
        print("[!] No article body found.")
        print("    The page may require JavaScript to render content.")

    print("[SOURCE]\n" + THN)
    print(data["url"])
    print(SEP + "\n")


if __name__ == "__main__":
    args = sys.argv[1:]
    use_gdocs = "--gdocs" in args
    url_args  = [a for a in args if not a.startswith("--")]
    url       = url_args[0] if url_args else DEFAULT_URL

    result = scrape_article(url)
    print_result(result)

    if use_gdocs:
        print("\n[Google Docs] Uploading article...")
        try:
            from gdocs_export import export_to_gdocs
            doc_url = export_to_gdocs(result)
            print("[Google Docs] Done! Your document is ready:")
            print("  " + doc_url)
        except FileNotFoundError as e:
            print(str(e))
        except Exception as e:
            print("[Google Docs] Error: " + str(e))
