"""
Compares detect_table.py / detect_balls.py output against the known
ground truth recorded by synth_photo.py, for the synthetic conforming
test image only (a real photo has no ground truth to compare against).
"""
import json
import numpy as np
import sys


def main(gt_path, table_result_path, ball_result_path):
    with open(gt_path) as f:
        gt = json.load(f)
    with open(table_result_path) as f:
        table_result = json.load(f)
    with open(ball_result_path) as f:
        ball_result = json.load(f)

    print("=== Table corner accuracy (pixels) ===")
    gt_corners = gt["play_corners_px"]
    labels = ["TL", "TR", "BR", "BL"]
    detected = table_result["corners"]
    for label, det in zip(labels, detected):
        truth = np.array(gt_corners[label])
        err = np.linalg.norm(np.array(det) - truth)
        print(f"  {label}: truth={truth.tolist()} detected={det} error={err:.1f}px")

    print()
    print("=== Symmetry check ===")
    print(f"  overall score: {table_result['symmetry']['overall']:.3f} "
          f"(pass threshold 0.85) -> {'PASS' if table_result['symmetry_pass'] else 'FAIL'}")
    print("  (ground truth trapezoid was constructed to be symmetric, so this should PASS)")

    print()
    print("=== Ball detection accuracy ===")
    gt_balls = gt["balls"]
    det_balls = ball_result["balls"]
    used = set()
    matches = []
    for gb in gt_balls:
        gt_pt = np.array([gb["x"], gb["y"]])
        best_i, best_d = None, 1e9
        for i, db in enumerate(det_balls):
            if i in used:
                continue
            d = np.linalg.norm(np.array([db["x"], db["y"]]) - gt_pt)
            if d < best_d:
                best_d, best_i = d, i
        if best_i is not None and best_d < gb["r"] * 1.5:
            used.add(best_i)
            matches.append((gb, det_balls[best_i], best_d))
        else:
            matches.append((gb, None, None))

    found = sum(1 for _, d, _ in matches if d is not None)
    print(f"  {found} / {len(gt_balls)} ground-truth balls matched to a detection "
          f"(within 1.5x radius)")
    print(f"  {len(det_balls) - found} detections did not match any ground-truth ball "
          f"(false positives, if any)")
    print()
    for gb, db, dist in matches:
        if db is None:
            print(f"  MISSED  {gb['label']:>4} ({gb['kind']:<6}) truth=({gb['x']:.0f},{gb['y']:.0f})")
        else:
            print(f"  FOUND   {gb['label']:>4} ({gb['kind']:<6}) truth=({gb['x']:.0f},{gb['y']:.0f}) "
                  f"detected=({db['x']},{db['y']}) pos_error={dist:.1f}px "
                  f"color_label='{db['color_label']}'")


if __name__ == "__main__":
    gt_path = sys.argv[1] if len(sys.argv) > 1 else "test_images/synthetic_midpoint_ground_truth.json"
    table_result_path = sys.argv[2] if len(sys.argv) > 2 else "output_synth/table_detect_result.json"
    ball_result_path = sys.argv[3] if len(sys.argv) > 3 else "output_synth/ball_detect_result.json"
    main(gt_path, table_result_path, ball_result_path)
