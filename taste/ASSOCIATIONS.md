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

## Search an implied meaning

For an abstract cue, independently propose a short subject name and a
concrete scene someone could recognize. Use the original brief for local
caption search. Try both visual queries against the existing CLIP index.

```bash
uv run python3 ~/Projects/skills/taste/discover.py \
  "a task that undoes itself each night" --subject "Sisyphus" \
  --visual "a tiny figure bracing against a huge stone on a slope" \
  --limit 10 --output candidates.json
```

When both CLIP queries succeed, the visual list takes turns in subject-first
order, skipping repeated assets and preserving which query supplied each
row. The final list respects the same limit. An unavailable query keeps its
error and the surviving list. Try the same cue with different plausible
stories before concluding the library has no match.

Record three things separately. What is visible? What does a linked source
say about this work or motif? What would the proposed pairing suggest?
For example, [Ahmed Mater](https://www.ahmedmater.com/artworks/magnetism)
describes the pilgrims evoked by his magnet and filings. A similar black
cube alone cannot establish that reading. Keep documented context separate
from speculative tags. Never turn formal resemblance into allegations about
people or groups.

For comparisons, freeze the queries before annotation. Send only expressly
selected inputs to an external model. Keep additional controls local.
Give every candidate in each comparison the same treatment. Report the
pool size, exact ranks and a separate assessment of plausible alternatives.

## Find a story between two images

For mythology, scripture, rituals and visual symbolism, describe what happens
in the first image and what it might cost. For a saved picture use one
visible action plus one possible consequence in the brief. Keep the
concrete action by itself in `--visual`. Generic captions such as “a stylized
figure” can repeatedly attract the same unrelated story. Inspect the top
two accounts and retain neither if both miss the event. Leave names out
for the first pass.

```bash
uv run python3 ~/Projects/skills/taste/discover.py \
  "a killer denies the crime but the earth itself bears witness" \
  --visual "a handprint on a cave wall" --myths 2 --limit 8 --output witness.json
```

The `myths` list ranks short accounts in [myths.jsonl](myths.jsonl) using
the local `emb` text encoder. Each `via/<id>` list searches local X and
Pinterest images with that account’s proposed `metadata.scene`. The
scene is an editorial analogy. The source URL and passage locator support
the account only. Keep the direct search as a control. The nearest story
can still be irrelevant. Discard it when the action or consequence is wrong.
A history of propaganda describes the spread of a lie. Never use resemblance
to infer a crime, an affiliation or an accusation.

Choose one to three routes. Each has its own image limit and respects
`--seen`. Compare equal numbers of unique images per method when grading.
A failed route is reported separately. First use embeds the records offline
under `~/.cache/taste/myths/`, keyed by the catalog contents. Use a Git
checkout of this skill and the installed `emb` CLI with its cached model.
To add a story, read the cited passage, give it a stable distinct ID and
put a paraphrase in `text`. Put a different, filmable scene in metadata.
Keep proposed images and personal saves out of the source record.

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
