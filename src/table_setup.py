"""Apply optional table measurements while keeping the overlay in photo pixels."""

import cv2
import numpy as np

from pockets import estimate_pockets
from recommend import generate_recommendation

CORNER_NAMES = ("TL", "TR", "BR", "BL")
POINT_LABELS = {
    "TL": "Top left", "TR": "Top right", "BR": "Bottom right", "BL": "Bottom left",
    "LEFT_SIDE": "Left side", "RIGHT_SIDE": "Right side",
}
# Keep the existing scoring thresholds in pixel-like units. An 8-foot
# playing surface is roughly 1,800 units long at this scale.
UNITS_PER_INCH = 20
BALL_RADIUS_INCHES = 1.125


def _rectangle(dimensions):
    horizontal, vertical = (value * UNITS_PER_INCH for value in dimensions)
    return np.float32([[0, 0], [horizontal, 0], [horizontal, vertical], [0, vertical]])


def _project(point, matrix):
    return cv2.perspectiveTransform(np.float64([[point]]), matrix)[0, 0].tolist()


def estimate_setup_pockets(corners, dimensions):
    if dimensions is None:
        return estimate_pockets(corners)
    rectangle = _rectangle(dimensions)
    to_photo = cv2.getPerspectiveTransform(rectangle, np.float32(corners))
    return {name: _project(point, to_photo) for name, point in estimate_pockets(rectangle).items()}


def recommend_with_setup(cue, balls, corners, group, setup):
    dimensions = setup.get("dimensions")
    if dimensions is None:
        pockets = estimate_pockets(corners)
        pockets.update(setup.get("pockets", {}))
        return generate_recommendation(cue, balls, corners, group, pockets=pockets)

    rectangle = _rectangle(dimensions)
    photo_corners = np.float32(corners)
    to_table = cv2.getPerspectiveTransform(photo_corners, rectangle)
    to_photo = cv2.getPerspectiveTransform(rectangle, photo_corners)

    table_pockets = estimate_pockets(rectangle)
    for name, point in setup.get("pockets", {}).items():
        table_pockets[name] = _project(point, to_table)
    table_balls = []
    for ball in balls:
        x, y = _project((ball["x"], ball["y"]), to_table)
        table_balls.append(dict(ball, x=x, y=y))

    result = generate_recommendation(
        _project(cue, to_table), table_balls, rectangle, group,
        BALL_RADIUS_INCHES * UNITS_PER_INCH, pockets=table_pockets,
    )
    shot = result.get("shot")
    if shot:
        target = shot["target_ball"]
        shot["target_ball"] = balls[table_balls.index(target)]
        for field in ("pocket_pos", "aim_pocket_pos", "projected_cue_landing"):
            if field in shot:
                shot[field] = _project(shot[field], to_photo)
        if "total_distance" in shot:
            shot["total_distance"] /= UNITS_PER_INCH
            shot["distance_unit"] = "inches"
    return result
