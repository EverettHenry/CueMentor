"""
Runs the full pipeline (table detection -> ball detection -> recommendation)
over every photo in test_images/, for all three group assignments,
and prints an honest status table. No visual rendering here -- just the
raw pipeline outputs, so results can be trusted at face value (this is the
"run everything together after all changes" regression check, not a
substitute for the earlier visual/pixel-level verification already done
on individual fixes).
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from detect_table import detect_table
from detect_balls import detect_balls
from recommend import generate_recommendation

BATCH_DIR = os.path.join(os.path.dirname(__file__), "..", "test_images")


def guess_cue(balls):
    cue_candidates = [b for b in balls if b.get("kind_guess") == "cue"]
    return (cue_candidates[0]["x"], cue_candidates[0]["y"]) if cue_candidates else None


def main():
    photos = sorted(glob.glob(os.path.join(BATCH_DIR, "*.jpg")))
    print(f"{len(photos)} photos in batch\n")

    out_dir = "/tmp/run_batch_debug"
    os.makedirs(out_dir, exist_ok=True)

    rows = []
    for path in photos:
        name = os.path.basename(path)
        table_result = detect_table(path, out_dir)
        if not table_result.get("corners"):
            rows.append((name, "TABLE DETECTION FAILED", "-", "-", "-"))
            continue
        corners = table_result["corners"]
        isolation_used = table_result.get("isolation_erode_used")

        ball_result = detect_balls(path, corners, out_dir)
        balls = ball_result.get("balls", [])
        cue_pos = guess_cue(balls)
        n_balls = len(balls)
        n_cue = sum(1 for b in balls if b.get("kind_guess") == "cue")
        n_eight = sum(1 for b in balls if b.get("kind_guess") == "solid_or_8" or "8-ball" in b.get("color_label", ""))

        if cue_pos is None:
            rows.append((name, f"table ok (iso={isolation_used}), {n_balls} balls", "NO CUE BALL FOUND", "-", "-"))
            continue

        per_group = {}
        for group in ("open", "solids", "stripes"):
            rec = generate_recommendation(cue_pos, balls, corners, group)
            st = rec.get("shot_type")
            if rec["shot"] is None:
                per_group[group] = "NONE"
            else:
                per_group[group] = st

        rows.append((
            name,
            f"table ok (iso={isolation_used}), {n_balls} balls, cue_count={n_cue}, eight_count={n_eight}",
            per_group["open"],
            per_group["solids"],
            per_group["stripes"],
        ))

    header = f"{'photo':<14}{'detection summary':<55}{'open':<12}{'solids':<12}{'stripes':<12}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(f"{r[0]:<14}{r[1]:<55}{r[2]:<12}{r[3]:<12}{r[4]:<12}")


if __name__ == "__main__":
    main()
