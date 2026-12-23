# Visual associations

For a montage, ask what **changes** between the two pictures. Write the
event before searching. For example, a patient asks to regain sight, then
a woman sweeps hostile eyes away. In one picture sight is precious. In the
other it costs her privacy. Keep those readings separate from object records.

## Find leads in parallel

Run in the working folder. Give each run a fresh local output path.

```bash
uv run python3 ~/Projects/skills/taste/discover.py \
  "a body becoming a musical instrument" --visual "fingerprints on a score" \
  --channel graphic-traces --channel diagrams-of-thought \
  --connections 1357436 --limit 28 --output leads.json
```

- Local descriptions use `just taste` and visual search uses `just media-search`.
  Keep the brief and private files local. The results can include personal
  paths. Share source links and selected images only as requested.
- Find public channel pages with site search for `site:are.na` plus a medium,
  verb or artist. Pass the URL or slug. Inspect the [first page of blocks](https://www.are.na/developers/explore/channel/contents)
  and the linked source. Use a selected block's numeric ID for
  `--connections` to discover other collectors. [Global search](https://www.are.na/developers/explore/search)
  can require a Premium token. The limit bounds each fetched page before
  filtering for images and each local search before exclusions.
- When Lens is requested, add `--lens https://iiif.wellcomecollection.org/image/V0011094/full/960,/0/default.jpg`
  with an appropriate **public** Wellcome, Wikimedia or Are.na image URL.
  This uses Google Images' Search by image in an isolated agent-browser session.
  It sends only that URL as the query. Never upload a sync, private URL or
  contact sheet. Inspect candidate pages for attribution. On consent, empty
  output or challenge, report Lens unavailable and keep the other lanes.
  A text search is a separate source. A failed lane returns status 1 after
  saving successful lanes with the error in the JSON.
- For a rerun, pass `--seen seen.json`, a JSON list of public source URLs
  previously shown. The filter matches X posts, Pinterest pins and exact
  links. It leaves the originals intact. Inspect a thumbnail sheet against
  prior boards to catch mirrors, different frames and repeated compositions.
  Export the cumulative list for next time. Keep shown, noticed, explicitly
  saved and used in a cut separate. Never write retrievals to the sync.

## Find the part an embedding misses

1. Write three queries per event. Try the visible object, the proper name
   and a consequence with the names removed. Search both directions.
   Try "wax wings", "Icarus", then "the invention that kills its inventor's
   child". The last phrase often needs a human or catalogue bridge.
2. Give the second source a different job. Use [Warburg](https://iconographic.warburg.sas.ac.uk/)
   for what a figure is doing, [Wellcome](https://developers.wellcomecollection.org/)
   for the object left behind, [Furnace and Fugue](https://www.furnaceandfugue.org/atalanta-fugiens/emblem01)
   for an image with words and music, [FilmColors](https://filmcolors.org/)
   for a physical frame. Follow the source and read the record. A repost's
   caption can be wrong. Mark unattributed images and editorial titles.
3. Open the images. Lay out one anchor with several candidates. Keep the
   shape or action that survives a fast cut. Ask what the second picture
   changes about the first. Swap in the closest lookalike and reverse the
   order. If nothing changes, keep the strongest example once. A repeated
   motif should do something new when it returns.
4. For music, listen around a specific timestamp. Try a late cut over the
   decay and one held image through a beat. Hide the caption. If the event
   only exists in the explanation, flag it as a research lead. Preserve
   a surprising exception when the source evidence makes it worth a hold.
5. Show actual images side by side with the cue, two source links, one
   concrete edit and a separate interpretation. Mark a proposed connection
   as editorial. Never infer shared history, intent or a personal preference
   from proximity. Judge retrieval on known works by rank, with the target
   confirmed in the index. Judge an edit on what survives viewing with sound.
