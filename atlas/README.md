# sprite-foundry: how it works

Mapped at 2027-01-02 from commit 30f494e by Atlas 1.28.0.

## What this is

11 parts, mostly Python (73 files), GDScript (4), Astro (2), CSS (2), JavaScript (2), TypeScript (2) and shell (1). Work enters through 4 doors; the busiest is CI, which reaches 7 parts. It deploys a site to GitHub Pages. People run the Godot project.

## What changed since 2027-01-02 (7f68a4d)

- site/astro.config.mjs is now read by tests/test_wave_g16_foundry.py.
- site/src/components/Search.astro is now read by tests/test_wave_g16_foundry.py.
- site/src/styles/global.css is now read by tests/test_wave_g16_foundry.py.
- 2 files added and 5 changed content, across 5 parts.

## What comes in

1. **CI.** On a pull request; on a push touching 14 paths; or by hand. Runs 3d-prerender/test_texture_patch_region.py, foundry/__init__.py, foundry/cli.py and 22 more; checks 3d-prerender/texture_patch_region.py, CHANGELOG.md, LICENSE and 15 more.
2. **Deploy site to GitHub Pages.** On a push to main touching 2 paths; or by hand. Runs site/astro.config.mjs and site/src/.
3. **OpenSSF Scorecard.** On a `branch_protection_rule` event; on a schedule (`19 1 * * 6`), Saturday at 01:19 UTC; or by hand. Runs no file this map can see.
4. **the Godot project** (what Godot runs). Starts game/godot/render-lab/scenes/render_lab.tscn.

## What happens through CI

1. The workflow runs 3d-prerender/test_texture_patch_region.py and 3d-prerender/test_render_paths.py in 3d-prerender, foundry/__init__.py, foundry/cli.py and foundry/db.py in foundry, pipeline/test_hunyuan3d_shape.py and pipeline/test_hunyuan3d_texture.py in pipeline, verify.sh in the repository root, site/check-site.mjs, site/astro.config.mjs and site/src/ in the site, and tests/ in tests; it checks 3d-prerender/texture_patch_region.py in 3d-prerender, foundry/ in foundry, fuzz/ in fuzz, 4 files in pipeline, and 5 files in the repository root.

## Who reads the results

CI writes nothing this map can see.

## The other doors

**Deploy site to GitHub Pages** runs site/astro.config.mjs and site/src/, and deploys the site.

**OpenSSF Scorecard** runs no file this map can see and uploads a SARIF report to code scanning.

**the Godot project** (what Godot runs) starts game/godot/render-lab/scenes/render_lab.tscn.

## What breaks what

- **foundry** is imported by 3 parts (fuzz, pipeline, the repository root), and by 1 more only from tests; it sits on the path of 1 door.
- **pipeline** is imported by 1 part (fuzz), and by 1 more only from tests, is run as a child process by 1 part (foundry), and sits on the path of 1 door.
- **3d-prerender** is imported by 1 part (fuzz), and by 1 more only from tests; it sits on the path of 1 door.
- **the site** is imported by no other part and sits on the path of 2 doors.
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

- **preflight/contact-sheet-placeholder.png** is written by preflight/gen_contact_sheet.py.

## Hand-authored

People write .github/, the repository root and site/. The data in pipeline/chars/ is written by no code this map names; 24 writes with paths built at run time may land here.

## Where to start

.github/workflows/ci.yml → foundry/cli.py → foundry/mechanical.py → foundry/db.py

Read those in order to follow one pull request end to end.

## What this map cannot see

- 24 writes and 17 reads use paths built at run time and are not named here.
- 20 writes go to places this repository does not track, so they are not listed as generated.
- 25 writes and 11 reads go to a path their caller passes, not to this repository.
- 7 writes go to the directory the command is run in (bakeoff/) or a path their caller passes, not to this repository.
- Statistics confidence is low: fewer than 30 qualifying commits in the window, and fewer than 25 source files reach 10 revisions.

Regenerate with `npx --yes @dogfood-lab/atlas map`.
