---
name: taste
description: "Use for visual associations, edit references, Are.na and Google Lens alongside saved media, choosing a visual direction for an app, UI, page, 3D scene, animation, diagram, poster or artwork, or matching menswear to Markus's taste. For clothing use the shopping profile and votes. Excludes data-form choice (/figure) and interaction design."
user-invocable: true
argument-hint: "[design brief]"
allowed-tools: [Bash, Read]
---

# Taste

The design library covers a selection of Markus's saved images and videos.
Search the descriptions, look at the actual media, then design from what you saw.

```bash
just -f ~/Projects/personal/justfile taste "<brief>" -k 12
just -f ~/Projects/personal/justfile taste "<brief>" --kind interface,diagram-dataviz --json
```

Kinds: `art`, `interface`, `graphic-design`, `diagram-dataviz`, `3d-render`,
`architecture-interior`, `object-product`, `photography`. Results print the kind,
the path, and the description. For a video the path is a 2x2 frame grid in the
order 10/35/60/85% of the clip; `--json` also gives the original video `path`.

## How to use it

For visual associations, montage, or a new round of image pairs, read
[ASSOCIATIONS.md](ASSOCIATIONS.md). Run `discover.py` for parallel local
and public leads. Test the relation against the images and the cue.

For Markus's menswear, shoes, belts and jewelry, start with the clothing entry in
[`life/CURRENT.md`](/Users/alien/Projects/personal/life/CURRENT.md) and its linked
shopping brief. Read the latest local votes and comparison answers alongside
the photos. A purchase identifies a chosen model and colorway, a might-buy pin
records purchase interest, and a vote concerns the particular piece. Use a worn
photo when judging fit.

1. Run two or three searches that phrase the brief differently: the artifact
   ("analytics dashboard"), the quality ("dense tabular data, monospace"), and
   the feeling or medium ("print-like, muted palette").
2. Read the images of the best 6-10 hits with the Read tool. The description
   locates; the image decides. Drop hits that only matched on words.
3. Name what you take from each one you use: "grid and type scale from X,
   palette from Y". Borrow moves, never copy a whole piece.
4. Say which brief the references serve. Taste here depends on the job, so a
   reference that is right for a poster may be wrong for a settings screen.

## Limits

- Descriptions are unverified. Check the stored model and prompt version
  in the description records when provenance matters. The current generator
  default can differ from the model that wrote a saved description. No
  description records why Markus saved something.
- Saved items are all positives: the library knows what he kept, not what he
  rejects. Do not infer dislikes from absence.
- Images open from the local archive through the personal workspace links.
  If a hit is unavailable, check `just links-check --consumer media` in
  the personal repo. Run `just search-refresh` to update the local indexes.
- For visual matches beyond the described selection, run
  `just media-search "<brief>"` in the personal repo. This uses local CLIP.
- `just taste-update` previews the description backlog. Only an explicit
  `--apply` sends media to the vision model. Nightly indexing stays local.
