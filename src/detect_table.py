"""
CueMentor prototype — Stage 1: Table boundary detection.

Goal: given a raw phone photo (possibly showing multiple pool tables),
find the quadrilateral boundary of the ONE table the player is standing
at (the nearest / largest one in frame), not just any blue region.

Approach:
  1. Convert to HSV, threshold on the felt's blue hue to get a binary mask.
  2. Find all external contours in the mask.
  3. Keep the largest-area contour (the nearest table dominates the frame
     when the player follows the capture instructions; this photo doesn't,
     so this is also a test of how well "largest contour" holds up).
  4. Approximate that contour as a quadrilateral (cv2.approxPolyDP).
  4b. (Milestone 4c) If step 4 fails, it's often because the largest
      contour is the table FUSED with a same-colored background blob
      (another table, a bright shirt, a sign) touching it with no gap
      pixel between them in the 2D image -- confirmed directly on 3 real
      photos. Erode with an escalating kernel size until the two separate
      into different connected components, keep only the larger one
      (the table), re-dilate it back toward its original size, and retry
      step 4 on that isolated mask. See _isolate_largest_component().
  4c. (Milestone 4e) Step 4 can also "succeed" on a fused blob -- produce
      a technically-valid 4-point polygon that is still WRONG, cutting
      across empty (non-felt) space to reach a background region, rather
      than failing outright the way the Milestone 4c cases did. Confirmed
      directly on a real photo (photo_10): the table felt was fused with
      a blue curtain near the top-left of the frame, and approxPolyDP
      happily fit a quad across both, landing its top-left corner on the
      wall/curtain instead of the table's real back-left corner. Caught
      with a shape-fidelity check (see _quad_fidelity_ratio()): a quad
      fit to an irregular, fused blob encloses noticeably MORE area than
      the blob's actual (concave, notched) pixel area, since the straight
      quad edges cut across the missing/concave parts. A real table's
      silhouette is already close to a clean quadrilateral, so a correct
      fit's polygon area is always slightly LESS than its contour area
      (confirmed across every other real photo in this project's test
      batch: ratio 0.80-0.93). The one fused-blob case measured 1.206 --
      unambiguously on the other side. When this check fails, the result
      is treated the same as an outright approxPolyDP failure and falls
      through to step 4b's isolation retry, which was already built for
      exactly this "fused with background" scenario and did not need any
      changes itself.
  5. Order the 4 corners (top-left, top-right, bottom-right, bottom-left)
     using sum/diff heuristics.
  6. Compute a symmetry score: compare left-corner-to-center distance vs
     right-corner-to-center distance (FR-06 / NFR-16), both at the near
     (bottom) rail and far (top) rail.

Output: an annotated debug image + the ordered corner points + symmetry
score, printed and saved so results can be visually checked.
"""
import cv2
import numpy as np
import json
import sys
import os


def order_corners(pts):
    """
    Order 4 points as top-left, top-right, bottom-right, bottom-left.

    NOTE: the original version of this used a sum/diff heuristic
    (argmin/argmax of x+y and y-x), which is standard for document-scanning
    use cases where the rectangle is roughly axis-aligned. It silently
    mislabeled corners on a real test photo: a wide, flat trapezoid (camera
    near table height, looking down/across the table -- exactly our actual
    capture geometry) made two genuinely different corners both score as
    the extreme of the y-x diff, so TR and BR (and separately TL and BL)
    collapsed onto the same point. That fed a degenerate quad downstream
    and crashed symmetry_score() with a division by zero.

    Fixed approach, suited to our actual geometry (camera always upright,
    aimed across or down the table -- never upside-down or sideways):
    split the 4 points into the two with the smallest y (top/far rail)
    and the two with the largest y (bottom/near rail), then order each
    pair left-to-right by x.
    """
    pts = np.array(pts, dtype=np.float32)
    by_y = pts[np.argsort(pts[:, 1])]
    top_two = by_y[:2]
    bottom_two = by_y[2:]
    tl, tr = top_two[np.argsort(top_two[:, 0])]
    bl, br = bottom_two[np.argsort(bottom_two[:, 0])]
    return np.array([tl, tr, br, bl], dtype=np.float32)


