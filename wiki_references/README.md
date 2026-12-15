# Wiki references

Local copies of wikis used as reference. Not shipped, not map sources.

- `whfb_fandom/` — Warhammer Fantasy Battle fandom wiki: XML dump, split into `pages/*.wiki`, with `index.tsv` and `redirects.tsv`.
- `vic3_modding/` — Victoria 3 wiki (vic3.paradoxwikis.com) modding pages: `Modding` page, its linked pages and Category:Modding, as wikitext in `pages/`; `index.tsv` lists title, revision id, timestamp, length. Exported 2026-12-15 through the built-in browser (MediaWiki API). Excludes country/flavor content pages, patch notes and data lists.
  - 69 pages (one `pages/<title>.wiki` per `index.tsv` row); page revisions run 2025-03-11 to 2026-12-04. Pages are kept as exported, with no header line.
  - A page's URL is `https://vic3.paradoxwikis.com/<title with spaces as _>`, e.g. `On action` → `https://vic3.paradoxwikis.com/On_action`.
  - Access: the export was Chris's own supervised Claude Code session in the built-in browser; no agent fetches the wiki. To refresh, Chris's session repeats that export; there is no split script, as no raw export is kept.
  - `docs/*.log` and the vanilla install win over this wiki on any conflict (#5850); older pages may predate game updates.
