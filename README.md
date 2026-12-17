# Paperpile → Notion sync

Every time your Paperpile library changes, Paperpile pushes `references.bib`
to this repository, and a GitHub Action copies the papers into a Notion database.

- **One-way:** Paperpile → Notion. Nothing is ever written back to Paperpile.
- **Safe for your notes:** only the synced columns below are updated. Columns you
  add yourself (Status, Priority, Summary…) and the text inside each page are never touched.
- **Synced columns** (created automatically on the first run): Reference ID, Authors,
  Year, Journal, DOI, Link, Keywords (the papers' own keywords), Abstract, Type.
  Paperpile labels are not included in its BibTeX export, so they can't be synced.
- **Deleting a paper in Paperpile does not delete it in Notion.**
- PDFs are not synced, only metadata.

## Setup (about 15 minutes)

### 1. Notion
1. Create an empty **database** (full page), e.g. "Literature". Leave its columns as they are.
2. Go to <https://www.notion.so/profile/integrations> → **New integration**, name it
   "Paperpile sync", type **Internal**, choose your workspace, save, and copy the
   **Internal Integration Secret**.
3. Open your database page → **•••** (top right) → **Connections** → add **Paperpile sync**.
4. Copy the database ID from its URL: in
   `https://www.notion.so/yourspace/1a2b3c4d5e6f...?v=...` it's the 32-character part
   before `?v=`.

### 2. GitHub (this repository)
**Settings → Secrets and variables → Actions → New repository secret**, twice:
- `NOTION_TOKEN`: the integration secret from step 1.2
- `DATABASE_IDENTIFIER`: the database ID from step 1.4

### 3. Paperpile
Settings (gear) → **Workflows and Integrations** → add a **BibTeX export** to **GitHub**:
- Repository: this repository
- File path: `references.bib`

The first sync starts as soon as Paperpile pushes the file. Watch it in the
**Actions** tab. Large libraries take a while on the first run (Notion allows about
3 writes per second: roughly 6 minutes per 1,000 papers).

## Checking and re-running
- **Actions** tab → "Sync Paperpile to Notion" → each run lists added / updated / failed papers.
- A failed paper is retried automatically on the next run. To retry now, click **Run workflow**.

## Reading suggestions (`suggestions.json`)
Claude's suggested **Theme, Priority, Key paper and Takeaway** for each paper, based on its
title and abstract. The "Fill in reading suggestions" workflow writes them into Notion,
**only into empty cells**, so your own edits are never overwritten. It runs when
`suggestions.json` changes, or on demand from the Actions tab.