def symmetry_score(corners, image_width):
    """
    corners: ordered [tl, tr, br, bl]

    NOTE: an earlier version of this function compared each rail corner's
    distance to the midpoint of that SAME two-point rail — which is always
    exactly equal by definition (1.0) regardless of how skewed the shot is.
    That was a no-op, not a check. Fixed below.

    A midpoint-of-rail capture (FR-04) should produce a trapezoid where:
      1. The two side "legs" (TL-BL on the left, TR-BR on the right) are
         close to equal in length — both sides recede from the camera at
         the same rate.
      2. The near (bottom) rail's horizontal midpoint sits close to the
         horizontal center of the photo — the camera was centered on the
         rail, not off to one side.
    Both degrade in a photo taken from a corner instead of a midpoint,
    which is the known issue with the current test photo.
    """
    tl, tr, br, bl = corners

    leg_left_len = float(np.linalg.norm(tl - bl))
    leg_right_len = float(np.linalg.norm(tr - br))

    # Guard against a degenerate quad (one or both "legs" collapsed to ~0
    # length). This happened on a real test photo where approxPolyDP fit a
    # bad 4-point polygon and crashed this function with a ZeroDivisionError
    # -- a hard crash here is exactly the kind of thing NFR-07 (graceful
    # degradation) says shouldn't happen. Treat it as a failed/degenerate
    # detection instead of raising.
    if leg_left_len < 1.0 or leg_right_len < 1.0:
        return {
            "leg_left_len": leg_left_len,
            "leg_right_len": leg_right_len,
            "leg_ratio": 0.0,
            "degenerate": True,
            "overall": 0.0,
        }

    leg_ratio = min(leg_left_len, leg_right_len) / max(leg_left_len, leg_right_len)

    bottom_mid_x = float((bl[0] + br[0]) / 2)
    center_offset_frac = abs(bottom_mid_x - image_width / 2) / image_width

    # 1.0 = perfectly symmetric/centered, lower = more off-center.
    # Centering penalty is scaled so a quarter-frame offset roughly halves it.
    centering_score = max(0.0, 1.0 - 2.0 * center_offset_frac)

    overall = (leg_ratio + centering_score) / 2

    return {
        "leg_left_len": leg_left_len,
        "leg_right_len": leg_right_len,
        "leg_ratio": float(leg_ratio),
        "bottom_mid_x": bottom_mid_x,
        "center_offset_frac": float(center_offset_frac),
        "centering_score": float(centering_score),
        "overall": float(overall),
    }


# Epsilon fractions tried when fitting a 4-point polygon to the largest
# contour. Deliberately NOT widened with coarser values (e.g. 0.06, 0.07)
# to "find more quads" -- tested directly against a real failing photo and
# confirmed a coarser epsilon does produce a 4-point result, but a wrong
# one (two of the "corners" landed at the literal top edge of the frame,
# on background that had merged with the table in the mask). A wrong quad
# that looks successful is worse than a reported failure, so the epsilon
# list stays tight; real failures are handled by isolating the table
# below instead of by loosening this.
QUAD_EPS_FRACTIONS = [0.02, 0.01, 0.03, 0.04, 0.015, 0.05]

# Erosion sizes tried, in order, when the table's blue-felt region comes
# out fused with a same-colored background blob (another table, or a
# bright/blue-ish region like a shirt or neon sign, directly touching it
# in the 2D image with no gap pixel between them -- confirmed by direct
# pixel inspection on 3 of our real photos). Escalating sizes are tried
# because how much erosion is needed to break the connection varies by
# photo; this stops at the first size that works instead of guessing one
# fixed value that would either under-erode some photos or eat away real,
# smaller tables in others (also confirmed directly: a too-small table
# region can disappear entirely under a large fixed erosion).
ISOLATION_ERODE_SIZES = [15, 31, 51, 71, 91, 111, 131, 151, 171]


