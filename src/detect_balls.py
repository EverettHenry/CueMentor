"""
CueMentor prototype — Stage 2: Ball detection + color classification.

Given the table corners from detect_table.py, this:
  1. Builds a mask of just the playing surface (inside the quad, with a
     small inward margin to avoid rail/pocket edges).
  2. Runs Hough Circle detection restricted to that masked region.
  3. For each detected circle, samples the HSV color in its center region
     to classify it as: cue ball (white), 8-ball (black), or by its
     dominant hue (for solids/stripes we can only guess color-family here
     — telling solid vs. stripe apart needs looking for a white band
     within the ball, which is a separate, harder check noted below).

This is intentionally a rough first pass to see whether circle detection
is even viable on a real, non-ideal photo before investing further.
"""
import cv2
import numpy as np
import json
import sys
import os


def inset_polygon(corners, frac=0.03):
    """Shrink the quad slightly inward so detection ignores the rail/cushion."""
    center = corners.mean(axis=0)
    return center + (corners - center) * (1 - frac)


def hue_family(h):
    hue_families = [
        (0, 10, "red"), (170, 180, "red"),
        (10, 25, "orange"),
        (25, 35, "yellow"),
        (35, 85, "green"),
        (85, 100, "cyan"),
        (100, 130, "blue"),
        (130, 160, "purple/maroon"),
        (160, 170, "pink/red"),
    ]
    for lo, hi, name in hue_families:
        if lo <= h < hi:
            return name
    return "unknown"


def is_whiteish(h, s, v):
    # v threshold loosened from 160 to 150: found directly on a real photo
    # (photo_06) where the genuine cue ball's center sample read v=156.7 --
    # a mild shadow/vignette effect near the rail, not a reflection-tinted
    # false reading -- and missed the old v>160 cutoff by a few units,
    # causing the whole classifier to fall through and mislabel the cue
    # ball as a plain "solid" by hue alone.
    #
    # s threshold loosened from 60 to 70: found directly on another real
    # photo (photo_10), a cue ball wedged against the close rail, with an
    # overall faint blue/wood tint from being pressed into the corner
    # (confirmed by eye on the cropped ball image -- a smooth gradient of
    # tint, strongest near the rail contact point, not a distinct colored
    # patch). Its center sample read s=63.1, missing the old s<60 cutoff
    # by about 3 units, while 2 of its 4 off-center samples (above,
    # right -- the sides facing away from the rail) were comfortably
    # white (s=34.8, s=45.7). Re-validated after both changes: no new
    # false "white" reads on the synthetic ground-truth scene, and the
    # real stripe ball already confirmed in this project (photo_11) is
    # still correctly kept out of the cue slot by the separate
    # is_vivid_color check below, not by this threshold.
    return v > 150 and s < 70


def is_blackish(h, s, v):
    # Found via direct debugging on a real photo (photo_a): the true 8-ball
    # there read center HSV (106, 199, 65) and a second sample point (103,
    # 253, 106) -- both comfortably "dark" (low V) but far above the original
    # s < 90 cutoff. A glossy black ball sitting on blue felt, under indoor
    # lighting, reflects the felt's own color onto its surface: it stays
    # DARK but is not necessarily desaturated/neutral the way the original
    # threshold assumed. No other ball color in a standard set reads this
    # dark -- every genuine colored solid/stripe sampled on real photos in
    # this project stayed above V=140 -- so once V is this low, the ball is
    # black regardless of saturation. We keep the V cutoff itself unchanged
    # in spirit (just raised from 70 to 120 to match what was actually
    # measured) rather than widening it arbitrarily.
    return v < 120


