# sprite-foundry: how it works

Mapped at 2026-12-08 from commit 1d7349c by Atlas 1.28.0.

## What this is

11 parts, mostly Python (67 files), GDScript (4), CSS (2), TypeScript (2), Astro (1), JavaScript (1) and shell (1). Work enters through 4 doors; the busiest is CI, which reaches 6 parts. It deploys a site to GitHub Pages. People run the Godot project.

## What changed since 2026-12-05 (3d94fda)

- fuzz now imports 3d-prerender.
- fuzz now imports foundry.
- fuzz now imports pipeline.
- And 2 more new imports between parts.
- CI's push trigger now also names `fuzz/**`, `pyproject.toml` and `uv.lock`.
- CI now also runs pipeline/test_hunyuan3d_shape.py, pipeline/test_hunyuan3d_texture.py and tests/.
- CI now also checks 3d-prerender/texture_patch_region.py, conftest.py, foundry/ and 5 more.
- And 1 more change to a door.
- LICENSE is now also read by pyproject.toml.
- README.md is now also read by pyproject.toml.
- pipeline/chars/ is now also read by tests/test_fuzz_corpus.py.
- And 3 more new writers and readers of places.
- fuzz is a new part, drawn from `fuzz/**`.
- 7 files added and 14 changed content, across 7 parts.

## What comes in

1. **CI.** On a pull request; on a push touching 14 paths; or by hand. Runs 3d-prerender/test_texture_patch_region.py, foundry/__init__.py, foundry/cli.py and 14 more; checks 3d-prerender/texture_patch_region.py, CHANGELOG.md, LICENSE and 14 more.
2. **Deploy site to GitHub Pages.** On a push to main touching 2 paths; or by hand. Runs site/astro.config.mjs and site/src/.
3. **OpenSSF Scorecard.** On a `branch_protection_rule` event; on a schedule (`19 1 * * 6`), Saturday at 01:19 UTC; or by hand. Runs no file this map can see.
4. **the Godot project** (what Godot runs). Starts game/godot/render-lab/scenes/render_lab.tscn.

## What happens through CI

1. The workflow runs 3d-prerender/test_texture_patch_region.py in 3d-prerender, foundry/__init__.py, foundry/cli.py and foundry/db.py in foundry, pipeline/test_hunyuan3d_shape.py and pipeline/test_hunyuan3d_texture.py in pipeline, verify.sh in the repository root, and tests/ in tests; it checks 3d-prerender/texture_patch_region.py in 3d-prerender, foundry/ in foundry, fuzz/ in fuzz, 4 files in pipeline, and 5 files in the repository root.
2. It writes to game/godot/render-lab/scripts/auto_lab.gd.
3. It also writes to bakeoff/ and game/godot/render-lab/assets/, which are not tracked.

## Who reads the results

- **game/godot/render-lab/scripts/auto_lab.gd** is read by game/godot/render-lab/scenes/render_lab.tscn.

## The other doors

**Deploy site to GitHub Pages** runs site/astro.config.mjs and site/src/, and deploys the site.

**OpenSSF Scorecard** runs no file this map can see and uploads a SARIF report to code scanning.

**the Godot project** (what Godot runs) starts game/godot/render-lab/scenes/render_lab.tscn.

## What breaks what

- **foundry** is imported by 3 parts (fuzz, pipeline, the repository root), and by 1 more only from tests; it sits on the path of 1 door.
- **pipeline** is imported by 1 part (fuzz), and by 1 more only from tests, is run as a child process by 1 part (foundry), and sits on the path of 1 door.
- **3d-prerender** is imported by 1 part (fuzz), and by 1 more only from tests; it sits on the path of 1 door.
- **fuzz** is imported only from tests, by 1 part (tests), and sits on the path of 1 door.

## What tends to change together

No two source files changed together often enough to name.

Window: 180 days; a pair counts from 3 shared commits, since the window holds fewer than 30 qualifying commits.

## What no test touches

- **render-lab** is imported by no test.

## Written but never read

- **preflight/contact-sheet-placeholder.png** is written by preflight/gen_contact_sheet.py and read by nothing else in this repository.

## Helpers that look duplicated

These are candidates from names and call order, not a judgement.

- **build_parser** is exported by 3d-prerender/cli.py (3d-prerender) and foundry/cli.py (foundry); the two look alike.
- **main** is exported by 3d-prerender/cli.py (3d-prerender) and foundry/cli.py (foundry); the two look alike.

## Generated, never hand-edited

- **game/godot/render-lab/scripts/auto_lab.gd** is written by pipeline/foundry_finish.py.
- **preflight/contact-sheet-placeholder.png** is written by preflight/gen_contact_sheet.py.

## Hand-authored

People write .github/, the repository root and site/. The data in pipeline/chars/ is written by no code this map names; 15 writes with paths built at run time may land here.

## Where to start

.github/workflows/ci.yml → foundry/cli.py → foundry/mechanical.py → foundry/db.py

Read those in order to follow one pull request end to end.

## What this map cannot see

- 15 writes and 19 reads use paths built at run time and are not named here.
- 26 writes go to places this repository does not track, so they are not listed as generated.
- 16 writes and 9 reads go to a path their caller passes, not to this repository.
- 7 writes go to the directory the command is run in (bakeoff/) or a path their caller passes, not to this repository.
- Statistics confidence is low: fewer than 30 qualifying commits in the window, and fewer than 25 source files reach 10 revisions.

Regenerate with `npx --yes @dogfood-lab/atlas map`.
