# CueMentor — CV Prototype, through Milestone 4e
 
> Historical development notes. Photo names, paths, and run instructions below refer to earlier prototypes. See the [current README](../README.md) for the submission build.

This is a Python/OpenCV prototype of CueMentor: turning a single table
photo into a structured table state (boundary, ball positions, rough
colors) and, as of Milestone 4, a single recommended shot. **Scope has
changed from the original design**: this is now a desktop app (not
Android), 8-ball only (9-ball removed), single before-shot photo only
(no after-shot upload), and single-recommendation only (no skill tiers).
See the Milestone sections below for what changed and why, in order.

## How to run

```
cd src
python3 detect_table.py ../test_images/photo1.jpg ../output
python3 detect_balls.py ../output/table_detect_result.json ../test_images/photo1.jpg ../output
```

Outputs land in `output/`: `boundary_debug.png`, `balls_debug.png`,
`balls_unmasked_debug.png`, and the two `*_result.json` files with raw
numbers (corners, symmetry score, detected balls and their rough colors).

## What this photo told us

The one photo we have (`test_images/photo1.jpg`) was **not** taken per
FR-04 (midpoint of a long rail, whole table in frame). It's a close, angled
shot from near a corner, and the table is cut off by the frame on **both**
the left and right edges. That turned out to matter a lot:

### Table boundary detection — partially working, found a real limitation
- **Works:** isolating the correct table's blue felt from several
  identical-colored tables in the background, by taking the largest
  contour. This was the main risk for the "largest contour" approach and
  it held up.
- **Broken by the photo, not the algorithm:** two of the four "corners"
  the approximation found are just where the table's outline hits the
  edge of the frame (x=0 and x=2575, the literal image boundaries), not
  real table corners. Because the quad-fitting step assumes it's given
  four true corners, this badly distorts the perspective quad — it ends
  up excluding part of the real playing surface, which is why the ball
  mask (`balls_debug.png`) looked wrong at first and only picked up 4 of
  9 balls.
- This is a direct, concrete demonstration of *why* FR-04 requires the
  whole table in frame: the corner-detection and perspective-correction
  approach genuinely depends on it. It is not a reason to abandon the
  approach — it's evidence the constraint is load-bearing, not just a
  nice-to-have.
- Also fixed a real bug along the way: the first symmetry-score
  implementation was a no-op (it compared each rail corner's distance to
  the midpoint of that same two-point rail, which is always exactly equal
  by definition). It's now based on comparing the two side "leg" lengths
  and how centered the near rail is in the frame, and it correctly flags
  this photo as asymmetric (leg ratio 0.51 — one side roughly double the
  other's length).

### Ball detection — promising, needs tuning
Run directly on the full photo (no table mask, since the mask was still
broken), plain Hough circle detection found:
- 6 of 9 balls on the main table correctly, centered well: cue ball,
  8-ball, two stripes, two solids.
- Missed: the purple ball, one green stripe ball, and the ball held in a
  hand at the frame edge.
- False positives: pocket cutouts (round, dark, similar size to a ball)
  and a few background shapes on other tables.

### Color classification — rough proof of concept only
Classifying each detected circle's center patch by hue correctly separates
obvious cases (white cue ball, black 8-ball, orange, blue, red/pink) but
**cannot yet tell solids from stripes** — that needs a dedicated check
(e.g., looking for a white band across the ball), which is a known gap,
not yet built.

## Honest bottom line

This one photo is useful for stress-testing ball detection and the
symmetry check, but it can't validate the perspective-correction math,
because it doesn't meet the capture constraint the design depends on.
Next real test photos should be taken from the midpoint of one long rail
with the **whole table** visible in frame (both corners of the far rail
and both corners of the near rail all inside the shot).

## Milestone 2: synthetic conforming photo + scoring module

We still don't have a real FR-04-conforming photo (midpoint of a long
rail, whole table in frame). Rather than guess at the perspective math's
correctness against another possibly-flawed real photo, `src/synth_photo.py`
renders a **synthetic** test image where the capture geometry is exactly
right by construction (symmetric trapezoid, correct near/far perspective
scaling, 6 pockets, 9 balls), with every position recorded as ground
truth in `test_images/synthetic_midpoint_ground_truth.json`. This is
clearly not a real photo — it's only useful for checking whether the
detection *math* is right, independent of real-world photo quality.

Run it with:
```
python3 src/synth_photo.py
python3 src/detect_table.py test_images/synthetic_midpoint.jpg output_synth
python3 src/detect_balls.py output_synth/table_detect_result.json test_images/synthetic_midpoint.jpg output_synth
python3 src/compare_ground_truth.py
```

### Results against known ground truth
- **Table corners:** off by 36-47px (on a ~1300px-scale table, roughly
  3% error), consistently biased inward. Root cause identified: the
  corner pockets are drawn right at the true corners and bite a circular
  notch out of the felt contour there, pulling the detected corner
  inward by roughly the pocket's radius. This is a real, explainable,
  fixable issue (e.g., fit straight lines along the rail edges away from
  the pockets and intersect them for the corner, instead of trusting the
  raw contour corner).
- **Symmetry check:** correctly scored this conforming capture as
  0.968 (PASS), versus 0.746 (FAIL) for the real off-center photo in
  Milestone 1 — good evidence the metric actually discriminates a good
  capture from a bad one, not just a number that always passes or fails.
- **Ball detection:** 9/9 found, 0 false positives, position error of
  0-1.4px. Confirms the Hough-circle approach is sound once given a
  correctly-masked playing surface; the real photo's weaker recall (6/9)
  is attributable to real-world noise (lighting, focus, occlusion), not
  a flaw in the basic approach.
- **Color classification — found and partly fixed a real bug:** the
  original version sampled only the ball's dead-center pixel, which
  landed on every stripe ball's horizontal white band and misclassified
  **all 4 stripe balls as the cue ball**. This isn't a quirk of the
  synthetic rendering — a real stripe ball's white band passes through
  its visual center from most camera angles too, so this would have
  misfired on real photos. Fixed by additionally sampling two points
  directly above/below center (clear of a horizontal band) and comparing
  against the center sample: 3 of 4 stripes are now correctly tagged
  `stripe` with roughly the right color family; one stripe still misses
  (likely JPEG-compression/edge-antialiasing noise right at the sample
  points), and pure red sometimes lands in the "orange" hue bucket for
  the same reason. Both are tuning issues with an understood cause, not
  open questions about the approach.

## Difficulty / payoff scoring (`src/scoring.py`)

Pure 2D geometry, no dependency on the CV pipeline at all, so this was
built and checked against hand-worked coordinate examples (run
`python3 src/scoring.py`) independent of photo quality:
- **Difficulty score** (FR-09): weighted combination of total shot
  distance and cut angle. Verified a straight-in shot (0deg cut) scores
  low and a 90deg cut scores high and is flagged as not makeable.
- **Tangent-line projection** (FR-10): verified the projected cue-ball
  landing direction is always exactly perpendicular to the object ball's
  travel direction, and that the correct one of the two possible
  perpendiculars (the "forward-continuing" one, not the reversing one) is
  chosen for an actual cut shot. Note: a perfectly straight-in shot is a
  genuinely degenerate case for this rule (there's no defined cut angle,
  so neither perpendicular is more "forward" than the other) — this
  matches real physics, not a bug, but is worth knowing about.
- **Payoff score**: applies difficulty_score() again from the projected
  landing spot against every other ball/pocket combination and takes the
  easiest result, as specified in Section 8.4 of the report. The
  fixed-fraction cue-ball travel distance (`TANGENT_TRAVEL_FRACTION`,
  currently 0.5) is still an uncalibrated placeholder, exactly as
  disclosed in the report — nothing new there.

## Milestone 3: scope/platform change, real-photo validation, desktop app shell

