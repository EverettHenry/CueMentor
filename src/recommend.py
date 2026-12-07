"""
Recommendation engine: wires rules.py + scoring.py + pockets.py together
into the single-best-shot output the project now requires (skill tiers
have been removed per direct instruction -- this always returns exactly
one recommendation, offensive or defensive, or a clear reason why none
is available).

Also new in this module, not in the original design: a path-obstruction
check. Without it, "best shot" math can confidently recommend a path
that runs straight through another ball sitting in the way, which would
make the very first real recommendation look obviously broken. This is
a deliberately simple approximation (clearance-radius point-to-segment
distance), not full collision geometry.

Defensive-shot fallback (added per direct instruction: "if no offensive
shot is found, try to find a defensive shot"). Honest scope note: a real
safety shot is chosen with a lot a human player reasons about that this
project doesn't model -- hiding the cue ball behind another ball
(snookering), rail position, spin/speed control, which rail to send the
object ball off of. What IS already built and genuinely applicable here:
`scoring.tangent_landing_spot` / `payoff_score` project where the cue
ball ends up after contact and score how hard the resulting position is.
So a defensive shot here means: among legal contacts the cue ball can
actually, physically make (unobstructed path to a legal target -- contact
is mandatory in 8-ball even when not trying to pot), simulate the cue
ball's resulting position for a few representative aim directions
(approximated as "aimed roughly toward each of the 6 pockets", since we
have no continuous aim model), and prefer whichever leaves the OPPONENT'S
best next shot as hard as possible. This is a real, geometry-grounded
heuristic, not a lookup table of "safety patterns" -- but it is still a
heuristic: it does not require the object ball to avoid being pocketed
(it might accidentally go in, which would actually be a bonus, not
checked for), and it samples 6 aim directions, not a true continuous
search.
"""
import numpy as np
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
from scoring import difficulty_score, payoff_score, tangent_landing_spot, MAX_CUT_ANGLE_DEG  # noqa: E402
from rules import legal_targets, classify_ball_group, opposite_group  # noqa: E402
from pockets import estimate_pockets  # noqa: E402


def _point_segment_distance(p, a, b):
    p, a, b = np.array(p, dtype=float), np.array(a, dtype=float), np.array(b, dtype=float)
    ab = b - a
    t = np.dot(p - a, ab) / (np.dot(ab, ab) + 1e-9)
    t = np.clip(t, 0.0, 1.0)
    closest = a + t * ab
    return float(np.linalg.norm(p - closest))


def path_blocked(p1, p2, obstacle_positions, clearance):
    """
    Simplified obstruction check: treats each obstacle ball as blocking
    the segment if its center comes within `clearance` of the segment.
    Not true ball-collision geometry (which would need to account for
    ball radius on BOTH the path and the obstacle, and the fact that a
    ball is blocked if its edge, not center, reaches the path) -- this is
    a documented approximation using a generous clearance instead.
    """
    for obs in obstacle_positions:
        if _point_segment_distance(obs, p1, p2) < clearance:
            return True
    return False


def generate_recommendation(cue_pos, balls, corners, group_assignment, ball_radius_px=35.0, *, pockets=None):
    """
    balls: list of ball dicts from detect_balls.py (x, y, r, color_label, kind_guess).
    corners: [TL, TR, BR, BL] from detect_table.py.
    group_assignment: "solids" | "stripes" | "open".

    Returns a dict: either {"shot": {...}} or {"shot": None, "reason": "..."}.
    """
    if pockets is None:
        pockets = estimate_pockets(corners)
    targets = legal_targets(balls, group_assignment)

    if not targets:
        return {"shot": None, "reason": "No legal target ball is visible in this photo."}

    # Clearance: a bit more than 2 ball radii, since a shot path is blocked
    # once an obstacle ball's center comes within about one ball-diameter
    # of the path (rough, not exact contact geometry).
    clearance = ball_radius_px * 2.2

    all_positions = [(b["x"], b["y"]) for b in balls]
    cue = tuple(cue_pos)

    candidates = []
    for target in targets:
        obj_pos = (target["x"], target["y"])
        other_ball_positions = [p for p in all_positions if p != obj_pos and p != cue]

        for pocket_name, pocket_pos in pockets.items():
            d = difficulty_score(cue, obj_pos, pocket_pos)
            if not d["makeable"]:
                continue

            if path_blocked(cue, obj_pos, other_ball_positions, clearance):
                continue
            if path_blocked(obj_pos, pocket_pos, other_ball_positions, clearance):
                continue

            other_object_balls = [p for p in all_positions if p != obj_pos and p != cue]
            payoff = payoff_score(cue, obj_pos, pocket_pos, other_object_balls, list(pockets.values()))

            # Combined score: difficulty dominates, payoff breaks ties
            # between similarly-difficult shots (lower is better for both).
            payoff_component = payoff["payoff_score"] if payoff["payoff_score"] is not None else 0.0
            combined = d["difficulty_score"] + 0.3 * payoff_component

            candidates.append({
                "target_ball": target,
                "target_group": classify_ball_group(target),
                "pocket_name": pocket_name,
                "pocket_pos": pocket_pos,
                "difficulty_score": d["difficulty_score"],
                "cut_angle_deg": d["cut_angle_deg"],
                "total_distance": d["total_distance"],
                "payoff_score": payoff["payoff_score"],
                "combined_score": combined,
            })

    if not candidates:
        defensive = generate_defensive_shot(cue_pos, balls, corners, group_assignment, ball_radius_px, pockets=pockets)
        if defensive is not None:
            defensive["shot_type"] = "defensive"
            return {"shot": defensive, "reason": None, "shot_type": "defensive"}
        return {
            "shot": None,
            "reason": (
                "No makeable, unobstructed offensive shot was found, and no legal "
                "defensive (safety) contact was found either -- every legal target "
                "ball is unreachable from the cue ball without passing through "
                "another ball first."
            ),
        }

    best = min(candidates, key=lambda c: c["combined_score"])
    best["shot_type"] = "offensive"
    return {"shot": best, "reason": None, "shot_type": "offensive"}