def _find_quad(mask_img, eps_fractions=QUAD_EPS_FRACTIONS):
    """
    Largest contour in mask_img, approximated as a 4-point polygon if
    possible. Returns (corners_or_None, best_contour_or_None, best_area).

    Deliberately fits the RAW contour here, not its convex hull. A hull
    was tried as a universal fix for the ball-notch problem documented on
    `_refit_with_hull()` below, but applying it at this stage caused a
    real regression, confirmed directly: on `photo_01` and `photo_10`,
    the raw contour's concavity (the table's true silhouette barely
    touching a same-colored background blob through a thin neck) is
    exactly the signal that makes approxPolyDP fail to find a clean quad,
    which is what triggers the no-closing/erosion-isolation fallbacks
    built in Milestones 4c/4e. Hull erases that concavity along with the
    ball-notches, so a fused-with-background mask "succeeds" directly
    with a wrong quad spanning both regions, skipping the fallbacks
    entirely -- re-confirmed by overlay on both photos. So: keep this
    function working on the raw contour (preserving the fallbacks'
    ability to detect fusion), and apply the hull only as a final
    refinement once detect_table() has already settled on the correct
    mask/variant -- see _refit_with_hull().
    """
    contours, _ = cv2.findContours(mask_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, None, 0.0
    contours = sorted(contours, key=cv2.contourArea, reverse=True)
    best = contours[0]
    best_area = float(cv2.contourArea(best))
    for eps_frac in eps_fractions:
        peri = cv2.arcLength(best, True)
        approx = cv2.approxPolyDP(best, eps_frac * peri, True)
        if len(approx) == 4:
            return approx.reshape(-1, 2), best, best_area
    return None, best, best_area


def _refit_with_hull(corners, best, best_area, eps_fractions=QUAD_EPS_FRACTIONS):
    """
    Final refinement step, applied only AFTER detect_table() has already
    settled on which mask/variant/erosion level is correct (so the raw-
    contour-based decision logic in _find_quad is untouched -- see its
    docstring for why that matters). Found directly (photo_01's debug
    overlay, pointed out by the user): a ball sitting on the felt right at
    the back rail excludes its own pixels from the mask, carving a visible
    notch into the contour exactly at the rail, which can drag the fitted
    corner nearest that ball slightly off the true rail line. A real
    table's silhouette, ignoring such notches, is always convex (same
    reasoning as _quad_is_plausible()'s convexity check), so re-fitting
    the SAME already-chosen contour's convex hull removes exactly this
    kind of ball-shaped noise. Returns (corners, best, best_area) -- the
    hull-refit version if it still passes _quad_is_plausible, otherwise
    the original, unchanged values (never makes things worse).
    """
    if corners is None:
        return corners, best, best_area
    hull = cv2.convexHull(best)
    hull_area = float(cv2.contourArea(hull))
    for eps_frac in eps_fractions:
        peri = cv2.arcLength(hull, True)
        approx = cv2.approxPolyDP(hull, eps_frac * peri, True)
        if len(approx) == 4:
            hull_corners = approx.reshape(-1, 2)
            ok, _ = _quad_is_plausible(hull_corners, hull_area)
            if ok:
                return hull_corners, hull, hull_area
            break
    return corners, best, best_area


# A correct quad fit should enclose about as much area as the blob it was
# fit to (always slightly less, since a straight-edge polygon can't follow
# a rounded/notched real silhouette exactly). Measured directly across
# every photo in this project's real-photo test batch, across the normal
# mask, the no-closing variant (Milestone 4e), and the convex-hull refit
# (Milestone 4e, ball-notch fix): correct fits range 0.65-1.07 (the hull
# refit of photo_01's already-correct quad measured 0.699, the lowest
# confirmed-correct value); confirmed-wrong fits measured 0.551 (photo_01,
# no-closing variant without the isolation retry, a badly concave/
# fragmented fit) and 1.206 (photo_10, normal mask, a fused-with-
# background fit). [0.65, 1.10] keeps a comfortable margin on both sides
# of that gap on every photo measured, not tuned to a single data point.
QUAD_FIDELITY_MIN_RATIO = 0.65
QUAD_FIDELITY_MAX_RATIO = 1.10


def _polygon_area(corners):
    """Shoelace-formula area of a 4-point (or any simple) polygon."""
    pts = np.array(corners, dtype=np.float64)
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))


def _quad_fidelity_ratio(corners, contour_area):
    """polygon_area(corners) / contour_area. >1 means the quad overshoots
    the blob it was supposedly fit to -- a sign it's bridging across
    non-felt space, not tracing the blob's real silhouette. Far below 1
    means the opposite problem: the blob is concave/fragmented enough
    that no simple 4-point fit can represent it well."""
    if contour_area <= 0:
        return float("inf")
    return _polygon_area(corners) / contour_area


