"""Write Claude's reading suggestions (suggestions.json) into the Notion database.

Fills only EMPTY cells, so anything you have typed or changed in Notion is
never overwritten. Safe to re-run: papers already filled in are skipped.

  Status    -> "To read"   (only if empty)
  Priority  -> High / Medium / Low
  Theme     -> suggested themes
  Takeaway  -> one-line summary
  Key paper -> ticked for suggested key papers (never unticked)
"""

import json
import sys
import time

import sync

SUGGESTIONS = "suggestions.json"


def is_empty(prop):
    if prop is None:
        return True
    value = sync.plain(prop)
    return value in (None, "", [], False)


def main():
    token, db_id = sync.os.environ.get("NOTION_TOKEN"), sync.os.environ.get("DATABASE_IDENTIFIER", "")
    db_id = db_id.replace("-", "").strip()
    if not token or not db_id:
        sys.exit("Set the NOTION_TOKEN and DATABASE_IDENTIFIER secrets first.")
    with open(SUGGESTIONS, encoding="utf-8") as f:
        suggestions = json.load(f)

    notion = sync.Notion(token)
    schema = notion.request("GET", f"/databases/{db_id}")["properties"]
    needed = {"Status": "select", "Priority": "select", "Theme": "multi_select",
              "Takeaway": "rich_text", "Key paper": "checkbox"}
    missing = [n for n, kind in needed.items() if schema.get(n, {}).get("type") != kind]
    if missing:
        sys.exit("These Notion columns are missing or have the wrong type: " + ", ".join(missing))

    pages = sync.existing_pages(notion, db_id)
    print(f"{len(suggestions)} suggestions, {len(pages)} papers in Notion")
    filled = skipped = 0
    failed, not_found = [], []
    for ref, s in suggestions.items():
        page = pages.get(ref)
        if page is None:
            not_found.append(ref)
            continue
        props, have = {}, page["properties"]
        if is_empty(have.get("Status")):
            props["Status"] = {"select": {"name": "To read"}}
        if is_empty(have.get("Priority")) and s.get("Priority"):
            props["Priority"] = {"select": {"name": s["Priority"]}}
        if is_empty(have.get("Theme")) and s.get("Theme"):
            props["Theme"] = {"multi_select": [{"name": t} for t in s["Theme"]]}
        if is_empty(have.get("Takeaway")) and s.get("Takeaway"):
            props["Takeaway"] = {"rich_text": sync.rich(s["Takeaway"])}
        if s.get("Key paper") and is_empty(have.get("Key paper")):
            props["Key paper"] = {"checkbox": True}
        if not props:
            skipped += 1
            continue
        try:
            notion.request("PATCH", f"/pages/{page['id']}", {"properties": props})
            filled += 1
            time.sleep(sync.WRITE_PAUSE)
        except Exception as err:
            failed.append(ref)
            print(f"  FAILED {ref}: {err}")

    print(f"Done: {filled} filled in, {skipped} already complete, "
          f"{len(not_found)} not in Notion, {len(failed)} failed")
    if not_found:
        print("Not in Notion (deleted from Paperpile?):", ", ".join(not_found))
    if failed:
        sys.exit("Failed (re-run to retry): " + ", ".join(failed))


if __name__ == "__main__":
    main()
