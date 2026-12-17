"""Write Claude's reading suggestions (suggestions.json) into the Notion database.

Fills only EMPTY cells, so anything you have typed or changed in Notion is
never overwritten. When a suggestion is revised, "previous" in suggestions.json
records the old value: a cell still holding that old value is updated; a cell
you changed yourself is left alone. Safe to re-run.

  Status    -> "To read"   (only if empty)
  Priority  -> High / Medium / Low
  Theme     -> suggested themes
  Takeaway  -> one-line summary
  QE topic  -> which of the 7 QE study topics it serves
  Key paper -> ticked for suggested key papers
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
              "Takeaway": "rich_text", "Key paper": "checkbox", "QE topic": "multi_select"}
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
        prev = s.get("previous", {})
        current_priority = sync.plain(have["Priority"]) if have.get("Priority") else None
        if s.get("Priority") and current_priority != s["Priority"] and (
                current_priority is None or current_priority == prev.get("Priority")):
            props["Priority"] = {"select": {"name": s["Priority"]}}
        if is_empty(have.get("Theme")) and s.get("Theme"):
            props["Theme"] = {"multi_select": [{"name": t} for t in s["Theme"]]}
        if is_empty(have.get("Takeaway")) and s.get("Takeaway"):
            props["Takeaway"] = {"rich_text": sync.rich(s["Takeaway"])}
        current_key = bool(sync.plain(have["Key paper"])) if have.get("Key paper") else False
        want_key = bool(s.get("Key paper"))
        first_fill = is_empty(have.get("Takeaway"))
        if want_key != current_key and (
                (first_fill and want_key)
                or ("Key paper" in prev and current_key == prev["Key paper"])):
            props["Key paper"] = {"checkbox": want_key}
        if is_empty(have.get("QE topic")) and s.get("QE topic"):
            props["QE topic"] = {"multi_select": [{"name": t} for t in s["QE topic"]]}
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
