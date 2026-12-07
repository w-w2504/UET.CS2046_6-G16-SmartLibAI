# SmartLibAI procedural covers v2

The WebP collection is generated artwork for SmartLibAI, not original publisher covers.
It uses deterministic geometric motifs and text composed from catalog titles/authors.
No source-book illustrations, downloaded cover photographs or AI-generated images are
included in this v2 collection. The output contains rendered text, not font files.

Runtime mapping: `web/src/data/coverOverrides.generated.ts`.
Web output: 800 × 1200 WebP, 306 mapped book IDs in the current catalog.
The old SVG pilot collection was removed from the final repository; it remains recoverable from Git history. All 306 runtime mappings use the WebP collection.

Eight assets have the suffix `-generated-v2.webp` because their original filenames
are reserved by existing `.gitignore` rules for older user-provided/local-only
cover files. These eight files are newly rendered procedural artwork; those
ignore rules remain intact and the old local-only files are not distributed.

The full-resolution originals, generator experiments and local hash reports stay
under ignored `data/reports/`. They are not required to serve these static assets.
Reusing the font software or rebuilding on another machine requires checking the
chosen font's availability and license; no font software is bundled here.

The frontend-only visibility policy is separate from these static files. It does
not restrict direct API or static-asset access. See `web/BOOK_VISIBILITY.md`.