Per direct instruction, three things changed:
1. **Platform is now a computer app, not Android.** tkinter isn't
   available in this environment, so rather than commit early to a
   native GUI toolkit, `app.py` runs CueMentor as a small **local** Flask
   app: `python3 app.py`, then open `http://127.0.0.1:5000` in your own
   browser. This is NOT a hosted web service — nothing leaves the
   machine, it's a local desktop tool whose UI happens to render in a
   browser. NFR-01 (on-device, no server dependency) still holds.
2. **9-ball is removed.** 8-ball only, going forward.
3. **The optional after-shot photo is removed entirely**, along with the
   Outcome Analysis component and FR-15/16/18. There is now exactly one
   photo per session, not an optional second one.

### Real-photo validation — and a real bug found and fixed
Given 12 new real photos, 3 were tested. One (`photo_a`) **crashed the
pipeline outright** with a `ZeroDivisionError`. Root cause: `order_corners()`
used a sum/diff heuristic suited to near-axis-aligned rectangles (the
standard document-scanning case), but our actual capture geometry is a
wide, flat trapezoid (camera near table height, looking down/across the
table) — and on this real photo, that heuristic mislabeled two genuinely
different corners as the same point, producing a degenerate quad that
crashed the symmetry calculation.

Fixed two ways:
- `order_corners()` now splits points by y (top two = far rail, bottom
  two = near rail) and orders each pair by x — suited to our actual
  geometry instead of a generic heuristic.
- `symmetry_score()` now detects a degenerate quad (near-zero leg length)
  and reports it as a failed detection instead of crashing. A crash here
  is exactly what NFR-07 (graceful degradation) says shouldn't happen.

**After the fix, `photo_a` — a real, reasonably well-framed photo —
detected a correct table quad, scored 0.977 on the symmetry check
(PASS), and found all 9 balls correctly with plausible colors.** This is
the first real (non-synthetic) photo to fully validate the pipeline
end-to-end. The synthetic test from Milestone 2 was re-run to confirm no
regression (still 0.968, PASS).

The other two test photos: `photo_b` genuinely fails the symmetry check
(table cut off at both frame edges, same issue as the Milestone 1 photo —
a real framing problem, not a bug); `photo_c` finds no 4-point quad at
all, most likely because balls occluding the rail in several places made
the contour too jagged for the tried approximation tolerances to settle
on 4 points — a real, understood limitation (worth trying more tolerance
values or a convex-hull-based quad fit later), not chased further yet.

### Try the desktop app
```
pip install flask --break-system-packages   # already installed here
python3 app.py
```
Then open `http://127.0.0.1:5000`, upload a photo, and it runs table +
ball detection and shows the results and debug overlay in the page.
Tested end-to-end against a real photo (200 OK, 9/9 balls, symmetry
0.977) before being included here. It does not yet call `scoring.py` —
that needs an 8-ball rules layer (legal shots given a group assignment)
that hasn't been built yet.

## Milestone 4 — scope reduction + single-shot recommendation engine

Two more scope reductions were applied this round, on top of Milestone 3's
platform change (desktop, not Android):
- **9-ball is already gone** (Milestone 3); this round removed **skill
  tiers** too. There is no Beginner/Intermediate/Advanced selection and no
  offense/defense fallback choice. The app now does one thing: given a
  photo and a declared group (Solids/Stripes/Open), it recommends **one**
  shot, or states plainly why it couldn't.

### New modules
- **`pockets.py`** — `estimate_pockets(corners)`. The 4 corner pockets are
  approximated as the 4 detected table corners themselves (justified by
  Milestone 2's finding that detected corners already sit biased slightly
  inward, near the true pocket mouth). The 2 side pockets are approximated
  as the pixel-space midpoint of each long rail. This is **not** true
  perspective geometry — documented as a known simplification, same as
  everything else pixel-space in this prototype.
- **`rules.py`** — minimal 8-ball legal-target logic. Classifies each
  detected ball as cue/eight/solid/stripe/unknown and returns which balls
  are legal to shoot at given the declared group, including the
  end-of-game case (own group gone → 8-ball becomes legal). Documented
  simplification: this only looks at what's visible in the current photo,
  not a running count across the whole game.
- **`recommend.py`** — `generate_recommendation(...)`. For every legal
  target ball × every pocket, computes `difficulty_score` (rejecting
  anything geometrically uncuttable, cut angle ≥ 90°), checks that
  neither the cue→object nor the object→pocket path passes within a
  clearance radius of any other ball on the table (a new, simple
  point-to-segment obstruction check — not real collision geometry),
  then ranks surviving candidates by difficulty plus a weighted payoff
  (the difficulty of the best follow-up shot, via the existing
  tangent/90°-rule projection in `scoring.py`). Returns the single best
  candidate, or `shot: null` with a plain-language reason. It
  deliberately does **not** fall back to recommending a defensive/safety
  shot when no offensive shot is makeable — that's a known, stated gap,
  not a silent failure.
- `app.py` was updated to find the ball classified `cue` and call
  `generate_recommendation`, showing the result (or the no-shot reason)
  on the results page alongside the existing detection debug view.

All three new modules were validated against the Milestone 2 synthetic
ground-truth scene first (known cue/ball positions, known pockets) before
being trusted on a real photo — for "solids", "stripes", and "open" the
results were geometrically sane (e.g. "stripes" correctly picked the
nearest, easiest legal ball; "open" correctly matched the globally best
option across both groups).

### Real-photo bug found and fixed: cue ball / 8-ball misclassified
Wiring the recommendation engine into `app.py` and testing it against
`photo_a` (previously validated for detection: symmetry 0.977 PASS,
9/9 balls) immediately surfaced a new bug: every group option returned
"No cue ball found" — meaning `classify_color()` in `detect_balls.py`
wasn't correctly identifying the cue ball or the 8-ball on this real
photo, despite Hough circle detection finding both of them correctly as
circles.

**Root cause, confirmed by direct pixel inspection, not guessed:** both
balls are glossy and sit on bright blue felt. On this photo, that felt
color visibly reflects onto one side of each ball — our real cue ball's
upper sample point read clean white (HSV ~v230, s46) while its lower
sample point read a blue-cast reading (s173, failing the white test);
our real 8-ball's center/lower/side samples read dark-but-saturated
(e.g. v65, s199) while a stray highlight on one sample point read bright
(v175). The original `classify_color()` required **both** off-center
sample points to agree before calling a ball white or black — written
that way specifically to catch stripe balls, where the band only crosses
the center so both off-center points should agree on the true color. On
these two real balls, one single reflection-corrupted sample point was
enough to make the whole ball get swept into the stripe/solid branch
instead (the cue ball was reported as "cyan (stripe...)", the 8-ball as
plain "blue solid").

**Fix:** require the center plus only *one* of the two off-center points
to agree (OR instead of AND) before calling a ball cue/8-ball; also
raised `is_blackish()`'s value cutoff from 70 to 120, since the real
8-ball's dark samples weren't desaturated the way that threshold assumed
(no genuine colored ball in any of our real photos read this dark, so
value alone is a safe signal once this low). This directly addresses
"Next steps" item 6 from Milestone 3, though via a 3-point OR-vote rather
than a full ring/majority vote. Verified both ways:
- Real photo `photo_a`: cue ball and 8-ball now correctly labeled; all 7
  other, previously-correct ball classifications are **unchanged**
  (the fix only changes behavior in the specific case it targets).
- Synthetic ground truth: still 9/9 matched, same as before the fix —
  no regression.

