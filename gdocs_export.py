# -*- coding: utf-8 -*-
"""
gdocs_export.py  –  Publishes scraped article data to a new Google Doc.

Setup (one-time):
  1. Go to https://console.cloud.google.com/
  2. Create a project → Enable "Google Docs API" + "Google Drive API"
  3. Go to Credentials → Create OAuth 2.0 Client ID (Desktop app)
  4. Download the JSON file and save it as  credentials.json  in this folder
  5. Run the scraper with --gdocs once; a browser will open to authorise.
     After that, token.json is saved and you won't have to log in again.
"""

import os
import re
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

# Only request the scopes we actually need
SCOPES = [
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive.file",
]

CREDS_FILE = os.path.join(os.path.dirname(__file__), "credentials.json")
TOKEN_FILE  = os.path.join(os.path.dirname(__file__), "token.json")


def _get_creds():
    """Load or refresh OAuth credentials, launching browser on first run."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDS_FILE):
                raise FileNotFoundError(
                    "\n[!] credentials.json not found!\n"
                    "    Download it from Google Cloud Console:\n"
                    "    https://console.cloud.google.com/apis/credentials\n"
                    "    (OAuth 2.0 Client ID → Desktop app)\n"
                    "    Save it as  credentials.json  in the ScraperPro folder."
                )
            flow = InstalledAppFlow.from_client_secrets_file(CREDS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return creds


def _make_requests(data: dict) -> list:
    """
    Build a list of Google Docs API batchUpdate requests from article data.
    Structure:
        TITLE (Heading 1)
        Meta line  (Normal, italic)
        blank line
        DESCRIPTION (Normal, italic + bold)
        blank line
        --- content blocks ---
        Section headings → Heading 2
        Paragraphs       → Normal
        List items       → BULLET
        Source URL       → Normal, italic
    """
    requests = []
    # We'll build text + styles by accumulating insertions at index 1
    # (Google Docs API inserts at a cursor position; we insert at end each time)
    # Easier: collect (text, style_hint) pairs then build requests in one pass.

    lines = []   # list of (text, style)  style ∈ HEADING_1/2/3/NORMAL/BULLET/ITALIC/BOLD

    lines.append((data.get("title", "Untitled Article") + "\n", "HEADING_1"))

    meta_parts = []
    if data.get("author"):
        meta_parts.append("By " + data["author"])
    if data.get("date"):
        # Clean ISO date → readable
        d = data["date"]
        m = re.search(r"(\d{4}-\d{2}-\d{2})", d)
        if m:
            from datetime import datetime
            try:
                dt = datetime.strptime(m.group(1), "%Y-%m-%d")
                d = dt.strftime("%d %B %Y")
            except Exception:
                pass
        meta_parts.append(d)
    if meta_parts:
        lines.append(("  ".join(meta_parts) + "\n", "META"))

    lines.append(("\n", "NORMAL"))

    if data.get("description"):
        lines.append((data["description"] + "\n", "DESCRIPTION"))
        lines.append(("\n", "NORMAL"))

    lines.append(("Article Content\n", "HEADING_2"))

    for block in data.get("paragraphs", data.get("blocks", [])):
        if isinstance(block, dict):
            tag, txt = block.get("tag", "p"), block.get("text", "")
        else:
            tag, txt = block

        if tag in ("h2", "h3"):
            lines.append((txt + "\n", "HEADING_2"))
        elif tag == "h4":
            lines.append((txt + "\n", "HEADING_3"))
        elif tag == "li":
            lines.append((txt + "\n", "BULLET"))
        elif tag == "blockquote":
            lines.append(("" + txt + "\n", "QUOTE"))
        else:
            if txt.strip():
                lines.append((txt + "\n", "NORMAL"))

    lines.append(("\n", "NORMAL"))
    lines.append(("Source\n", "HEADING_2"))
    lines.append((data.get("url", "") + "\n", "SOURCE"))

    # ── Build API requests ────────────────────────────────────────────────────
    index = 1   # Google Docs body starts at index 1
    for text, style in lines:
        if not text:
            continue

        # 1. Insert the text
        requests.append({
            "insertText": {
                "location": {"index": index},
                "text": text
            }
        })

        end_index = index + len(text)

        # 2. Apply paragraph style
        named_style = None
        if style == "HEADING_1":
            named_style = "HEADING_1"
        elif style == "HEADING_2":
            named_style = "HEADING_2"
        elif style == "HEADING_3":
            named_style = "HEADING_3"
        else:
            named_style = "NORMAL_TEXT"

        requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": index, "endIndex": end_index},
                "paragraphStyle": {"namedStyleType": named_style},
                "fields": "namedStyleType"
            }
        })

        # 3. Extra text styling for special blocks
        if style in ("META", "SOURCE", "QUOTE"):
            requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": index, "endIndex": end_index - 1},
                    "textStyle": {"italic": True},
                    "fields": "italic"
                }
            })
        elif style == "DESCRIPTION":
            requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": index, "endIndex": end_index - 1},
                    "textStyle": {"italic": True, "bold": True},
                    "fields": "italic,bold"
                }
            })

        # 4. Bullet list
        if style == "BULLET":
            requests.append({
                "createParagraphBullets": {
                    "range": {"startIndex": index, "endIndex": end_index},
                    "bulletPreset": "BULLET_DISC_CIRCLE_SQUARE"
                }
            })

        index = end_index

    return requests


def export_to_gdocs(data: dict) -> str:
    """
    Create a new Google Doc, populate it with the scraped article, and
    return the URL of the newly created document.
    """
    creds   = _get_creds()
    docs_svc  = build("docs",  "v1",  credentials=creds, cache_discovery=False)
    drive_svc = build("drive", "v3",  credentials=creds, cache_discovery=False)

    title = data.get("title", "Scraped Article")[:100]  # Docs title limit

    # Create the document
    doc = docs_svc.documents().create(body={"title": title}).execute()
    doc_id = doc["documentId"]

    # Build and apply all content
    reqs = _make_requests(data)
    if reqs:
        docs_svc.documents().batchUpdate(
            documentId=doc_id,
            body={"requests": reqs}
        ).execute()

    doc_url = f"https://docs.google.com/document/d/{doc_id}/edit"
    return doc_url