def classify_color(hsv_img, cx, cy, r):
    """
    Sampling the dead center of the ball is NOT reliable: a stripe ball's
    white band is horizontal and passes directly through the center from
    most camera angles, so a center-only sample reads a stripe ball as
    plain white (confirmed against ground truth on the synthetic test
    image — every stripe ball was misclassified as the cue ball this way).

    Instead, sample the exact center (to detect whether a white band is
    present at all) AND two off-center points directly above/below center
    (which a horizontal band does not cover, so they reveal the ball's
    true base color on a stripe ball, same as a solid ball).

    Returns (color_label, kind_guess, representative_hsv_point, confidence).
    confidence is only meaningful when kind_guess is "cue" or "solid_or_8":
    it's how many of the 3 sample points (center/above/below) agreed, and
    detect_balls() below uses it to break ties when MORE THAN ONE circle
    in the same photo gets classified as the cue ball or the 8-ball. That
    does happen on real photos: confirmed directly on one of a batch of 12
    real photos, where a dark solid ball under dim lighting satisfied the
    loosened is_blackish() check just as easily as the real 8-ball. There
    can only be one real cue ball and one real 8-ball on the table, so
    when more than one circle claims that slot, only the single
    highest-confidence one is kept (see `_dedupe_cue_and_eight` below).

    A second real-photo bug (found after the above fix, debugging why the
    recommendation engine reported "no cue ball found" on every real photo
    despite detection finding 9 circles): requiring BOTH off-center points
    to agree before calling a ball white/black is too strict. On an actual
    photo, a glossy ball resting on felt commonly picks up a reflection of
    the felt's color on just ONE side (we confirmed this directly: our real
    cue ball's "above" sample read clean white while "below" read felt-blue;
    our real 8-ball's "below"/"left"/"right" samples read dark while
    "above" caught a bright specular highlight). That single corrupted
    sample was enough to flip both the cue ball and the 8-ball into being
    classified as colored stripe/solid balls. We now only require the
    center plus AT LEAST ONE off-center point to agree. This does not
    reopen the original stripe bug: on a genuine stripe ball the white band
    only crosses the center, so BOTH off-center points independently show
    the true (non-white) base color -- confirmed against the one real
    stripe ball in our test photos, which still classifies correctly below.
    """
    def sample(px, py):
        px = int(np.clip(px, 0, hsv_img.shape[1] - 1))
        py = int(np.clip(py, 0, hsv_img.shape[0] - 1))
        patch_r = max(2, r // 6)
        y0, y1 = max(0, py - patch_r), min(hsv_img.shape[0], py + patch_r)
        x0, x1 = max(0, px - patch_r), min(hsv_img.shape[1], px + patch_r)
        patch = hsv_img[y0:y1, x0:x1]
        return float(patch[..., 0].mean()), float(patch[..., 1].mean()), float(patch[..., 2].mean())

    center = sample(cx, cy)
    above = sample(cx, cy - 0.55 * r)
    below = sample(cx, cy + 0.55 * r)
    left = sample(cx - 0.55 * r, cy)
    right = sample(cx + 0.55 * r, cy)

    center_white = is_whiteish(*center)
    above_white = is_whiteish(*above)
    below_white = is_whiteish(*below)
    center_black = is_blackish(*center)
    above_black = is_blackish(*above)
    below_black = is_blackish(*below)

    # Real bug, found directly (not guessed) after lowering minRadius let
    # Hough detect more distant balls: a STRIPE ball's white half can read
    # "white" at 2 of these 3 sample points just as easily as the real cue
    # ball with one reflection-corrupted point does -- on one real photo
    # this made a stripe ball's circle score the SAME 2-of-3 confidence as
    # the genuine cue ball, and `_dedupe_cue_and_eight`'s tiebreak (lower
    # saturation wins) then picked the STRIPE ball, because its clean white
    # half reads even lower-saturation than the real cue ball's reflection-
    # tinted surface. The reliable difference isn't how many points read
    # "white" -- it's that a stripe ball's colored half is a fully, VIVIDLY
    # saturated true color, while a reflection-tinted white ball is only
    # ever partially desaturated. Measured directly: the real cue ball's
    # worst (most contaminated) sample point topped out at s=173; the
    # stripe ball's colored sample hit s=235.
    def is_vivid_color(h, s, v):
        return v > 150 and s > 195

    # Second real bug, found directly on another real photo (photo_10): a
    # cue ball wedged into a corner, touching the rail, picked up a strong
    # directional blue-felt/rail reflection on just ONE side (its "below"
    # sample, facing the rail/cushion it was pressed against) that measured
    # s=245.6 -- MORE saturated than the genuine stripe ball's colored patch
    # above, so no single vivid-saturation threshold can tell these two
    # cases apart by looking at only one sample point. The real geometric
    # difference: a stripe ball's colored half covers roughly half its
    # visible surface, so for ANY band orientation at least 2 of these 4
    # off-center points (above/below/left/right, 90 degrees apart) land on
    # the colored side (confirmed on the one real stripe ball in our test
    # photos). A near-rail reflection, by contrast, is a localized bright
    # spot facing the rail -- it does not also appear on the opposite side
    # 90+ degrees away. So: require at least 2 of the 4 off-center points
    # to read vivid before treating it as a genuine color patch, not just 1.
    off_center_points = (above, below, left, right)
    vivid_count = sum(1 for p in off_center_points if is_vivid_color(*p))
    has_vivid_patch = vivid_count >= 2

    if center_white and (above_white or below_white) and not has_vivid_patch:
        confidence = sum([center_white, above_white, below_white])
        return "white (cue ball?)", "cue", center, confidence

    if center_black and (above_black or below_black):
        confidence = sum([center_black, above_black, below_black])
        return "black (8-ball?)", "solid_or_8", center, confidence

    # Reaching here means the center+either-side check above did NOT call
    # this a cue/8-ball, so off_center_white can only be true in the (rare)
    # case where both sides are white but the center wasn't -- practically
    # this still means "not confidently a stripe" so we fall through the
    # same way the original code did.
    off_center_white = above_white and below_white

    if center_white and not off_center_white:
        # Center hit the white band; true color comes from off-center samples.
        base = above if not is_whiteish(*above) else below
        family = hue_family(base[0])
        return f"{family} (stripe, center sample was band)", "stripe", base, 0

    if not center_white and not off_center_white:
        # Consistent color at center and off-center -> solid.
        family = hue_family(center[0])
        return family, "solid", center, 0

    # Fallback: inconsistent reads, report center with a caveat.
    family = hue_family(center[0])
    return f"{family}?", "uncertain", center, 0


def _dedupe_cue_and_eight(balls):
    """
    Enforce the physical constraint that a real table has at most ONE cue
    ball and at most ONE 8-ball. classify_color() can legitimately flag
    more than one circle this way on a real photo (see its docstring) --
    when that happens here, keep only the single highest-confidence match
    (ties broken toward the more extreme/clean sample: lowest saturation
    for the cue ball, lowest brightness for the 8-ball) and demote every
    other candidate back to a plain hue-based guess, clearly labeled as a
    reclassification rather than silently dropped or left duplicated.
    """
    def demote(ball):
        h, _, _ = ball["hsv"]
        family = hue_family(h)
        ball["color_label"] = f"{family}? (reclassified: ambiguous white/black read)"
        ball["kind_guess"] = "uncertain"

    # tiebreak_value: higher is "more clearly" cue/8-ball. Cue ball -> lower
    # saturation is a cleaner white; 8-ball -> lower value is a cleaner black.
    for kind_name, tiebreak_value in (("cue", lambda b: -b["hsv"][1]),
                                       ("solid_or_8", lambda b: -b["hsv"][2])):
        candidates = [b for b in balls if b["kind_guess"] == kind_name]
        if len(candidates) <= 1:
            continue
        best = max(candidates, key=lambda b: (b.get("wb_confidence", 0), tiebreak_value(b)))
        for b in candidates:
            if b is not best:
                demote(b)
    return balls


def detect_balls(image_path, corners, out_dir):
    img = cv2.imread(image_path)
    h, w = img.shape[:2]
    corners = np.array(corners, dtype=np.float32)

    play_area = inset_polygon(corners, frac=0.035).astype(np.int32)

    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(mask, [play_area], 255)

    # A second, much lighter inset used only to decide whether a FOUND
    # circle counts as a real ball, not to restrict where Hough searches.
    # Found directly on photo_03: a ball resting right against the bottom
    # cushion (its "15" ball) has its true geometric center only a few
    # pixels inside the real table edge -- well inside the physical play
    # surface, where a ball legitimately rests -- but the 3.5% inset used
    # for the Hough search mask is wide enough, especially on a steeply
    # foreshortened near rail, to fall just outside it (measured: fitted
    # center ~14px past the 3.5%-inset boundary at that point, while the
    # same photo's own BR/BL corners put the real rail edge another ~20px
    # further out still). The 3.5% inset is kept for the SEARCH mask
    # (loosening it there re-admits rail/cushion texture as false circles,
    # confirmed when this was tried directly), but a ball near the rail
    # shouldn't be thrown away just for being found close to that search
    # boundary -- so acceptance below is checked against this looser
    # boundary instead.
    accept_area = inset_polygon(corners, frac=0.01).astype(np.int32)
    accept_mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(accept_mask, [accept_area], 255)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray_masked = cv2.bitwise_and(gray, gray, mask=mask)
    gray_blur = cv2.medianBlur(gray_masked, 7)

    # minRadius was originally 18, set from visual inspection of ONE near
    # ball in ONE photo. Root-caused directly (cropped the exact pixels and
    # ran Hough on just that crop) why several real photos were only
    # detecting the 2-3 balls closest to the camera and missing everything
    # else: a ball near the far rail is genuinely smaller in pixels than
    # one near the camera (perspective, not a detection failure), and in
    # the worst case measured (photo_12) a real, visible cue ball near the
    # far rail measured ~16px radius -- already below the old 18px floor.
    # Lowered to 12 (checked across all 10 then-available real photos:
    # recovers several real missed balls on multiple photos, each spot-
    # checked against the actual photo, with no new false-positive circles
    # introduced on felt/rail/pockets at this setting).
    # param2 (the accumulator vote threshold) lowered from 28 to 26: found
    # directly on photo_03, where 3-4 genuinely visible balls (confirmed by
    # eye, including the one near-rail "15" ball discussed above) scored
    # just under the old threshold across the whole-image accumulator, even
    # though the exact same circle, Hough'd on an isolated crop of just
    # that ball, cleared param2=28 easily -- the busier full-image
    # accumulator dilutes individual peaks slightly. Re-checked across
    # every photo in this batch at the lowered value: recovers real,
    # visually-confirmed balls on photo_01, photo_03, photo_05, photo_09
    # and photo_11 with no new false-positive circle landing on bare felt,
    # rail, or a pocket on any of them (a couple of new circles landed
    # tight against an existing ball's edge rather than on empty feld --
    # at worst a harmless near-duplicate, never a phantom ball on felt).
    circles = cv2.HoughCircles(
        gray_blur, cv2.HOUGH_GRADIENT, dp=1.2, minDist=50,
        param1=80, param2=26, minRadius=12, maxRadius=45,
    )

    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    debug = img.copy()
    cv2.polylines(debug, [play_area], True, (0, 255, 255), 2)

    balls = []
    if circles is not None:
        circles = np.round(circles[0, :]).astype(int)
        for (cx, cy, r) in circles:
            # Reject circles whose center fell outside the (lightly-inset)
            # acceptance boundary -- not the tighter search mask above, see
            # accept_area's comment for why those two are now different.
            if accept_mask[cy, cx] == 0:
                continue
            label, kind_guess, (ph, ps, pv), confidence = classify_color(hsv, cx, cy, r)

            balls.append({
                "x": int(cx), "y": int(cy), "r": int(r),
                "color_label": label,
                "kind_guess": kind_guess,
                "hsv": [float(ph), float(ps), float(pv)],
                "wb_confidence": confidence,
            })

    # Enforce "at most one cue ball, at most one 8-ball" across the whole
    # photo before drawing the debug overlay, so the debug image and the
    # JSON always agree (see _dedupe_cue_and_eight's docstring for why
    # this can otherwise fire more than once on a real photo).
    balls = _dedupe_cue_and_eight(balls)

    for b in balls:
        cx, cy, r = b["x"], b["y"], b["r"]
        label = b["color_label"]
        cv2.circle(debug, (cx, cy), r, (0, 0, 255), 3)
        cv2.circle(debug, (cx, cy), 3, (255, 0, 0), -1)
        cv2.putText(debug, label, (cx - 40, cy - r - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)

    os.makedirs(out_dir, exist_ok=True)
    cv2.imwrite(os.path.join(out_dir, "balls_debug.png"), debug)

    result = {"ball_count": len(balls), "balls": balls}
    with open(os.path.join(out_dir, "ball_detect_result.json"), "w") as f:
        json.dump(result, f, indent=2)
    return result


if __name__ == "__main__":
    table_result_path = sys.argv[1] if len(sys.argv) > 1 else "output/table_detect_result.json"
    image_path = sys.argv[2] if len(sys.argv) > 2 else "test_images/photo_01.jpg"
    out_dir = sys.argv[3] if len(sys.argv) > 3 else "output"

    with open(table_result_path) as f:
        table_result = json.load(f)
    corners = table_result["corners"]

    result = detect_balls(image_path, corners, out_dir)
    print(json.dumps(result, indent=2))