### Honest end-to-end result on the one fully-working real photo
With the cue ball bug fixed, `generate_recommendation` now runs
end-to-end on `photo_a` for all three group options — and returns
`shot: null` for all three, with "no makeable, unobstructed shot found."
This was checked by hand, not just accepted at face value: of the 42
target-ball × pocket combinations, 19 are geometrically makeable
(cut angle < 90°), and **every one of those 19 is blocked** by another
ball sitting almost exactly on the cue→object or object→pocket line
(obstacle distances found: as close as 0.6px from the path, nothing
cleanly clear of the 77px clearance radius). Looking at the photo, the
7 object balls really are loosely strung out in close to a single band
across the table, so this is a genuine finding for this specific photo,
not a bug being papered over. It does mean we still don't have a real
photo that demonstrates a *positive* recommendation end-to-end — that
remains open, see Next steps.

One related simplification worth flagging honestly: the obstruction
clearance uses one fixed ball radius constant for every ball, rather
than each ball's own detected radius (which legitimately varies ~18-34px
across this photo due to perspective). It didn't change today's result
(every blocked path was blocked by a wide margin except one at 72.6px vs.
a 77px clearance), but it's a real approximation, not calibrated.

`photo_b` and `photo_c` are unchanged from Milestone 3 (`photo_b` still
correctly fails the symmetry check due to bad framing; `photo_c` still
finds no quad) — not revisited this round, since this round's scope was
the recommendation engine, not detection robustness. (`photo_b` itself
has since been deleted from the repo at the user's request — its
venue/framing was a dead end, not worth keeping as a test case.)

## Milestone 4b — tested against the full batch of 12 real photos

