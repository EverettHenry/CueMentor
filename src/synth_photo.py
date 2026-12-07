"""
CueMentor prototype — synthetic test photo generator.

We don't yet have a real photo that conforms to FR-04 (midpoint of one
long rail, whole table in frame). Rather than guess at that, this script
renders a synthetic photo where the capture geometry is set EXACTLY
right by construction, with every ball's true table position and pixel
position recorded as ground truth. This lets us test whether the
detection pipeline's math is correct, independent of real-world photo
quality (lighting, focus, hand/cue intrusions, etc. are a separate,
already-identified problem — see README).

This is clearly synthetic, not a real photo, and is only useful for
validating geometry/detection logic, not for anything about how a real
phone camera or real lighting behaves.
"""
import cv2
import numpy as np
import json
import os
import random

random.seed(7)

W, H = 2000, 1500

# Near (bottom, closer to camera) and far (top) rail corners of the
# PLAYING SURFACE, chosen to be an exactly symmetric trapezoid centered
# in the frame (deliberately satisfying FR-04 / the symmetry check),
# with the near rail wider than the far rail (correct perspective: the
# camera is at the midpoint of the near long rail, tilted down the table).
TL = np.array([650, 480], dtype=np.float32)
TR = np.array([1350, 480], dtype=np.float32)
BR = np.array([1830, 1310], dtype=np.float32)
BL = np.array([170, 1310], dtype=np.float32)
PLAY_CORNERS = np.array([TL, TR, BR, BL], dtype=np.float32)

# Unit square (u,v): u=0 left rail .. u=1 right rail, v=0 far end .. v=1 near end
UNIT_SQUARE = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
H_MAT = cv2.getPerspectiveTransform(UNIT_SQUARE, PLAY_CORNERS)


def to_px(u, v):
    pt = cv2.perspectiveTransform(np.array([[[u, v]]], dtype=np.float32), H_MAT)
    return pt[0, 0]


def ball_radius(v):
    # Balls closer to camera (v near 1) render larger than far balls (v near 0),
    # matching the real photo's observed ~18-45px range.
    return 22 + (50 - 22) * v


FELT_HUE_BGR = (210, 150, 40)   # a saturated blue, matching the real photo's felt
RAIL_BGR = (35, 55, 85)         # dark brown wood tone
FLOOR_BGR = (40, 40, 42)        # dark gray floor/background

BALLS = [
    # (label, u, v, kind, color_bgr)
    ("CUE", 0.50, 0.82, "cue", (240, 240, 240)),
    ("8",   0.58, 0.30, "solid", (20, 20, 20)),
    ("1",   0.30, 0.60, "solid", (30, 200, 230)),   # yellow
    ("2",   0.72, 0.55, "solid", (210, 90, 20)),    # blue
    ("3",   0.42, 0.40, "solid", (40, 40, 210)),    # red
    ("9",   0.20, 0.32, "stripe", (30, 200, 230)),  # yellow stripe
    ("10",  0.80, 0.37, "stripe", (210, 90, 20)),   # blue stripe
    ("11",  0.55, 0.66, "stripe", (40, 40, 210)),   # red stripe
    ("14",  0.25, 0.75, "stripe", (150, 60, 160)),  # purple stripe
]

POCKETS_UV = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0.5), (1, 0.5)]


def draw_scene():
    img = np.full((H, W, 3), FLOOR_BGR, dtype=np.uint8)

    # A second, smaller blue-felt table patch in the far background, to
    # keep stress-testing "pick the largest/nearest table" logic.
    cv2.rectangle(img, (60, 60), (420, 230), RAIL_BGR, -1)
    cv2.rectangle(img, (90, 85), (390, 205), FELT_HUE_BGR, -1)

    # Rails: outset from the playing surface in table space, then warp.
    rail_uv = np.array([[-0.09, -0.12], [1.09, -0.12], [1.09, 1.12], [-0.09, 1.12]], dtype=np.float32)
    rail_px = np.array([to_px(u, v) for (u, v) in rail_uv], dtype=np.int32)
    cv2.fillPoly(img, [rail_px], RAIL_BGR)

    # Playing surface (felt).
    play_px = np.array([to_px(u, v) for (u, v) in UNIT_SQUARE], dtype=np.int32)
    cv2.fillPoly(img, [play_px], FELT_HUE_BGR)

    # Pockets.
    pocket_px = []
    for (u, v) in POCKETS_UV:
        p = to_px(u, v)
        r = int(32 + 10 * v)
        cv2.circle(img, tuple(p.astype(int)), r, (10, 10, 10), -1)
        pocket_px.append({"u": u, "v": v, "x": float(p[0]), "y": float(p[1]), "r": r})

    # Balls.
    ball_records = []
    for (label, u, v, kind, color) in BALLS:
        p = to_px(u, v)
        r = ball_radius(v)
        cx, cy = int(round(p[0])), int(round(p[1]))
        ri = int(round(r))

        cv2.circle(img, (cx, cy), ri, color, -1)
        if kind == "stripe":
            band_h = max(3, int(ri * 0.62))
            cv2.rectangle(img, (cx - ri, cy - band_h // 2), (cx + ri, cy + band_h // 2), (235, 235, 235), -1)
            cv2.circle(img, (cx, cy), ri, color, 2)  # re-stroke edge so band doesn't bleed past circle
            mask = np.zeros((H, W), dtype=np.uint8)
            cv2.circle(mask, (cx, cy), ri, 255, -1)
            band = np.zeros((H, W), dtype=np.uint8)
            cv2.rectangle(band, (cx - ri, cy - band_h // 2), (cx + ri, cy + band_h // 2), 255, -1)
            keep = cv2.bitwise_and(mask, cv2.bitwise_not(band))
            img[keep == 0] = img[keep == 0]  # no-op, band already drawn; kept for clarity
        cv2.circle(img, (cx, cy), ri, (15, 15, 15), 2)  # edge outline for contrast
        cv2.putText(img, label, (cx - 10, cy + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)

        ball_records.append({
            "label": label, "kind": kind, "u": u, "v": v,
            "x": float(cx), "y": float(cy), "r": float(ri),
            "color_bgr": list(color),
        })

    return img, {
        "image_size": [W, H],
        "play_corners_px": {"TL": TL.tolist(), "TR": TR.tolist(), "BR": BR.tolist(), "BL": BL.tolist()},
        "pockets": pocket_px,
        "balls": ball_records,
        "note": "Synthetic test image: exact ground truth, constructed to satisfy FR-04 (midpoint-of-rail, whole table in frame, symmetric trapezoid). Not a real photo.",
    }


if __name__ == "__main__":
    out_dir = "test_images"
    os.makedirs(out_dir, exist_ok=True)
    img, gt = draw_scene()
    cv2.imwrite(os.path.join(out_dir, "synthetic_midpoint.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    with open(os.path.join(out_dir, "synthetic_midpoint_ground_truth.json"), "w") as f:
        json.dump(gt, f, indent=2)
    print("wrote", os.path.join(out_dir, "synthetic_midpoint.jpg"))
