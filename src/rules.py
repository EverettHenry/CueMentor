"""
8-ball legal-target rules.

Scope note: 9-ball and the after-shot/outcome-analysis feature have been
removed entirely (per direct instruction). This module only needs to
answer one question: given the detected balls and the player's declared
group (Solids, Stripes, or Open), which balls are legal shots right now?
"""

# detect_balls.py's classify_color() kind_guess values: "cue", "solid",
# "stripe", "solid_or_8", "uncertain".
SOLID_NUMBERS_HINT = "solid"
STRIPE_NUMBERS_HINT = "stripe"


def classify_ball_group(ball):
    """
    Returns 'cue', 'eight', 'solid', 'stripe', or 'unknown', from a ball
    dict as produced by detect_balls.py (color_label, kind_guess).

    This keys off kind_guess first, NOT color_label text. A real bug was
    found this way: classify_color()'s de-dup step (detect_balls.py,
    _dedupe_cue_and_eight) relabels a demoted ball with an explanatory
    string like "blue? (reclassified: ambiguous white/black read)" -- and
    the word "black" inside that EXPLANATION was enough to make an old,
    label-substring-based version of this function treat a demoted,
    uncertain ball as the real 8-ball. kind_guess is the single
    deliberately-set source of truth for this and isn't subject to that
    kind of accidental text collision, so it's checked first; label text
    is now only a last-resort fallback for the one case kind_guess alone
    doesn't cover (free-text "cue ball?"/"stripe" mentions), and that
    fallback deliberately does NOT try to recognize "eight" from text at
    all, for exactly the reason above.
    """
    label = ball.get("color_label", "").lower()
    kind = ball.get("kind_guess", "")

    if kind == "cue":
        return "cue"
    if kind == "solid_or_8":
        return "eight"
    if kind == "stripe":
        return "stripe"
    if kind == "solid":
        return "solid"

    # Fallback for missing/unexpected kind_guess values only -- never
    # matches "eight" here, see docstring above.
    if "cue ball" in label:
        return "cue"
    if "stripe" in label:
        return "stripe"
    return "unknown"


def legal_targets(balls, group_assignment):
    """
    group_assignment: "solids", "stripes", or "open" (case-insensitive).

    Returns the subset of `balls` that are legal to target right now.
    Simplification, documented: this does not track how many balls of
    each group remain across a whole game, only what's visible in this
    one photo. If none of the player's group balls are present in this
    photo but the 8-ball is, the 8-ball becomes the legal target (the
    real end-game condition); if some of the player's group balls ARE
    present, the 8-ball is excluded (not yet legal).
    """
    group_assignment = (group_assignment or "open").lower()
    cue_or_eight_excluded = [b for b in balls if classify_ball_group(b) not in ("cue",)]

    if group_assignment == "open":
        return [b for b in cue_or_eight_excluded if classify_ball_group(b) != "eight"]

    want = "solid" if group_assignment == "solids" else "stripe"
    own_group_balls = [b for b in balls if classify_ball_group(b) == want]
    if own_group_balls:
        return own_group_balls

    eight_balls = [b for b in balls if classify_ball_group(b) == "eight"]
    return eight_balls


def opposite_group(group_assignment):
    """
    The OTHER player's group, used only for evaluating a defensive shot
    (how hard is the opponent's best next shot from where we'd leave the
    cue ball). "solids" <-> "stripes"; "open" has no opposing group yet
    (groups aren't assigned until a group ball is legally potted), so it
    maps to itself -- a defensive evaluation on an open table just checks
    against the same "any non-eight ball" set used for our own targets.
    """
    group_assignment = (group_assignment or "open").lower()
    if group_assignment == "solids":
        return "stripes"
    if group_assignment == "stripes":
        return "solids"
    return "open"