Note on file names: earlier sections refer to `photo_a`/`photo_b`/`photo_c`,
three photos picked out of the original batch of 12 during Milestone 3
testing and copied into their own folder under those names. This round
tests the whole batch of 12 together, saved as `test_images/batch12/
photo_01.jpg` through `photo_12.jpg` (`photo_08.jpg` is missing on
purpose — that's `photo_b`, deleted per direct instruction). For anyone
cross-referencing: `photo_11.jpg` is `photo_a`, `photo_09.jpg` is
`photo_c`.

Everything above was checked against exactly one real photo. This round
ran the full pipeline (table detection → ball detection → recommendation)
against all 12 of the original real photos from the same venue, with
`photo_b` removed per direct instruction. Honest, complete results:

| Photo | Table detected? | Framing (symmetry) OK? | Result |
|---|---|---|---|
| 1, 6, 7, 9 (4 photos) | **No** — no 4-point quad found | — | Same class of failure as `photo_c`; not fixed this round. |
| 4, 5, 10 (3 photos) | Yes | **No** — correctly flagged as bad framing | Working as designed: these get rejected before a recommendation is attempted, same as `photo_b`. |
| 11 (= `photo_a`) | Yes | Yes | Already-known result: cue ball and 8-ball correctly found, but every geometrically possible shot is blocked by another ball (see Milestone 4 above). |
| 12 | Yes | Yes | Only 3 circles detected at all, no cue ball among them — too few balls found to do anything with. |
| **2, 3** | Yes | Yes | **A real, makeable, unobstructed shot was found and recommended** — the first time this has happened on a real (non-synthetic) photo. |

### Two more real bugs found and fixed while running this batch
Running the batch immediately surfaced two further bugs — both found by
inspecting actual output, not guessed at:

1. **More than one ball was getting classified as "the" cue ball or "the"
   8-ball.** On `photo_02`, 2 different circles were both called "cue",
   and 2 were both called "8-ball"; on `photo_03`, it was 4 and 4. Visual
   inspection confirmed why: the Milestone 4 fix (requiring only one of
   two off-center sample points to agree, to tolerate felt-color
   reflection) is, as expected, more permissive — on these two photos it
   was permissive enough to also catch a second, genuinely dark/dim solid
   ball as "the 8-ball," and a different ball as "the cue ball." Since a
   real table only has one of each, `generate_recommendation` was silently
   using `balls[0]` and could have picked the wrong one.
   **Fix:** added `_dedupe_cue_and_eight()` in `detect_balls.py`. When
   more than one circle is classified "cue" or "solid_or_8" (8-ball), it
   now keeps only the single highest-confidence match (confidence =
   how many of the 3 sample points agreed, tie-broken toward the more
   extreme/clean reading) and relabels every other candidate back to a
   plain, clearly-marked "reclassified: ambiguous" guess rather than
   leaving duplicates in the result. Verified this doesn't regress the
   synthetic ground-truth test (still 9/9) or `photo_a` (still correctly
   1 cue, 1 eight).
2. **The reclassification label from fix #1 broke `rules.py`.** The new
   "reclassified: ambiguous white/**black** read" label text contains the
   word "black" — and `rules.py`'s `classify_ball_group()` was checking
   for the 8-ball by searching for the substrings `"8-ball"` / `"black"`
   inside the color-label text. That meant a demoted, explicitly-uncertain
   ball could get matched as if it were the real 8-ball purely because of
   wording in its own disclaimer, which was confirmed happening on
   `photo_03`'s "stripes" recommendation. **Fix:** rewrote
   `classify_ball_group()` to key off `kind_guess` first (the field
   `detect_balls.py` deliberately sets and that `_dedupe_cue_and_eight`
   deliberately clears to `"uncertain"` on demotion) and only fall back to
   label-text matching for cases `kind_guess` doesn't cover, with the
   8-ball case removed from that text-based fallback entirely so this
   specific collision can't recur.

### Honest caveat on the two real successes (`photo_02`, `photo_03`)
Both recommendations were checked by hand against the actual photos, not
just trusted because the code returned a non-null result — this surfaced
one more limitation worth stating plainly: on `photo_02`, a second real,
pale-colored ball sitting at a pocket mouth was never detected as a
circle at all (confirmed by cropping and looking at that exact spot in
the original photo). It wasn't the cue ball or 8-ball, so it didn't
trigger the bugs above, but it also means the "unobstructed path" check
only knows about the balls it successfully detected — if an undetected
ball happens to sit on the recommended path, the recommendation would be
wrong without any way to tell from the output alone. This hasn't been
observed to actually break a result yet, but it's a real gap, not a
theoretical one: Hough circle detection misses real balls often enough
in this batch (4 of 12 photos lost the table entirely; at least one
detected-table photo lost an extra ball) that "detected completely" is
an assumption the system currently makes silently.

## Milestone 4c — fixed table detection failing on 4 of 12 real photos

Directly asked: "can you make it so more photos work?" The single biggest
failure in Milestone 4b was `detect_table.py` finding no 4-point quad at
all on 4 of 12 real photos (`photo_01`, `06`, `07`, and `09` = `photo_c`).
Root-caused by actually looking at the binary mask, not guessed:

**The largest-contour step was finding the table FUSED with a
same-colored background blob** — another table's felt, a bright shirt,
a neon sign — touching the real table in the 2D image with zero gap
pixel between them. `cv2.findContours` then returns one jagged, non-quad
blob, which no reasonable `approxPolyDP` epsilon can turn into a clean
4-point polygon (confirmed by viewing the raw mask for `photo_01`: a
large white region clearly includes both the table AND a chunk of brick
wall / a person's shirt, directly connected).

One thing that was tried and deliberately **rejected**: widening the
`approxPolyDP` epsilon tolerance did make `photo_01` return a "quad" —
but inspecting the actual 4 points showed two of them sitting at the
literal top edge of the frame, on background, not on the table. A wrong
quad that looks successful is worse than an honest failure, so this
wasn't used.

**Fix:** when the direct approach finds no quad, `detect_table.py` now
falls back to an erosion-based isolation step (`_isolate_largest_component`
in `detect_table.py`): erode the mask with an escalating kernel size
until the table and the fused background blob separate into different
connected components (a thin visual connection breaks under erosion well
before a solid blob does), keep only the larger surviving component,
re-dilate it back toward its original size, and retry the same (tight,
unwidened) epsilon fit on that cleaned-up mask. Escalating sizes
(15 up to 171px) are tried and stopped at the first success, rather than
one fixed value, because how much erosion is needed varies by photo, and
a fixed large value was directly confirmed to erode some photos' smaller
table regions away to nothing.

**Verified, not just trusted:** every one of the 4 previously-failing
photos now finds a quad, and all 4 were checked by eye — the detected
quad overlaid on the original photo — to confirm it traces the real
table and not a stray shape (`photo_01` needed erosion size 111;
`photo_06`, `07`, `09` needed size 31). The synthetic ground-truth test
still passes 9/9 corners/balls with no regression, and none of the 7
already-working photos changed behavior (the fallback only ever
triggers when the direct method already failed).

Net effect on the full batch: table detection now succeeds on **11 of 11**
remaining real photos (up from 7 of 11). Of those, the symmetry/framing
check still correctly rejects some as badly-framed (that check is
working as intended, not a bug), and `photo_04` still picks the wrong
region entirely (a separate, not-yet-fixed issue — see Next steps). But
one photo that was completely unworkable before (`photo_09`, formerly
`photo_c`) now goes all the way through table detection → ball detection
→ a real recommended shot, verified via an actual HTTP request to the
running Flask app, not just the underlying Python functions. That brings
the count of real photos with a genuine, app-verified recommendation
from 2 to 3 (`photo_02`, `photo_03`, `photo_09`).

## Milestone 4d — defensive-shot fallback, ball-detection fixes, `photo_04` removed

Three direct instructions this round: delete `photo_04` from the test
batch, make ball detection better, and add a defensive-shot fallback for
when no offensive shot exists.

### `photo_04` deleted

Removed from `test_images/batch12/` per direct instruction. It had its
own, different table-detection failure (the largest contour there was the
ceiling/light fixture, not the real table — see the old Next steps item
about it) which is now moot since the photo is gone, not fixed. The batch
is 10 photos (12 originally minus `photo_b`/`photo_08`, removed earlier,
and now `photo_04`).

### Ball detection bug #1: `minRadius` was too high for distant balls

Several real photos found very few balls (`photo_06`: 3, `photo_12`: 3,
`photo_10`: 6) despite visibly more being on the table. Root-caused by
cropping one specific, visibly-present, undetected ball and re-running
`cv2.HoughCircles` directly on just that crop: its true radius measured
~16.3px, below the original `minRadius=18` floor. This is a genuine
perspective effect (balls farther from the camera are smaller in the
image), not a detection flaw to paper over. **Fix:** lowered
`minRadius` to 12 in `detect_balls.py`. Checked across the whole batch for
new false-positive circles on felt/rail/pockets — none found directly
attributable to this change (see bug #3 below for a case that looked like
a new false positive at first, but wasn't).

### Ball detection bug #2: a stripe ball got misclassified as the cue ball

The `minRadius` fix above let Hough detect a ball on `photo_11` that
hadn't been found before — a stripe ball with a large, clean white-painted
hemisphere. It scored the same 2-of-3 "white" confidence as the real cue
ball, and the existing dedup tiebreak (prefers lower saturation = cleaner
white) picked the **wrong** one, because the stripe ball's clean paint
read even less saturated than the real cue ball's felt-reflection-tinted
surface. Diagnosed by directly sampling and comparing HSV at both ball
locations (confirmed a naive "add more sample points" fix would not have
caught this — both balls scored identically either way). The real
distinguishing signal: the stripe ball's colored hemisphere reads as a
genuinely vivid, fully-saturated color (s=235.6 at one sample point),
while the real cue ball's worst (most reflection-contaminated) sample
only reached s=173 — light-reflection tinting never gets that saturated.
**Fix:** added an `is_vivid_color(h,s,v) = v>150 and s>195` guard in
`classify_color()` — any ball with a sample point meeting it is
disqualified from being called "cue," regardless of how many other points
read white. Verified directly on `photo_11`: the real cue ball at
(764,1040) is now correctly reclaimed, and the stripe ball is correctly
labeled a stripe. Re-checked the synthetic ground-truth scene (still 9/9)
and spot-checked several other real photos for `cue_count<=1`.

### Ball detection bug #3: a genuine (not reflection-tinted) cue ball still missed by a hair

While validating the above, `photo_06`'s cue ball was found by Hough (a
red circle lands right on it, confirmed by overlay) but misclassified as
a plain green "solid." Direct HSV sampling showed why: its *center*
sample read `v=156.7`, just under the `is_whiteish` cutoff of `v>160` — a
mild shadow near the rail, not a reflection or a real color patch. Its
"above" sample read clean white; "below" read felt-blue (a shadow/
reflection artifact at the ball's edge near the rail). Because the
classifier required the *center* sample specifically to pass, this one
photo's borderline lighting fell through to the hue-based solid-ball
fallback and got labeled by whatever hue a dim, slightly-greenish-tinted
"off-white" happens to hash to. **Fix:** loosened `is_whiteish`'s `v`
threshold from 160 to 150. Re-checked the synthetic ground-truth scene
(still 9/9, same labels, no new false "white" reads) and the full batch
(no regressions; `photo_06` now gets a correct 1 cue ball).

### Ball detection bug #4: cue ball wedged against the close rail

Found after the user pointed out directly that `photo_10`'s cue ball is
against the close (near-camera) rail — looked for it there and found it
at (625, 910), confirmed by cropping and viewing that exact patch: a pale
blue/wood-tinted ball with a smooth tint gradient, strongest near its
contact point with the rail (not a distinct colored patch). Two separate
things were blocking its classification as "cue":

1. **Its one directionally-reflective sample tripped the stripe-ball
   `is_vivid_color` guard from bug #2 above.** The sample facing the rail
   read s=245.6 — *more* saturated than the genuine stripe ball's colored
   patch (s=235.6) that originally justified that guard, so a single
   global saturation threshold cannot tell "near-rail reflection" and
   "genuine stripe color" apart by looking at only one sample point.
   **Fix:** expanded sampling from 3 points (center/above/below) to 5
   (added left/right), and now require at least 2 of the 4 off-center
   points to read vivid before disqualifying a ball from "cue" — not just
   1. The geometric reasoning: a genuine stripe ball's colored half covers
   roughly half its visible surface, so for any band orientation at least
   2 of these 4 points (90 degrees apart) land on the colored side; a
   near-rail reflection is a localized bright spot facing the rail and
   does not also appear 90+ degrees away on the opposite side.
2. **Its center sample's saturation (s=63.1) missed the `is_whiteish`
   cutoff (s<60) by about 3 units** — an overall faint tint from being
   pressed into the corner, not a reflection patch — while 2 of its 4
   off-center points (the sides facing away from the rail) read
   comfortably white. **Fix:** loosened `is_whiteish`'s saturation
   threshold from 60 to 70, the same kind of near-miss as bug #3's `v`
   threshold fix above, just on the other HSV channel.

**Verified:** synthetic ground-truth scene unaffected (still 9/9, same
labels — the 5-point sampling and 2-of-4 vivid rule don't change any
already-correct classification there). Re-checked `photo_11`'s stripe
ball is still correctly kept out of the cue slot (the 2-of-4 rule, not
the loosened threshold, is what protects it). `photo_10` now gets a
correct, single cue ball, confirmed three ways: overlaying the detection
on the photo by eye, running the full batch (every one of the 10 photos
now finds exactly 1 cue ball), and an actual HTTP request to the running
Flask app, which now returns a real offensive recommendation for
`photo_10` (pot the solid at (2413,523) into TR, cut angle 17.4°) instead
of "no cue ball found."

**Still open, not fixed:** `photo_10` continues to have several
false-positive circles detected on the wall/a person's clothing above the
back rail (visible in the overlay, outside the real table). These don't
currently cause a wrong recommendation (they're all classified
"uncertain" via ambiguous white/black reads and never selected as cue/8),
but they're a sign the play-area mask for this photo's specific corner
geometry extends past the real felt — a table-boundary-accuracy issue,
a different pipeline stage from what's described above, not yet
root-caused.

### Defensive-shot fallback

New: `opposite_group()` in `rules.py`, `generate_defensive_shot()` in
`recommend.py`, and `generate_recommendation()` now calls it when no
offensive (pocket-aimed, makeable, unobstructed) candidate exists.

**The heuristic:** contact with a legal target ball is mandatory in
8-ball even on a safety, so for every legal target the cue ball can
reach (straight-line, unobstructed), and for each of the 6 estimated
pockets used only as a discrete *aim-direction proxy* (not a claim the
object ball is being aimed to pot), it projects the cue ball's
post-contact resting spot using the existing tangent/90-degree-rule
projection (`tangent_landing_spot`), then scores the *opponent's* best
next shot from that landing spot (their legal targets via
`opposite_group()`, reusing `difficulty_score`). The shot that leaves the
opponent's best option as hard as possible is the recommendation.

**Honestly-scoped limitations (documented in `recommend.py`'s module
docstring too):** no rail-cushion, spin, or snookering model; only 6
discrete aim directions are sampled, not a continuous angle; it doesn't
check whether the object ball might accidentally get pocketed by the
safety contact itself; and the tangent-rule projection can place the
projected landing spot outside the table's rails entirely (seen directly
in testing below) since nothing clips it to the play area — same
approximation already used for the offensive path's payoff score,
not a new one introduced here.

**Validated two ways:**
1. **Hand-built synthetic scenario**, run in isolation: cue and target
   ball placed close together (clear, trivial contact), with a blocker
   ball placed on the straight line from the target to *every one* of
   the 6 pockets (forcing every offensive candidate to be blocked,
   confirmed the offensive path legitimately returns no candidates).
   `generate_recommendation()` correctly fell through to
   `shot_type: "defensive"`. Independently recomputed, by hand, the
   opponent's best-next-shot difficulty for all 6 candidate aim
   directions (TL/TR/BR/BL/LEFT_SIDE/RIGHT_SIDE) and confirmed the one
   the function picked (`BL`, opponent difficulty 0.4421) is in fact the
   maximum of the 6 — the function is choosing correctly, not just
   returning *a* shot.
2. **Real photo**: running the full batch (see table below) turned up a
   genuine real-photo case — `photo_01`, group `solids` — where the
   offensive search finds nothing and the defensive fallback fires,
   verified via an actual HTTP request to the running Flask app
   (`/analyze`), not just the underlying Python functions.

`app.py`'s template was updated to render the defensive shot's distinct
field set (`aim_direction_pocket`, `projected_cue_landing`,
`opponent_best_next_difficulty`) instead of erroring or showing blank
offensive-only fields, and to label which kind of shot is being shown.
Both the offensive and defensive render paths were checked via real
HTTP requests to the running app (`photo_11`/open → offensive renders
correctly; `photo_01`/solids → defensive renders correctly).

### Full regression after all of the above, combined

Synthetic ground-truth test: still 9/9 balls matched, symmetry 0.968
PASS — no regression from any of this round's changes.

Full real-photo batch (10 photos, all 3 group assignments), `src/run_batch.py`:

| photo | detection | open | solids | stripes |
|---|---|---|---|---|
| photo_01 | table ok (iso=111), 6 balls, cue=1, eight=1 | offensive | **defensive** | offensive |
| photo_02 | table ok, 9 balls, cue=1, eight=1 | offensive | none | none |
| photo_03 | table ok, 18 balls, cue=1, eight=1 | offensive | offensive | offensive |
| photo_05 | table ok, 5 balls, cue=1, eight=0 | offensive | offensive | none |
| photo_06 | table ok (iso=31), 4 balls, cue=1, eight=0 | offensive | offensive | none |
| photo_07 | table ok (iso=31), 8 balls, cue=1, eight=0 | offensive | offensive | none |
| photo_09 | table ok (iso=31), 11 balls, cue=1, eight=0 | offensive | offensive | none |
| photo_10 | table ok, 11 balls, cue=1, eight=1 | offensive | offensive | none |
| photo_11 | table ok, 10 balls, cue=1, eight=1 | offensive | offensive | none |
| photo_12 | table ok, 8 balls, cue=1, eight=0 | offensive | offensive | none |

Honest reading of this table: `photo_01`/solids is the one real-photo
case exercising the new defensive path. Every photo now finds exactly
1 cue ball (`photo_10`'s bug #4 above fixed the one remaining gap from
earlier in this milestone). The "none" results (mostly on `stripes`) are
plausibly correct, not bugs — several photos only have 0-1 detected
stripe balls, or that single stripe ball is genuinely unreachable
without passing through another ball first; this hasn't been
individually re-verified photo-by-photo this round, consistent with the
Milestone 4b caveat that a "none" result can mean either "correctly no
shot" or "a ball Hough missed," and the system can't yet tell those apart
from the output alone. (`photo_03`/stripes changed from "none" to
"offensive" between the two batch runs in this milestone, purely as a
side effect of the 5-point/2-of-4-vivid sampling change — not
independently re-verified by eye, flagged here rather than silently
folded in.)

## Milestone 4e — fixed `photo_10`'s table boundary (direct instruction), found and fixed two more silent table-boundary bugs, found two more NOT fixed

Direct instruction this round: "try to fix photo 10." The user pointed
out a specific, useful fact — its cue ball is against the close (near-
camera) rail — which located the ball in question and led to a deeper
investigation than ball classification alone.

### Root cause: a wrong quad that still "succeeds"

`photo_10`'s cue ball turned out to be correctly Hough-detected but
unreachable by any classification fix, because the *table detection
itself* was wrong for this photo — confirmed by overlaying the detected
quad on the photo: its top-left corner landed on the brick wall and a
blue curtain above the person standing at the table, not on the table's
real back-left corner. This is a worse variant of the Milestone 4c bug:
there, a bad fit *failed outright* (no 4-point polygon found) and fell
through to the existing erosion-isolation fallback. Here, `approxPolyDP`
still "succeeded" — it just fit a technically-valid quad across empty,
non-felt space to reach a same-colored background region (a dim blue
neon light and shadowed brick, scattered specks that the mask's
`MORPH_CLOSE` step bridged together with the table into one blob).
Because `corners is not None`, the existing fallback never even got a
chance to run.

**Fix #1 — shape-fidelity check (`_quad_fidelity_ratio`):** a correct
quad fit should enclose about as much area as the blob it was fit to
(always slightly less, since straight edges can't trace a rounded real
silhouette exactly). Measured directly across every photo in the batch:
a correct fit's ratio falls in 0.80-0.93; `photo_10`'s wrong fit measured
1.206. Any quad failing this check is now treated exactly like an
outright `approxPolyDP` failure, falling through to the existing
isolation retry.

**Fix #2 — a second mask variant without the `MORPH_CLOSE` step:**
re-running the escalating erosion-isolation retry (already built in
Milestone 4c) on `photo_10` never fully separated the table from the
scattered background specks even at the largest tried kernel size (171px)
— its corners kept drifting slowly rather than stabilizing, confirmed by
tracking the ordered top-left corner across every size in the escalation
(it moved by 32-250px between several consecutive sizes before the loop
ran out). Root-caused directly: the `MORPH_CLOSE` step (meant to merge
small internal gaps like ball shadows) was what bridged the scattered
background specks into one connected blob with the table in the first
place. Dropping it for a second candidate mask produces a clean,
correctly-separated table region with no erosion needed at all —
confirmed by overlay. This is now tried as a second candidate, before the
(more expensive, and here insufficient) erosion-isolation retry.

**A stability-across-sizes check was also added** to the existing
erosion-isolation retry for cases where it's still needed: at several
intermediate erosion sizes on `photo_10`'s original mask, a technically-
valid, fidelity-passing quad was found whose corners were nevertheless
still clearly wrong (still near the wall), because the table and
background hadn't fully separated yet — they'd just separated enough to
coincidentally pass one area check. Requiring two *consecutive* escalating
sizes to agree (within a small pixel tolerance) before accepting, rather
than accepting the first technically-passing one, catches this.

**Verified:** `photo_10`'s quad now correctly traces the real table
boundary (confirmed by overlay), and the real cue ball at (625, 910) is
found with all its balls correctly classified. An HTTP request to the
running Flask app now returns a real recommendation for `photo_10`
instead of a wrong/empty one.

### Two more pre-existing silent failures, found by the same fix (not asked for, but real)

While validating the above by visually re-checking every photo's table
quad (not just trusting `quad_found: true`), two more real photos turned
out to have had the exact same class of bug all along, just never caught
because nobody had visually overlaid their quads before:

- **`photo_05`** had a quad reaching up into the wall/curtain behind the
  player, same pattern as `photo_10` — now resolved cleanly by the
  no-closing mask variant (fix #2 above), confirmed by overlay.
- **`photo_07`** had a different failure mode entirely: its 4 raw corner
  points were individually fine, but `order_corners()` assigned them in
  the wrong sequence (a near-tie in which two corners count as "top" on
  a very obliquely-angled photo), producing a self-crossing ("bowtie")
  quad when drawn/used downstream. Confirmed by overlay before the fix
  (a triangle-like shape slicing across the table) and after (a clean
  trapezoid). **Fix #3 — convexity check:** a real pool table, viewed from
  any reasonable angle, always projects to a convex quadrilateral, so
  `_quad_is_plausible()` now also rejects any ordered quad that fails
  `cv2.isContourConvex`. This check was necessary in addition to the
  fidelity-ratio check, not instead of it — `photo_07`'s bad quad had a
  perfectly normal area ratio (0.871) and would have passed ratio-only
  validation.

Neither of these was asked for; they were found through the same due-
diligence visual check used to confirm the `photo_10` fix, and are
reported here rather than silently folded in as if they were always
working.

### Two more issues found, NOT fixed this round — flagged, not hidden

The same visual audit surfaced two more problems that remain open:

1. **`photo_02`'s top-right corner is off by roughly 150-200px**, landing
   near a person's leg/clothing rather than the real corner pocket
   (confirmed by direct crop comparison). This quad passes both the
   fidelity-ratio and convexity checks — it's a *plausible-looking*
   quad, just not quite the right one, which is a harder case than
   either check above was built to catch. This is a pre-existing bug
   (unrelated to any change made this round or in prior milestones) that
   was simply never visually caught before now.
2. **A real ball can fall just outside the ball-detection play-area
   mask** if it rests very close to the near rail: on `photo_06`, with
   its now-corrected table quad, the black 8-ball's circle center
   measured about 3-7px below the inset play-area polygon's bottom edge
   and got silently excluded by the `if mask[cy, cx] == 0: continue`
   check in `detect_balls.py` — confirmed directly by checking Hough's
   raw (pre-filter) circle list, which *did* find the 8-ball; it was the
   mask check that dropped it. This is a tight-margin edge case of the
   existing `inset_polygon` design, not a new bug introduced by this
   round's table-detection changes, but it does mean `photo_06` now
   finds fewer balls (2, down from 4) than before this round's
   corrected-but-tighter quad.

Both are reported here rather than chased further this round, since
fixing them properly is a different-shaped problem from what was asked
("fix photo 10") and risks further expanding scope without the same
confidence-building visual verification already applied above.

### Full regression after all of the above, combined

Synthetic ground-truth test: still 9/9 balls matched, symmetry 0.968
PASS — no regression.

Every one of the 9 previously-already-correct real photos' table quads
was re-checked by eye after this round's changes (not just re-run):
`photo_01`, `03`, `06`, `07`, `09`, `10`, `11`, `12` all confirmed visually
correct; `photo_02` confirmed to have a pre-existing wrong corner (see
above, not fixed). `photo_01` now resolves via the erosion-isolation path
flagged `isolation_unstable: true` (its corners never cleanly stabilized
across two consecutive escalating sizes even though the result looks
visually fine) — surfaced honestly via the new field rather than
silently treated as a confident fit.

### Ball-notch bug: the contour dips around balls sitting near the rail (found from a user screenshot)

The user looked directly at `photo_01`'s debug overlay (`boundary_debug.png`)
and pointed out that the green contour line "goes around some balls
instead of the table" along the back rail. Confirmed by cropping that
exact region: a ball sitting on the felt right at the back rail excludes
its own pixels from the blue mask, carving a visible notch into the
contour precisely at the rail, for every ball close enough to the back
rail to touch it. A real table's silhouette, ignoring such notches, is
always convex (the same reasoning already used for the convexity check
above), so the fix fits the contour's **convex hull** instead of the raw
notched contour.

**This could not simply be built into `_find_quad()` itself** — tried
first, and directly confirmed to be a regression: `_find_quad()`'s raw-
contour concavity is exactly the signal the no-closing/erosion-isolation
fallbacks (Milestones 4c/4e) rely on to detect a table fused with
background. Hull erases that concavity along with the ball-notches, so a
fused mask "succeeds" directly with a wrong quad spanning both the table
and the background, skipping the fallbacks entirely — reconfirmed by
overlay on `photo_01` and `photo_10` both regressing to their pre-fix
wrong quads when hull was applied at this stage.

**Fix:** a new `_refit_with_hull()` step runs only *after*
`detect_table()`'s existing mask/variant/erosion-level decision has
already settled on the correct region (so the fallbacks' detection
signal is untouched) — it re-fits a quad to that SAME chosen contour's
convex hull, keeping the hull version only if it still passes
`_quad_is_plausible()` (never makes a correct quad worse). The fidelity-
ratio floor was loosened slightly (0.70 → 0.65) after measuring the hull
refit of `photo_01`'s already-correct quad at 0.699 — essentially
unchanged from the raw fit (0.725), just needing a little more margin.
The debug overlay now always draws the hull (purely cosmetic, independent
of whether the corner refit above was accepted), which is what directly
fixes the visual artifact the user pointed at.

**Verified:** synthetic ground-truth test unaffected (9/9, symmetry PASS).
Every photo's quad re-confirmed by eye to use the identical corner
positions as before this fix (`photo_01` through `photo_12`, including a
direct before/after crop of `photo_01`'s back rail showing the notches
gone) — this fix is additive/cosmetic-plus-precision, not a behavior
change to which mask or variant gets chosen. Full real-photo batch
(table + balls + recommendations, all 3 group assignments) re-run and
confirmed identical to the pre-this-fix results. Confirmed via an actual
HTTP request to the running Flask app on `photo_01`.

## Milestone 4f — batch cleanup + 4 more table-boundary/ball-tracking bugs found and fixed from direct per-photo feedback

The synthetic test image/ground truth (`test_images/synthetic_midpoint.jpg` +
its JSON) and three real photos (`photo_02`, `photo_07`, `photo_10`) were
deleted per direct instruction, leaving 7 photos in `test_images/batch12/`
(`01`, `03`, `05`, `06`, `09`, `11`, `12`). **This removes the synthetic
regression anchor** — `compare_ground_truth.py` and `synth_photo.py` are now
orphaned (nothing left to run them against). From this point on, validation
relies solely on the real-photo batch script, direct visual overlay checks,
and actual HTTP requests to the running Flask app.

The user then supplied a specific, itemized list of remaining problems
across the batch. Each was independently root-caused by direct pixel/mask
inspection, not guessed:

### Bug #1: `photo_01`'s back-left corner landed mid-rail, nowhere near a pocket

Already using the erosion-isolation fallback (`isolation_unstable: true`),
but the fallback's "give up and use the last-tried erosion size" behavior
was picking the **most aggressively eroded** candidate (171px kernel) when
no two consecutive sizes agreed — confirmed by printing every erosion
size's candidate quad directly: sizes 111/131/151 each independently landed
all 4 corners on the real pockets (confirmed by overlay), they just never
agreed with each other tightly enough (the TR corner kept drifting a further
~150-190px between them) to pass the two-consecutive-sizes stability check,
while size 171 — the one actually used — was the one visibly wrong corner,
floating in the middle of the back rail. **Fix:** when no stable pair is
found, fall back to the **first** (least-eroded, least shape-distorted)
plausible candidate instead of the last one. More erosion always means
more shape distortion, so the least-eroded guess is the better default
when nothing stabilizes. Verified by overlay: all 4 corners now land on
the real pockets.

### Bug #2: `photo_03`'s back-left corner landed on a barstool

The closed-mask variant (`close2_direct`) produced a technically-plausible
quad (fidelity ratio 0.926, convex) that was still visually wrong: `MORPH_
CLOSE`'s 15x15 kernel bridged the table felt to a sliver of blue wall
visible through the gap between two barstool legs — too thin a gap for the
existing fidelity/convexity checks to catch. The no-closing variant
(`noclose_direct`), confirmed by direct mask inspection, never bridges that
gap in the first place and produces the visually-correct quad — but the
pipeline tries `close2_direct` first and stops as soon as one variant
passes, so it never got a chance.

**Fix:** both variants are now always computed, and when **both**
independently pass `_quad_is_plausible`, the one with the smaller fitted
quad area is preferred — closing can only ever add pixels relative to not
closing, so a correct candidate with a smaller resulting area is less
likely to have bridged into extra background. Re-checked against every
other photo where both variants happen to pass (`photo_11`, `photo_12`,
the only two others): the preference doesn't change their already-correct
result (areas differ by only a few percent, same pockets by eye either way).

This also surfaced a second, narrower issue on `photo_03`: the "15" ball,
resting right against the bottom cushion, was missing from ball detection
entirely. Root-caused in two layers: Hough's circle vote for it fell just
under the global `param2=28` threshold (found directly — the identical
circle, Hough'd on an isolated crop of just that ball, cleared `param2=28`
easily; the busier full-image accumulator diluted the peak slightly), and
even once found, its fitted center landed a few pixels past the 3.5%-inset
play-area boundary used for ball acceptance (a ball resting flush against
a cushion can have its true center only a few px inside the real table
edge, which the existing inset margin didn't leave room for).

**Fix:** `param2` lowered from 28 to 26 (recovers it, and other previously-
missed balls below, with no new false-positive circle on bare felt/rail
across the batch — checked by diffing exactly which circles are "new" at
the lower threshold on every photo and visually confirming each one lands
on a real ball). Ball acceptance now uses a separate, much lighter 1%
inset boundary (`accept_area`) than the 3.5% inset still used to build the
Hough search mask (`play_area`) — loosening the search mask itself was
tried first and confirmed to re-admit rail/cushion texture as false
circles, so the two are now deliberately different.

### Bug #3/#4: `photo_06`'s 1-ball/8-ball and `photo_09`'s missing balls

Both turned out to be instances of the same two fixes above (the lowered
`param2` and the separate acceptance inset) rather than new, distinct bugs
— re-confirmed by overlay that `photo_06` now finds all 3 visible balls
(cue, 8-ball, one solid) and `photo_09` finds all 14 visible balls, with
the table quad on both already landing correctly on every pocket.

### Bug #5: `photo_11` — ball count improved, but not fully resolved

The `param2`/acceptance-inset fixes above raised this photo's ball count
from 10 to 11. The specific "10-ball" the user flagged as missing was not
conclusively found in the corrected results: a dense cluster of 3
physically-touching balls near the top rail (confirmed by crop: a "9", a
"4", and a "12", touching each other) causes genuine ball-vs-ball
classification confusion — one circle in that cluster got labeled a
plain color by hue alone, and the true cue ball elsewhere on the table lost
the "cue" tiebreak to a misclassified stripe ball's white band, getting
demoted to "uncertain" instead. **Not fixed this round:** these are
mis-classifications on touching/overlapping balls, a different-shaped
problem (needs separating touching circles, not just lowering a vote
threshold) from anything addressed above, flagged honestly rather than
chased into a larger rewrite of `classify_color()`/Hough's role here.

### Bug #6: `photo_12` — 2 balls still not tracked, root-caused but NOT fixed

Visually counted 11 balls on the table; only 8-9 are detected. Root cause
confirmed directly: two separate pairs of balls are touching/overlapping
in the photo (a red+black pair, and a white+yellow pair), and
`cv2.HoughCircles` collapses each touching pair into a single detected
circle regardless of `param2` (tested all the way down to `param2=12` on
an isolated crop of the touching pair — still only ever found one circle,
just at a slightly different position/radius each time). This is a
structural limitation of circle-only Hough detection on touching objects,
not a threshold issue, and genuinely separating touching balls (e.g. via
contour-concavity/watershed splitting) is a different-shaped problem from
this round's fixes. Flagged here rather than silently left as "2 fewer
balls than expected" with no explanation.

### `photo_05`'s top-left corner — root-caused, NOT fixed

A bright, bluish sliver of wall paint, visible through a gap between a
dark curtain and the brick wall, reads within the felt's HSV range at
several points (confirmed by direct pixel sampling: V ranging 61-154 at
points along the sliver, overlapping the same V range real shadowed felt
can read elsewhere in this batch) and stays connected to the table felt
in **both** the closed and no-closing masks (it's a genuine, not a
closing-introduced, connection) — so neither the Bug #2 fix above nor the
existing erosion-isolation fallback resolves it: isolation does pull the
top-left corner closer to the real pocket at some erosion sizes, but at
the cost of a *newly*-wrong top-right corner, and the "prefer smaller
quad area" tactic from Bug #2 picks the direct (wrong-TL) candidate here,
not the isolated one, since it happens to have the smaller area despite
being the wrong fit. No threshold or selection-rule change tried so far
fixes this without a plausible risk of breaking something else in the
batch. Left open and flagged rather than forcing a fragile, narrow patch.

### Full regression after all of the above, combined

Full real-photo batch (table + balls + recommendations, all 3 group
assignments) re-run after every individual fix above, not just once at the
end. Every table quad in the 7-photo batch re-checked by eye via overlay:
`photo_01`, `03`, `06`, `09`, `11`, `12` all land correctly on every
pocket; `photo_05`'s top-left corner is confirmed still wrong (see above).
Ball counts across the batch: `01` 6→7, `03` 16→18, `05` 16→19, `06` 2→3,
`09` 12→14, `11` 10→11, `12` unchanged at 8. Confirmed via an actual HTTP
request to the running Flask app on `photo_01`. The synthetic ground-truth
test can no longer be run (its source files were deleted this round, per
direct instruction) — this tradeoff is noted here rather than silently
dropped from the validation story.

## Milestone 5 — manual ball correction in the web UI

Per direct instruction: the detector will never be perfect on every real
photo (Milestone 4f above documents several still-open cases), so the app
now lets a person fix its ball list by hand instead of being stuck with
whatever Hough/`classify_color()` found.

The "Detected balls" card on the results page now shows the **original
photo** (not just the annotated debug image) with a small red &times;
marker drawn over every detected ball, positioned from its `(x, y)` as a
percentage of the image's natural size (so it stays correctly placed
however the browser scales the image down to fit). Three things are now
possible directly from the page, each posting to a new `/edit_balls/
<run_id>` route and immediately re-rendering with the ball list and the
recommendation both recomputed:

- **Remove a ball** — click the &times; on its marker.
- **Relabel a ball** — the table below the photo has a kind (cue / 8-ball
  / solid / stripe / uncertain) dropdown and a free-text label per row,
  with a "Save" button.
- **Add a ball** — click anywhere on the photo; a small form appears
  pre-filled with the clicked `(x, y)` (still editable), where you pick a
  kind/label and radius before submitting.

Implementation notes:

- Every ball gets a stable `id`, assigned once at detection time and never
  reused or reassigned by list position — needed because removing a ball
  from the middle of the list must not make a later edit silently target
  the wrong ball once indices shift.
- A manual edit sets `wb_confidence` to 99 (the detector's own scale tops
  out around 3), so a hand-corrected cue/8-ball always wins the existing
  `_dedupe_cue_and_eight` tiebreak in `detect_balls.py` if a second
  candidate for that slot shows up later. The same "at most one cue ball,
  at most one 8-ball" rule is also enforced directly in `/edit_balls`
  itself, in case two separate manual edits both claim the same slot.
- All run state (table corners, the editable ball list with ids, group,
  recommendation) is persisted in `summary.json` per run, so edits don't
  need to re-run table/ball detection — only `generate_recommendation()`
  reruns, on the person's corrected ball list.
- The original uploaded photo is now saved as `source.<ext>` inside the
  run's own result directory (previously it only lived in a shared
  `app_uploads/` folder named by filename) and served via a new
  `/photo_file/<run_id>` route, so the editor always has the exact image
  the detector ran on to overlay markers onto.

**Not covered by this milestone:** there's no "undo" — removing or
relabeling a ball is immediate and not reversible from the UI (reloading
`/analyze` with the same photo starts over from the detector's own
output). Dragging an existing marker to reposition it isn't supported
either; correcting a ball's position means removing it and adding it
again at the right spot.

## Milestone 6 — shot drawn directly on the photo (arrow + pocket)

Per direct instruction: the recommendation card previously only gave
pixel coordinates and a pocket NAME ("TL") in text, which meant actually
visualizing the shot meant mentally mapping numbers back onto the photo.
New `src/shot_overlay.py` draws it directly instead, as its own small,
separate rendering step (alongside the existing table-boundary and
ball-detection debug drawers, not merged into either):

- **Orange arrow**: cue ball &rarr; target ball (the part actually aimed
  and struck -- same for both shot types).
- **Magenta arrow + circle**, offensive shots: target ball &rarr; the
  chosen pocket, labeled with its name (e.g. "TR pocket").
- **Magenta arrow**, defensive shots: target ball &rarr; the pocket
  direction it's aimed toward (labeled "aimed toward <name>", distinct
  wording from the offensive case since a safety shot isn't trying to
  pot it -- see `recommend.py`'s existing scope note on that
  approximation).
- **Green arrow + circle**, defensive shots only: cue ball &rarr; its
  projected landing spot after contact (`projected_cue_landing`, already
  computed by the existing defensive-shot heuristic, just not drawn
  anywhere before now).

This image is generated fresh on every `/analyze` AND every `/edit_balls`
request (same recompute path as the recommendation itself), so adding,
removing, or relabeling a ball and changing the resulting shot
immediately redraws the arrow on the corrected photo too, not just the
text description. The result page's `<img>` tag includes a `?v=<version>`
query string (an integer bumped on every edit, stored per run) purely to
stop the browser from caching the previous shot's overlay under the same
filename.

One small plumbing change this needed: `generate_defensive_shot()` in
`recommend.py` now also returns `aim_pocket_pos` (the actual pixel
position of the pocket a defensive shot is aimed toward) -- previously it
only returned the pocket's NAME (`aim_direction_pocket`), which was
enough for the text description but not for drawing an arrow to it.

**Verified:** ran a real offensive-shot photo (`photo_06`) through an
actual HTTP request to the running Flask app and visually confirmed the
orange and magenta arrows land on the correct target ball and pocket by
eye. Also confirmed via `/edit_balls` that manually marking a different
ball as the cue ball immediately redraws the overlay from the new cue
position and target, not the old one (`photo_11`). The defensive-shot
drawing branch (green landing-spot arrow included) was verified directly
against `draw_shot_overlay()` with a representative defensive shot dict,
rather than by maneuvering a real photo's balls into triggering the
defensive fallback through the full pipeline -- same visual result either
way, since the drawing function only reads the shot dict's fields, not
which code path produced them, but worth being explicit that this
specific check was at the drawing-function level, not a full end-to-end
HTTP request for that branch.

## Next steps
1. **Done:** a real photo demonstrating a positive, non-null, hand-verified
   recommendation now exists (Milestones 4b/4c), and the defensive-shot
   fallback has both a hand-verified synthetic validation and one
   real-photo case exercising it (Milestone 4d).
2. **Done:** table detection failing outright (no quad found) on 4 of 12
   real photos — root-caused (table fused with a same-colored background
   blob) and fixed with an erosion-based isolation fallback (Milestone 4c).
3. **Done:** `photo_04` (the one photo whose largest-contour bug was a
   genuinely larger background region, not a fusable one) removed from the
   batch per direct instruction (Milestone 4d), rather than fixed.
4. **Done:** ball detection coverage on `photo_06`/`12`/`10` — root-caused
   to `minRadius` excluding genuinely smaller, farther-away balls, fixed,
   and the cue-ball misclassification bugs this surfaced (a stripe ball
   misread as cue on `photo_11`, a shadowed cue ball on `photo_06`, and a
   rail-wedged cue ball on `photo_10`) also fixed (Milestone 4d). Every
   photo in the batch now finds exactly 1 cue ball.
5. **Done:** `photo_10`'s table boundary was wrong (quad reaching into the
   wall/curtain above the player), fixed via a shape-fidelity check, a
   no-closing mask variant, and a stability-across-sizes check on the
   erosion retry; this also surfaced and fixed the same bug on `photo_05`
   and a related bowtie/non-convex-quad bug on `photo_07` (Milestone 4e).
