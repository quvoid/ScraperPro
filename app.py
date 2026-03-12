# -*- coding: utf-8 -*-
"""
NBT / Times of India Article Scraper  –  Web UI backend
Run:  python app.py
Open: http://localhost:5000
"""

from flask import Flask, render_template, request, jsonify
import requests as req
import re
from bs4 import BeautifulSoup, NavigableString, Tag

app = Flask(__name__)

# ── HTTP headers ───────────────────────────────────────────────────────────────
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


def extract_content_blocks(container):
    """
    Walk every node inside `container` and yield (tag_type, text) tuples.
    Handles both proper <p> tags AND bare text nodes (NBT inlines text directly).
    """
    blocks = []
    SKIP_CLASSES = {
        "ad", "advertisement", "subscribe", "recommended", "also_read",
        "next_article", "share", "social", "comment", "newsletter",
        "widget", "promo", "story-ad", "advertorial",
    }

    def is_junk(el):
        cls = " ".join(el.get("class", [])).lower()
        return any(s in cls for s in SKIP_CLASSES)

    def walk(node):
        for child in node.children:
            if isinstance(child, NavigableString):
                t = str(child).strip()
                if len(t) > 20:
                    blocks.append(("p", t))
            elif isinstance(child, Tag):
                if is_junk(child):
                    continue
                tag = child.name
                if tag in ("script", "style", "noscript", "iframe", "nav",
                           "aside", "footer"):
                    continue
                if tag == "h1":
                    t = child.get_text(strip=True)
                    if t:
                        blocks.append(("h1", t))
                elif tag == "h2":
                    t = child.get_text(strip=True)
                    if t:
                        blocks.append(("h2", t))
                elif tag == "h3":
                    t = child.get_text(strip=True)
                    if t:
                        blocks.append(("h3", t))
                elif tag == "h4":
                    t = child.get_text(strip=True)
                    if t:
                        blocks.append(("h4", t))
                elif tag == "p":
                    t = child.get_text(separator=" ", strip=True)
                    if len(t) > 20:
                        blocks.append(("p", t))
                elif tag in ("ul", "ol"):
                    for li in child.find_all("li", recursive=False):
                        t = li.get_text(separator=" ", strip=True)
                        if t:
                            blocks.append(("li", t))
                elif tag == "blockquote":
                    t = child.get_text(separator=" ", strip=True)
                    if t:
                        blocks.append(("blockquote", t))
                elif tag == "br":
                    pass  # ignore br
                else:
                    # Recurse into generic divs / spans
                    walk(child)

    walk(container)
    return blocks


def scrape(url: str) -> dict:
    try:
        resp = req.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except req.exceptions.RequestException as e:
        return {"error": str(e)}

    soup = BeautifulSoup(resp.text, "html.parser")

    # ── Title ──────────────────────────────────────────────────────────────────
    title = ""
    for sel in ["h1.heading", "h1[class*='article']", "h1[class*='story']", "h1"]:
        el = soup.select_one(sel)
        if el:
            title = el.get_text(strip=True)
            break
    if not title:
        og = soup.find("meta", property="og:title")
        title = og.get("content", "N/A").strip() if og else "N/A"

    # ── Description / Synopsis ─────────────────────────────────────────────────
    description = ""
    # NBT uses a div.synopsis > h2._h block
    for sel in ["div.synopsis", "h2._h", "div[class*='synopsis']"]:
        el = soup.select_one(sel)
        if el:
            description = el.get_text(separator=" ", strip=True)
            break
    if not description:
        og_desc = soup.find("meta", property="og:description")
        description = og_desc.get("content", "").strip() if og_desc else ""

    # ── Author ─────────────────────────────────────────────────────────────────
    author = ""
    byline = soup.select_one("div.bl")  # NBT byline block
    if byline:
        # Format: "Authored by: NAME | source · date IST"
        raw = byline.get_text(" ", strip=True)
        m = re.search(r"Authored by[:\s]+(.+?)[\|·]", raw)
        if m:
            author = m.group(1).strip()
    if not author:
        for sel in ["a.author", "span[class*='author']", "a[class*='author']"]:
            el = soup.select_one(sel)
            if el:
                author = el.get_text(strip=True)
                break

    # ── Date ───────────────────────────────────────────────────────────────────
    date = ""
    d_meta = soup.find("meta", {"itemprop": "datePublished"})
    if d_meta:
        date = d_meta.get("content", "").strip()
    if not date and byline:
        raw = byline.get_text(" ", strip=True)
        m = re.search(r"(\d+\s+\w+\s+\d{4})", raw)
        if m:
            date = m.group(1)

    # ── OG Image ───────────────────────────────────────────────────────────────
    image = ""
    og_img = soup.find("meta", property="og:image")
    if og_img:
        image = og_img.get("content", "").strip()

    # ── Main Content ───────────────────────────────────────────────────────────
    # Priority order: NBT's story-card-container → col8 articleshow → article → body
    content_candidates = [
        soup.select_one("div.story-card-container"),
        soup.select_one("div[class*='story-card']"),
        soup.select_one("div.col8.articleshow"),
        soup.select_one("div[class*='articleshow']"),
        soup.select_one("article"),
        soup.select_one("div[itemprop='articleBody']"),
    ]

    paragraphs = []
    for container in content_candidates:
        if container:
            paragraphs = extract_content_blocks(container)
            # Filter real content paragraphs (drop very short ones)
            paragraphs = [(t, txt) for t, txt in paragraphs if len(txt) > 15]
            if len(paragraphs) >= 2:
                break

    # Deduplicate consecutive identical blocks
    seen = set()
    unique_paragraphs = []
    for t, txt in paragraphs:
        if txt not in seen:
            seen.add(txt)
            unique_paragraphs.append({"tag": t, "text": txt})

    return {
        "url":         url,
        "title":       title,
        "description": description,
        "author":      author,
        "date":        date,
        "image":       image,
        "paragraphs":  unique_paragraphs,
    }


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/scrape", methods=["POST"])
def scrape_route():
    data = request.get_json()
    url = (data or {}).get("url", "").strip()
    if not url:
        return jsonify({"error": "No URL provided"}), 400
    if not url.startswith("http"):
        url = "https://" + url
    return jsonify(scrape(url))


@app.route("/export-gdocs", methods=["POST"])
def export_gdocs_route():
    article_data = request.get_json()
    if not article_data:
        return jsonify({"error": "No article data provided"}), 400
    try:
        from gdocs_export import export_to_gdocs
        doc_url = export_to_gdocs(article_data)
        return jsonify({"doc_url": doc_url})
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    print("\n  ScraperPro is running!")
    print("  Open your browser at:  http://localhost:5000\n")
    app.run(debug=False, port=5000)
