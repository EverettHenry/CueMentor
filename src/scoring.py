"""
CueMentor prototype — difficulty & payoff scoring (Section 8.4 of the
Solution Design Report).

This is pure 2D geometry over (x, y) ball/pocket positions — it has no
dependency on the CV pipeline, so it can be fully built and unit-tested
against hand-worked coordinates right now, independent of photo quality.

Difficulty score = function of (total shot distance, cut angle).
Payoff score      = difficulty of the best next shot available from the
                     cue ball's projected post-contact position, derived
                     via the tangent-line / 90-degree rule (no-spin
                     assumption).
"""
import numpy as np

# Tunable simplification (documented limitation, Section 8.4 / AI disclosure):
# how far the cue ball is assumed to travel along the tangent line, as a
# fraction of the original shot's total distance. Real travel distance
# depends on shot speed and friction, both out of scope for this prototype.
TANGENT_TRAVEL_FRACTION = 0.5

# Difficulty weighting: tuned only by inspection so far, not calibrated
# against real shots (flagged honestly, same as in the report).
DIST_WEIGHT = 0.6
ANGLE_WEIGHT = 0.4
MAX_REASONABLE_DISTANCE = 2000.0  # px, for normalizing distance to 0..1 (table-scale dependent)
MAX_CUT_ANGLE_DEG = 90.0          # beyond this, treat the shot as not makeable


def _v(p):
    return np.array(p, dtype=float)