6. The new top gaps, both found but NOT fixed this round (Milestone 4e):
   `photo_02`'s top-right corner is off by ~150-200px (lands near a
   person's leg, not the real pocket) — passes both current validity
   checks, so needs a different kind of check to catch; and a ball
   resting very close to the near rail can fall just outside the
   ball-detection play-area mask and get silently dropped (seen on
   `photo_06` once its table quad was corrected).
7. Make ball detection resilient to a MISSED ball, not just a
   misclassified one (Milestone 4b's honest caveat): at minimum, surface
   in the UI how many balls were expected vs. found, or flag low-confidence
   results, so a user isn't shown a confident recommendation that silently
   ignores a ball Hough missed.
8. Make the obstruction clearance radius per-ball (use each ball's own
   detected `r`) instead of one fixed constant, for photos where balls
   vary more in apparent size across the table.
9. Fix the corner-pocket-bite bias in corner detection (line-fitting
   approach suggested in Milestone 2), which would make the `pockets.py`
   corner-pocket approximation more accurate.
10. Tune Hough circle parameters and add pocket-position exclusion to cut
    the false positives seen in Milestone 1.
11. Replace the pixel-space pocket/distance geometry with a proper
    top-down (bird's-eye) perspective transform of the table before
    scoring — real-world distances and angles are currently measured in
    a perspective-distorted image, which is a bigger source of inaccuracy
    than anything above once the table isn't viewed close to straight-on.
12. Clip the defensive shot's projected cue-ball landing spot to the
    table's play area (it can currently land outside the rails, an
    honestly-documented limitation of the tangent-rule approximation
    shared with the offensive path's payoff score — see Milestone 4d).
13. Give `photo_02`'s top-right corner and `photo_06`'s near-rail ball
    exclusion their own root-cause passes (Milestone 4e, not yet fixed).