def _quad_is_plausible(corners, contour_area):
    """
    Combined sanity check for a candidate quad, found necessary after two
    separate real-photo bugs (Milestone 4e): the fidelity-ratio check
    alone passed a visibly wrong, self-crossing quad on photo_07 (ratio
    0.871, comfortably in the normal range) because the bug there wasn't
    area mismatch -- it was order_corners() producing a non-convex
    (bowtie) point sequence from 4 individually-plausible points, on a
    very obliquely-angled photo where 3 of the 4 corners have similar
    y-coordinates. A real pool table, viewed from any reasonable angle,
    always projects to a convex quadrilateral, so checking convexity on
    the ORDERED corners (the same order the rest of the pipeline uses)
    catches that failure mode directly, confirmed on the exact case that
    exposed it. Both checks are required; each one independently misses
    at least one of the confirmed-real bugs in this project's test batch.
    """
    ratio = _quad_fidelity_ratio(corners, contour_area)
    if not (QUAD_FIDELITY_MIN_RATIO <= ratio <= QUAD_FIDELITY_MAX_RATIO):
        return False, ratio
    ordered = order_corners(corners)
    if not cv2.isContourConvex(ordered.astype(np.int32)):
        return False, ratio
    return True, ratio


def _isolate_largest_component(mask_clean, erode_size):
    """
    Break a table region away from a same-colored background blob it has
    fused with, by eroding until only one of the two survives as the
    dominant connected component, then re-dilating just that one back
    toward its original size (intersected with the original mask, so it
    can't dilate past the real boundary). Returns None if erosion wipes
    out everything (kernel too large for this photo).
    """
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (erode_size, erode_size))
    eroded = cv2.erode(mask_clean, kernel, iterations=1)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(eroded, connectivity=8)
    if num_labels <= 1:
        return None
    best_label = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    isolated = np.where(labels == best_label, 255, 0).astype(np.uint8)
    redilated = cv2.dilate(isolated, kernel, iterations=1)
    return cv2.bitwise_and(redilated, mask_clean)