def generate_defensive_shot(cue_pos, balls, corners, group_assignment, ball_radius_px=35.0, *, pockets=None):
    """
    Only called once generate_recommendation() has already established
    that no offensive (pocket-aimed, unobstructed) shot exists. See this
    module's docstring for the heuristic and its honestly-scoped limits.

    Returns a shot dict (with "defensive_score" instead of "combined_score",
    and no "pocket_name"/"pocket_pos" describing where the OBJECT ball is
    aimed, since a safety shot isn't trying to pot it) or None if not even
    a legal, unobstructed contact exists on any legal target ball.
    """
    if pockets is None:
        pockets = estimate_pockets(corners)
    pocket_positions = list(pockets.values())
    targets = legal_targets(balls, group_assignment)
    if not targets:
        return None

    opponent_targets = legal_targets(balls, opposite_group(group_assignment))
    opponent_positions = [(b["x"], b["y"]) for b in opponent_targets]

    clearance = ball_radius_px * 2.2
    all_positions = [(b["x"], b["y"]) for b in balls]
    cue = tuple(cue_pos)

    candidates = []
    for target in targets:
        obj_pos = (target["x"], target["y"])
        other_ball_positions = [p for p in all_positions if p != obj_pos and p != cue]

        # Contact is mandatory and must be physically possible -- if the
        # cue ball can't even reach this target without passing through
        # another ball first, it's not a legal shot of any kind, offensive
        # or defensive.
        if path_blocked(cue, obj_pos, other_ball_positions, clearance):
            continue

        for aim_pocket_name, aim_pocket_pos in pockets.items():
            # Using each pocket direction as a stand-in for "a direction
            # the player could aim the object ball" -- not a claim that
            # the player is trying to pot it (see module docstring).
            tangent = tangent_landing_spot(cue, obj_pos, aim_pocket_pos)
            new_cue_pos = tangent["landing_spot"]

            # How the table looks to the OPPONENT after this shot: their
            # best (easiest) next shot from the projected cue position.
            # Use the same target set as our own offense would, since
            # it's the opponent's legal targets, not ours.
            opponent_best = None
            if opponent_positions:
                for ob in opponent_positions:
                    for pk in pocket_positions:
                        d = difficulty_score(new_cue_pos, ob, pk)
                        if opponent_best is None or d["difficulty_score"] < opponent_best:
                            opponent_best = d["difficulty_score"]

            # If the opponent would have no legal target at all after this
            # (e.g. their group is fully gone from the photo), treat that
            # as maximally safe rather than skipping it.
            defensive_score = opponent_best if opponent_best is not None else 1.0

            candidates.append({
                "target_ball": target,
                "target_group": classify_ball_group(target),
                "aim_direction_pocket": aim_pocket_name,
                # The actual pixel position of the pocket the object ball is
                # aimed toward -- needed by the web UI to draw the arrow of
                # where this shot is headed, not just name it. Not a claim
                # the ball is expected to go in (see module docstring on
                # the "aim roughly toward a pocket" approximation).
                "aim_pocket_pos": aim_pocket_pos,
                "projected_cue_landing": new_cue_pos,
                "opponent_best_next_difficulty": opponent_best,
                "defensive_score": defensive_score,
            })

    if not candidates:
        return None

    # Higher opponent-best-difficulty = safer for us, so maximize it.
    return max(candidates, key=lambda c: c["defensive_score"])
