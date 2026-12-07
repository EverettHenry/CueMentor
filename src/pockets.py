"""
Estimates the 6 pocket positions from the 4 detected table corners.

detect_table.py only gives us the 4 corners, not the 2 side pockets. We
don't have a full homography back to table-space from just 4 points plus
a perspective guess, so this uses a documented simplification: the 4
corner pockets are approximated as the detected corners themselves (and,
per the Milestone 2 finding, those are already biased inward by roughly
the real pocket radius -- which happens to land close to the true pocket
center rather than the rail's outer corner). The 2 side pockets are
approximated as the pixel-space midpoint of each long rail (TL-BL and
TR-BR).

This is a known approximation, not true perspective geometry: a side
pocket's real-world position does NOT project to the exact pixel
midpoint between two corners under perspective. The error is small for
our purposes (identifying roughly which pocket a path is aimed at), but
it is a documented simplification, not a claimed exact position.
"""
import numpy as np


def estimate_pockets(corners):
    """corners: [TL, TR, BR, BL] as given by detect_table.py."""
    tl, tr, br, bl = [np.array(c, dtype=float) for c in corners]
    left_side_mid = (tl + bl) / 2
    right_side_mid = (tr + br) / 2
    return {
        "TL": tl.tolist(), "TR": tr.tolist(),
        "BR": br.tolist(), "BL": bl.tolist(),
        "LEFT_SIDE": left_side_mid.tolist(),
        "RIGHT_SIDE": right_side_mid.tolist(),
    }