def detect_table(image_path, out_dir):
    img = cv2.imread(image_path)
    if img is None:
        raise FileNotFoundError(image_path)
    h, w = img.shape[:2]

    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    # The felt in this photo is a strongly saturated blue. Threshold a wide
    # blue hue band and require decent saturation/value to reject dark
    # background and the brighter window area.
    lower = np.array([90, 80, 60])
    upper = np.array([130, 255, 255])
    mask = cv2.inRange(hsv, lower, upper)

    # Clean up noise / merge small gaps (ball shadows, specular highlights).
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    mask_clean = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask_clean = cv2.morphologyEx(mask_clean, cv2.MORPH_OPEN, kernel, iterations=1)

    # A second mask variant WITHOUT the closing step (Milestone 4e). Closing
    # is meant to merge small internal gaps (ball shadows, specular
    # highlights) -- but on some real photos it also bridges the table to
    # scattered, dim, same-hue background specks (a neon sign's reflection,
    # shadowed brick) that would otherwise stay separate, disconnected
    # blobs. Confirmed directly on photo_10 and photo_05: skipping closing
    # entirely produced the correct quad on both, where the closed version
    # either failed outright or (worse) "succeeded" with a wrong quad
    # bridging into the background. Tried as a candidate, not a
    # replacement -- see detect_table()'s attempt order below.
    mask_noclose = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)

    isolation_erode_used = 0
    rejected_fidelity_ratio = None
    result_note_unstable = False
    quad_variant_used = None

    close_corners, close_best, close_area = _find_quad(mask_clean)
    close_ok, close_ratio = (False, None)
    if close_corners is not None:
        close_ok, close_ratio = _quad_is_plausible(close_corners, close_area)
        if not close_ok:
            rejected_fidelity_ratio = close_ratio

    # Milestone 4e: also try the no-closing variant, still before falling
    # to the more expensive erosion-isolation search below. Confirmed on
    # photo_05 and photo_10 (see mask_noclose's comment above) that this
    # alone finds the correct quad once the closed variant has failed or
    # been rejected above, with no need for the isolation retry at all.
    #
    # Milestone 4f finding: the two variants are not just a fallback chain
    # -- both can independently pass _quad_is_plausible while still
    # disagreeing on where the corners actually are. Confirmed directly on
    # photo_03: MORPH_CLOSE's 15x15 kernel bridged the table felt to a
    # sliver of blue wall visible through the gap between two barstool
    # legs (too thin a gap for the fidelity/convexity checks to catch --
    # the resulting quad still measured a plausible 0.926 ratio and was
    # still convex), pulling the top-left corner up onto the stool instead
    # of the real pocket. The no-closing variant never bridges that gap in
    # the first place (confirmed by direct mask inspection), and produces
    # the visually-correct quad. Closing can only ADD pixels to the mask
    # relative to not closing, so when both variants pass, the one with
    # the SMALLER fitted quad area is the one less likely to have bridged
    # into extra background -- checked directly against photo_11 and
    # photo_12 (the only other photos in this batch where both variants
    # independently pass) to confirm this preference doesn't change their
    # already-correct result; the two variants there differ by only a few
    # percent in area, and both land on the same pockets by eye.
    noclose_corners, noclose_best, noclose_area = _find_quad(mask_noclose)
    noclose_ok, noclose_ratio = (False, None)
    if noclose_corners is not None:
        noclose_ok, noclose_ratio = _quad_is_plausible(noclose_corners, noclose_area)

    corners = best = None
    if close_ok and noclose_ok:
        if _polygon_area(noclose_corners) < _polygon_area(close_corners):
            corners, best, best_area = noclose_corners, noclose_best, noclose_area
            quad_variant_used = "noclose_direct"
        else:
            corners, best, best_area = close_corners, close_best, close_area
            quad_variant_used = "close2_direct"
    elif close_ok:
        corners, best, best_area = close_corners, close_best, close_area
        quad_variant_used = "close2_direct"
    elif noclose_ok:
        corners, best, best_area = noclose_corners, noclose_best, noclose_area
        quad_variant_used = "noclose_direct"

    # Fallback: on a real photo, the largest contour sometimes isn't just
    # the table -- it's the table FUSED with a same-colored background
    # region (another table, a bright shirt, a sign) that happens to touch
    # it in the 2D image with no gap pixel between them. approxPolyDP then
    # can't fit a clean quad to the combined, jagged shape. Confirmed by
    # direct pixel inspection (not guessed) on 3 real photos that were
    # failing before this fallback existed. Engaged whenever both direct
    # attempts above fail (outright, or by failing the plausibility check),
    # so photos that already pass are untouched.
    #
    # Milestone 4e finding: the plausibility check alone is not enough to
    # gate this loop. On photo_10, several small-to-medium erosion sizes
    # (31 through 91) still landed a 4-point fit that passed both checks
    # while its corners were still clearly wrong (ordered TL still sitting
    # near the wall/curtain, confirmed by eye) -- the table and the
    # curtain blob hadn't fully separated yet at those sizes, they'd just
    # separated enough to coincidentally pass. What actually distinguishes
    # a genuinely untangled shape from one still mid-separation is that it
    # stops changing as erosion increases further: measured directly, this
    # photo's TL corner moved by hundreds of pixels between consecutive
    # sizes up through 91, then barely moved from 111 onward. So: require
    # two CONSECUTIVE escalating sizes to agree (ordered corners within a
    # small tolerance of each other), not just one size to pass.
    if corners is None:
        prev_ordered = None
        prev_candidate = None
        first_candidate = None
        table_diagonal_px = float(np.hypot(w, h))
        # Tightened from an initial 0.04 (too loose, confirmed directly: on
        # photo_10 it accepted a 32px jump between two still-drifting
        # intermediate sizes as "stable" because it happened to be smaller
        # than 0.04*diagonal, when the true converged corners only move
        # 0-16px between consecutive sizes once actually separated, and
        # the still-separating intermediate sizes moved 32-250px).
        stability_tolerance_px = 0.008 * table_diagonal_px
        for erode_size in ISOLATION_ERODE_SIZES:
            isolated = _isolate_largest_component(mask_clean, erode_size)
            if isolated is None or cv2.countNonZero(isolated) == 0:
                continue
            candidate_corners, candidate_best, candidate_area = _find_quad(isolated)
            if candidate_corners is None:
                continue
            ok, ratio = _quad_is_plausible(candidate_corners, candidate_area)
            if not ok:
                prev_ordered = None  # a bad fit in between breaks any streak
                continue
            if first_candidate is None:
                first_candidate = (candidate_corners, candidate_best, candidate_area, erode_size)
            ordered_candidate = order_corners(candidate_corners)
            if prev_ordered is not None:
                max_corner_move = float(np.max(np.linalg.norm(ordered_candidate - prev_ordered, axis=1)))
                if max_corner_move <= stability_tolerance_px:
                    corners, best, best_area = prev_candidate
                    isolation_erode_used = erode_size
                    quad_variant_used = "close2_isolation"
                    break
            prev_ordered = ordered_candidate
            prev_candidate = (candidate_corners, candidate_best, candidate_area)
        else:
            # Loop exhausted without two consecutive sizes agreeing. Fall
            # back to the FIRST (smallest-erosion) plausible candidate seen,
            # not the last/most-aggressive one. Confirmed directly on
            # photo_01: with no stable pair, the previous code's
            # last-candidate fallback (erosion 171) landed the back-left
            # corner in the middle of the back rail, nowhere near the real
            # pocket -- visually wrong. But smaller erosion sizes tried
            # earlier in the SAME loop (111, 131, 151) each independently
            # produced a quad whose corners visibly line up with the real
            # pockets (confirmed by overlay); they just never agreed with
            # each other closely enough (TR corner kept drifting) to pass
            # the two-consecutive-sizes stability check. More erosion means
            # more shape distortion, so when nothing stabilizes, the least-
            # eroded plausible candidate is the better guess, not the most-
            # eroded one -- still honestly flagged via the "note"/
            # "isolation_unstable" field below, not treated as a confident
            # success either way.
            if first_candidate is not None and corners is None:
                fc_corners, fc_best, fc_area, fc_erode = first_candidate
                corners, best, best_area = fc_corners, fc_best, fc_area
                isolation_erode_used = fc_erode
                quad_variant_used = "close2_isolation"
                result_note_unstable = True

    if best is None:
        raise RuntimeError("No blue felt region found at all — detection failed.")

    # Final cosmetic/precision refinement, only after the above has already
    # settled on the correct mask/variant/erosion level -- see
    # _refit_with_hull()'s docstring for why this must happen here and not
    # inside _find_quad() itself.
    corners, best, best_area = _refit_with_hull(corners, best, best_area)

    debug = img.copy()
    # Draw the convex hull here regardless of whether _refit_with_hull()
    # above accepted the hull-based corner fit -- this is purely the debug
    # visualization, so there's no risk in always showing the cleaner,
    # notch-free outline even on the rare photo where the hull refit
    # itself got rejected by _quad_is_plausible (the straight-line corners
    # already in `corners` are unaffected either way).
    cv2.drawContours(debug, [cv2.convexHull(best)], -1, (0, 255, 0), 3)

    result = {
        "image_size": [w, h],
        "largest_contour_area": float(best_area),
        "frame_area": float(w * h),
        "area_fraction": float(best_area / (w * h)),
        "quad_found": corners is not None,
        "isolation_erode_used": isolation_erode_used,
        "rejected_fidelity_ratio": rejected_fidelity_ratio,
        "isolation_unstable": result_note_unstable,
        "quad_variant_used": quad_variant_used,
    }

    if corners is not None:
        ordered = order_corners(corners)
        labels = ["TL", "TR", "BR", "BL"]
        for pt, label in zip(ordered, labels):
            cv2.circle(debug, tuple(pt.astype(int)), 14, (0, 0, 255), -1)
            cv2.putText(debug, label, tuple((pt + [15, -15]).astype(int)),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
        sym = symmetry_score(ordered, w)
        result["corners"] = ordered.tolist()
        result["symmetry"] = sym
        result["symmetry_pass"] = sym["overall"] >= 0.85  # placeholder NFR-16 threshold
    else:
        result["corners"] = None
        result["symmetry"] = None
        result["symmetry_pass"] = False
        result["note"] = "Could not approximate the largest blue region as a quadrilateral."

    os.makedirs(out_dir, exist_ok=True)
    cv2.imwrite(os.path.join(out_dir, "mask.png"), mask)
    cv2.imwrite(os.path.join(out_dir, "mask_clean.png"), mask_clean)
    cv2.imwrite(os.path.join(out_dir, "boundary_debug.png"), debug)

    with open(os.path.join(out_dir, "table_detect_result.json"), "w") as f:
        json.dump(result, f, indent=2)

    return result


if __name__ == "__main__":
    image_path = sys.argv[1] if len(sys.argv) > 1 else "test_images/photo_01.jpg"
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "output"
    result = detect_table(image_path, out_dir)
    print(json.dumps(result, indent=2))
