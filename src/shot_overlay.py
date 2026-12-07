"""
Draws the recommended shot directly on the table photo: an arrow from the
cue ball to the target ball, and a second arrow/marker showing which
pocket (or aim direction, for a defensive shot) the shot is headed toward.

Added per direct instruction ("add an arrow from cue ball to target ball
on the picture and show which pocket in the picture") -- before this, the
recommendation card only gave pixel coordinates and a pocket NAME ("TL"),
which meant actually seeing the shot on the photo required mentally
mapping coordinates back onto the image. This draws it directly instead.

Kept as its own module (not folded into detect_balls.py's debug drawing,
and not inlined in app.py) because it's conceptually a third, independent
debug-rendering step -- table boundary, ball detection, and now the
recommended shot -- each over a different combination of inputs
(table-only; table+balls; table+balls+the ONE chosen shot), and keeping
them separate means a change to one's drawing style can't silently affect
another's.
"""
import cv2
import numpy as np
import os


# Visually distinguish the two legs of the shot: cue-to-target (the part
# the player actually strikes) vs target-to-pocket (where the object ball
# is meant to end up). Using different colors rather than e.g. different
# line styles because dashed lines drawn with cv2 need manual segment
# math for little benefit here -- solid, differently-colored arrows read
# just as clearly on a photo this busy.
CUE_TO_TARGET_COLOR = (0, 140, 255)   # orange (BGR) -- the aiming line
TARGET_TO_POCKET_COLOR = (255, 0, 255)  # magenta -- where it's meant to go
POCKET_MARKER_COLOR = (255, 0, 255)
CUE_TO_LANDING_COLOR = (0, 200, 0)    # green -- defensive cue-ball landing


def _draw_arrow(img, p1, p2, color, thickness=5, tip_length=0.06):
    p1 = (int(round(p1[0])), int(round(p1[1])))
    p2 = (int(round(p2[0])), int(round(p2[1])))
    cv2.arrowedLine(img, p1, p2, color, thickness, line_type=cv2.LINE_AA, tipLength=tip_length)


def draw_shot_overlay(photo_path, cue_pos, shot, shot_type, out_path):
    """
    photo_path: the original (unannotated) table photo.
    cue_pos: (x, y) of the detected/edited cue ball.
    shot: the "shot" dict from recommend.py (offensive or defensive).
    shot_type: "offensive" or "defensive".
    out_path: where to write the annotated image.

    Returns True if an overlay was drawn and saved, False if there was
    nothing to draw (no shot) -- callers should fall back to showing the
    plain photo in that case, not treat False as an error.
    """
    if shot is None:
        return False

    img = cv2.imread(photo_path)
    if img is None:
        return False

    cue_pos = (float(cue_pos[0]), float(cue_pos[1]))
    target = shot.get("target_ball")
    if target is None:
        return False
    target_pos = (float(target["x"]), float(target["y"]))

    # Leg 1: cue ball -> target ball. Same for both shot types -- this is
    # always the part of the shot the player physically aims and strikes.
    _draw_arrow(img, cue_pos, target_pos, CUE_TO_TARGET_COLOR)

    if shot_type == "offensive":
        pocket_pos = shot.get("pocket_pos")
        pocket_name = shot.get("pocket_name", "pocket")
        if pocket_pos is not None:
            pocket_pos = (float(pocket_pos[0]), float(pocket_pos[1]))
            _draw_arrow(img, target_pos, pocket_pos, TARGET_TO_POCKET_COLOR)
            cv2.circle(img, (int(pocket_pos[0]), int(pocket_pos[1])), 26, POCKET_MARKER_COLOR, 4)
            label = f"{pocket_name} pocket"
            label_pos = (int(pocket_pos[0]) + 20, int(pocket_pos[1]) - 20)
            cv2.putText(img, label, label_pos, cv2.FONT_HERSHEY_SIMPLEX, 1.1,
                        (0, 0, 0), 6, cv2.LINE_AA)
            cv2.putText(img, label, label_pos, cv2.FONT_HERSHEY_SIMPLEX, 1.1,
                        POCKET_MARKER_COLOR, 2, cv2.LINE_AA)
    else:
        # Defensive shot: the object ball is aimed roughly toward a pocket
        # (see recommend.py's module docstring on this approximation), and
        # what actually matters for the player is where the CUE ball is
        # projected to end up afterward -- draw both, labeled differently
        # so they aren't mistaken for an attempt to pot the object ball.
        aim_pos = shot.get("aim_pocket_pos")
        aim_name = shot.get("aim_direction_pocket", "pocket")
        if aim_pos is not None:
            aim_pos = (float(aim_pos[0]), float(aim_pos[1]))
            _draw_arrow(img, target_pos, aim_pos, TARGET_TO_POCKET_COLOR)
            label_pos = (int(aim_pos[0]) + 20, int(aim_pos[1]) - 20)
            label = f"aimed toward {aim_name}"
            cv2.putText(img, label, label_pos, cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                        (0, 0, 0), 6, cv2.LINE_AA)
            cv2.putText(img, label, label_pos, cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                        TARGET_TO_POCKET_COLOR, 2, cv2.LINE_AA)

        landing = shot.get("projected_cue_landing")
        if landing is not None:
            landing = (float(landing[0]), float(landing[1]))
            _draw_arrow(img, cue_pos, landing, CUE_TO_LANDING_COLOR, thickness=3)
            cv2.circle(img, (int(landing[0]), int(landing[1])), 18, CUE_TO_LANDING_COLOR, 3)
            label_pos = (int(landing[0]) + 15, int(landing[1]) + 30)
            cv2.putText(img, "cue ball after", label_pos, cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (0, 0, 0), 5, cv2.LINE_AA)
            cv2.putText(img, "cue ball after", label_pos, cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        CUE_TO_LANDING_COLOR, 2, cv2.LINE_AA)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cv2.imwrite(out_path, img)
    return True