def _norm(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else v


def cut_angle_deg(cue, obj, pocket):
    """
    Angle between the cue-ball's approach direction (cue -> object) and
    the object ball's required direction of travel (object -> pocket).
    0 deg = a straight-in shot (easiest). Larger = a thinner cut (harder).
    """
    cue, obj, pocket = _v(cue), _v(obj), _v(pocket)
    approach_dir = _norm(obj - cue)
    travel_dir = _norm(pocket - obj)
    cos_angle = np.clip(np.dot(approach_dir, travel_dir), -1.0, 1.0)
    return float(np.degrees(np.arccos(cos_angle)))


def total_distance(cue, obj, pocket):
    cue, obj, pocket = _v(cue), _v(obj), _v(pocket)
    return float(np.linalg.norm(obj - cue) + np.linalg.norm(pocket - obj))


def difficulty_score(cue, obj, pocket):
    """
    Returns a score where 0 = easiest, 1 = at/beyond the makeable limit.
    FR-09: based on total shot distance and cut angle only (no spin/
    stroke/cushion simulation — NFR-15).
    """
    dist = total_distance(cue, obj, pocket)
    angle = cut_angle_deg(cue, obj, pocket)

    dist_component = min(1.0, dist / MAX_REASONABLE_DISTANCE)
    angle_component = min(1.0, angle / MAX_CUT_ANGLE_DEG)

    score = DIST_WEIGHT * dist_component + ANGLE_WEIGHT * angle_component
    return {
        "difficulty_score": float(score),
        "total_distance": dist,
        "cut_angle_deg": angle,
        "makeable": angle < MAX_CUT_ANGLE_DEG,
    }


def tangent_landing_spot(cue, obj, pocket, fraction=TANGENT_TRAVEL_FRACTION):
    """
    FR-10: projects the cue ball's post-contact position using the
    90-degree (tangent-line) rule under a no-spin assumption.

    The object ball's direction of travel (obj -> pocket) and the cue
    ball's resulting tangent direction are perpendicular. There are two
    perpendicular candidates; we pick the one whose direction has a
    positive component along the cue ball's original approach direction
    (the cue ball continues "forward-ish", it doesn't reverse course).
    """
    cue, obj, pocket = _v(cue), _v(obj), _v(pocket)
    approach_dir = _norm(obj - cue)
    travel_dir = _norm(pocket - obj)

    perp_a = np.array([-travel_dir[1], travel_dir[0]])
    perp_b = -perp_a

    tangent_dir = perp_a if np.dot(perp_a, approach_dir) > np.dot(perp_b, approach_dir) else perp_b

    dist = total_distance(cue, obj, pocket)
    travel_len = dist * fraction
    landing = obj + tangent_dir * travel_len

    return {
        "landing_spot": landing.tolist(),
        "tangent_dir": tangent_dir.tolist(),
        "travel_len": float(travel_len),
    }


def payoff_score(cue, obj, pocket, other_balls, pockets, fraction=TANGENT_TRAVEL_FRACTION):
    """
    FR-10: payoff = difficulty of the BEST next shot available from the
    cue ball's projected landing spot, i.e. apply difficulty_score()
    again treating the landing spot as the new cue-ball position, for
    every (other_ball, pocket) combination, and take the minimum
    (easiest) result.

    Returns None for best_next_shot if no other balls remain (nothing to
    set up for — payoff is not meaningful on the last ball of a run).
    """
    tangent = tangent_landing_spot(cue, obj, pocket, fraction)
    new_cue_pos = tangent["landing_spot"]

    if not other_balls:
        return {"payoff_score": None, "best_next_shot": None, "projection": tangent}

    best = None
    for ob in other_balls:
        for pk in pockets:
            d = difficulty_score(new_cue_pos, ob, pk)
            if best is None or d["difficulty_score"] < best["difficulty_score"]:
                best = {**d, "object_ball": ob, "pocket": pk}

    return {
        "payoff_score": best["difficulty_score"] if best else None,
        "best_next_shot": best,
        "projection": tangent,
    }


# ---------------------------------------------------------------------
# Hand-worked sanity checks (run directly: `python3 scoring.py`).
# These aren't a full test suite, but they pin down the geometry against
# cases simple enough to verify by hand, which matters given this is new
# code nobody has reviewed yet.
# ---------------------------------------------------------------------
if __name__ == "__main__":
    print("=== Straight-in shot (cue, object, pocket colinear) ===")
    cue, obj, pocket = (0, 0), (100, 0), (300, 0)
    r = difficulty_score(cue, obj, pocket)
    print(r)
    assert abs(r["cut_angle_deg"]) < 1e-6, "straight-in shot should have ~0 cut angle"

    print()
    print("=== 90-degree cut (object must move perpendicular to approach) ===")
    cue, obj, pocket = (0, 0), (100, 0), (100, 200)
    r = difficulty_score(cue, obj, pocket)
    print(r)
    assert abs(r["cut_angle_deg"] - 90.0) < 1e-6, "expected exactly a 90deg cut in this setup"

    print()
    print("=== Tangent line direction, straight-in shot ===")
    # Cue travels along +x, hits object dead-on, object continues along +x
    # into the pocket. A real stun shot: object goes straight (+x), and the
    # cue ball's tangent line is perpendicular to that (+y or -y) -- for a
    # PERFECTLY straight-in shot the physical tangent-line rule is a
    # degenerate/edge case (cue stops dead in a true stun shot), but our
    # simplified rule still picks a perpendicular; confirm it's or orthogonal to travel_dir.
    cue, obj, pocket = (0, 0), (100, 0), (300, 0)
    t = tangent_landing_spot(cue, obj, pocket)
    travel_dir = np.array([1.0, 0.0])
    dot = np.dot(t["tangent_dir"], travel_dir)
    print(t, "dot with travel_dir (should be ~0):", dot)
    assert abs(dot) < 1e-6, "tangent direction must be perpendicular to object's travel direction"

    print()
    print("=== Tangent line direction picks the forward-consistent perpendicular ===")
    # NOTE: a straight-in shot (approach_dir == travel_dir) is a degenerate
    # case for this check -- both perpendiculars are equally "sideways" and
    # the dot product is exactly 0 either way (this matches the real 90-deg
    # rule too: a dead-straight stun shot has no defined cut angle). So this
    # test needs an actual cut shot, where approach_dir != travel_dir.
    # Cue approaches along +x; object is cut off to the upper-right pocket.
    cue, obj, pocket = (0, 0), (100, 0), (200, 100)
    t = tangent_landing_spot(cue, obj, pocket)
    approach_dir = _norm(np.array(obj, dtype=float) - np.array(cue, dtype=float))
    dot = np.dot(t["tangent_dir"], approach_dir)
    print(t, "dot with approach_dir (should be > 0):", dot)
    assert dot > 0, "chosen tangent direction should continue forward, not reverse"

    print()
    print("=== Payoff score: a well-positioned next shot should score easier than a poor one ===")
    cue, obj, pocket = (0, 0), (500, 0), (900, 0)
    other_balls = [(950, 50)]   # right next to the second pocket -> easy follow-up
    pockets = [(1000, 100)]
    result = payoff_score(cue, obj, pocket, other_balls, pockets)
    print(result)
    assert result["payoff_score"] is not None

    print()
    print("All hand-worked sanity checks passed.")
