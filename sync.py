"""Sync a Paperpile BibTeX export (references.bib) into a Notion database.

One-way: Paperpile -> Notion. Only the synced properties below are written;
any other columns you add in Notion (Status, Summary, notes...) and the page
body are never touched, so your own reading notes are safe.

Stateless: the Notion database itself is the record of what has been synced,
matched by the BibTeX citation key ("Reference ID"). A paper that fails to
sync is simply retried on the next run.
"""

import os
import sys
import time
import unicodedata

import bibtexparser
import requests
from bibtexparser.bparser import BibTexParser
from bibtexparser.customization import convert_to_unicode

NOTION_API = os.environ.get("NOTION_API_BASE", "https://api.notion.com/v1")
NOTION_VERSION = "2022-06-28"
BIB_PATH = os.environ.get("BIB_PATH", "references.bib")
TEXT_LIMIT = 2000  # Notion's limit for one rich-text value
WRITE_PAUSE = 0.35  # stay under Notion's ~3 requests/second

# Synced columns: name -> Notion property type. The title column is whichever
# column of type "title" the database already has (usually "Name").
SYNCED = {
    "Reference ID": "rich_text",
    "Authors": "rich_text",
    "Year": "number",
    "Journal": "rich_text",
    "DOI": "rich_text",
    "Link": "url",
    "Keywords": "rich_text",
    "Abstract": "rich_text",
    "Type": "select",
}


class Notion:
    def __init__(self, token):
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        })

    def request(self, method, path, body=None):
        for attempt in range(6):
            resp = self.session.request(method, NOTION_API + path, json=body, timeout=60)
            if resp.status_code == 429 or resp.status_code >= 500:
                wait = float(resp.headers.get("Retry-After", 2 ** attempt))
                print(f"  Notion busy ({resp.status_code}), waiting {wait:.0f}s...")
                time.sleep(wait)
                continue
            if not resp.ok:
                raise RuntimeError(f"{method} {path} -> {resp.status_code}: {resp.text[:500]}")
            return resp.json()
        raise RuntimeError(f"{method} {path} kept failing after retries")


def clean(text):
    text = " ".join((text or "").split())
    text = text.replace("{", "").replace("}", "").replace("\u0131\u0301", "\u00ed")
    return unicodedata.normalize("NFC", text).strip()


def rich(text):
    text = clean(text)[:TEXT_LIMIT]
    return [{"type": "text", "text": {"content": text}}] if text else []


def entry_to_properties(entry, title_prop):
    authors = "; ".join(clean(a) for a in entry.get("author", "").split(" and ") if a.strip())
    year = clean(entry.get("year", ""))[:4]
    doi = clean(entry.get("doi", ""))
    link = clean(entry.get("url", "")) or (f"https://doi.org/{doi}" if doi else "")
    journal = entry.get("journal") or entry.get("booktitle") or entry.get("publisher") or ""
    keywords, seen = [], set()
    for raw in entry.get("keywords", "").replace(";", ",").split(","):
        word = clean(raw)
        if word and word.lower() not in seen:
            seen.add(word.lower())
            keywords.append(word)
    return {
        title_prop: {"title": rich(entry.get("title", "")) or rich("(untitled)")},
        "Reference ID": {"rich_text": rich(entry["ID"])},
        "Authors": {"rich_text": rich(authors)},
        "Year": {"number": int(year) if year.isdigit() else None},
        "Journal": {"rich_text": rich(journal)},
        "DOI": {"rich_text": rich(doi)},
        "Link": {"url": link[:2000] or None},
        "Keywords": {"rich_text": rich("; ".join(keywords))},
        "Abstract": {"rich_text": rich(entry.get("abstract", ""))},
        "Type": {"select": {"name": entry.get("ENTRYTYPE", "misc")}},
    }


def plain(prop):
    """Reduce a Notion property value to something comparable."""
    kind = prop["type"]
    value = prop.get(kind)
    if kind in ("title", "rich_text"):
        return "".join(part.get("plain_text") or part["text"]["content"] for part in value)
    if kind == "multi_select":
        return sorted(o["name"] for o in value)
    if kind == "select":
        return value["name"] if value else None
    return value


def desired_plain(props):
    out = {}
    for name, prop in props.items():
        kind = next(iter(prop))
        value = prop[kind]
        if kind in ("title", "rich_text"):
            out[name] = "".join(p["text"]["content"] for p in value)
        elif kind == "multi_select":
            out[name] = sorted(o["name"] for o in value)
        elif kind == "select":
            out[name] = value["name"] if value else None
        else:
            out[name] = value
    return out


def prepare_database(notion, db_id):
    db = notion.request("GET", f"/databases/{db_id}")
    props = db["properties"]
    title_prop = next(name for name, p in props.items() if p["type"] == "title")
    missing, wrong = {}, []
    for name, kind in SYNCED.items():
        if name not in props:
            missing[name] = {kind: {}}
        elif props[name]["type"] != kind:
            wrong.append(f'"{name}" is {props[name]["type"]}, needs {kind}')
    if wrong:
        sys.exit("Fix these Notion columns (rename or delete them): " + "; ".join(wrong))
    if missing:
        print("Adding columns to Notion database:", ", ".join(missing))
        notion.request("PATCH", f"/databases/{db_id}", {"properties": missing})
    return title_prop


def existing_pages(notion, db_id):
    pages, cursor = {}, None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        data = notion.request("POST", f"/databases/{db_id}/query", body)
        for page in data["results"]:
            ref = plain(page["properties"]["Reference ID"])
            if ref:
                pages[ref] = page
        if not data.get("has_more"):
            return pages
        cursor = data["next_cursor"]


def load_bib(path):
    parser = BibTexParser(common_strings=True)
    parser.ignore_nonstandard_types = False
    parser.customization = convert_to_unicode
    with open(path, encoding="utf-8") as f:
        return bibtexparser.load(f, parser=parser).entries


def main():
    token = os.environ.get("NOTION_TOKEN")
    db_id = os.environ.get("DATABASE_IDENTIFIER", "").replace("-", "").strip()
    if not token or not db_id:
        sys.exit("Set the NOTION_TOKEN and DATABASE_IDENTIFIER secrets first.")
    if not os.path.exists(BIB_PATH):
        sys.exit(f"{BIB_PATH} not found yet: set up Paperpile's BibTeX export to this repository.")

    entries = load_bib(BIB_PATH)
    print(f"{len(entries)} papers in {BIB_PATH}")
    notion = Notion(token)
    title_prop = prepare_database(notion, db_id)
    pages = existing_pages(notion, db_id)
    print(f"{len(pages)} papers already in Notion")

    added = updated = unchanged = 0
    failed = []
    for entry in entries:
        ref = entry["ID"]
        try:
            props = entry_to_properties(entry, title_prop)
            page = pages.get(ref)
            if page is None:
                notion.request("POST", "/pages", {"parent": {"database_id": db_id}, "properties": props})
                added += 1
            else:
                want = desired_plain(props)
                have = {name: plain(page["properties"][name]) if name in page["properties"] else None
                        for name in want}
                if want == have:
                    unchanged += 1
                    continue
                notion.request("PATCH", f"/pages/{page['id']}", {"properties": props})
                updated += 1
            time.sleep(WRITE_PAUSE)
        except Exception as err:  # keep going; report at the end
            failed.append(ref)
            print(f"  FAILED {ref}: {err}")

    print(f"Done: {added} added, {updated} updated, {unchanged} unchanged, {len(failed)} failed")
    if failed:
        sys.exit("Failed (will retry next run): " + ", ".join(failed))


if __name__ == "__main__":
    main()
