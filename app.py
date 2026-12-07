"""
CueMentor — desktop app shell (Milestone 3, recommendation engine added
in Milestone 4).

Platform change (per direct instruction): this is now a COMPUTER app, not
an Android app. No tkinter is available in this environment, and a native
GUI toolkit choice would be a bigger commitment to lock in this early.
Instead this runs as a small local Flask app: `python3 app.py` starts a
server on localhost only, and you open it in your own browser. Nothing
leaves the machine -- this is NOT a hosted web service, it's a local
desktop app whose UI happens to be rendered by a browser (a common,
simple pattern for small Python desktop tools). NFR-01 (on-device, no
server dependency) is unaffected: there is no remote server anywhere in
this, just a loopback-only process.

Scope cuts applied, per direct instruction (cumulative across milestones):
- 9-ball removed. 8-ball only, going forward (Milestone 3).
- The optional after-shot photo / outcome-analysis feature is removed
  entirely. This also means the "Outcome Analysis" architectural
  component and FR-15/16/18 are no longer part of the system -- there is
  now only ONE photo per session, not an optional second one (Milestone 3).
- Skill tiers (Beginner/Intermediate/Advanced) and the offense/defense
  fallback choice are removed. The app always attempts exactly ONE
  recommended shot, or states a plain-language reason it couldn't
  (Milestone 4).

This app wires together the full pipeline built so far: table detection
+ ball detection/classification + 8-ball legal-target rules + single-shot
recommendation (pocket estimation, difficulty/payoff scoring, and a
path-obstruction check). See README.md's Milestone 4 section for the
honest, checked-by-hand status of the recommendation engine on real
photos, including a known real-photo case where it correctly finds no
makeable shot rather than forcing one.
"""
import os
import sys
import json
import math
import time
import traceback
from flask import Flask, abort, request, render_template_string, send_from_directory

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
from detect_table import detect_table  # noqa: E402
from detect_balls import detect_balls  # noqa: E402
from table_setup import (  # noqa: E402
    CORNER_NAMES, POINT_LABELS, estimate_setup_pockets, recommend_with_setup,
)
from shot_overlay import draw_shot_overlay  # noqa: E402

APP_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(APP_DIR, "app_uploads")
RESULT_DIR = os.path.join(APP_DIR, "app_results")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(RESULT_DIR, exist_ok=True)

app = Flask(__name__)

PAGE = """
<!doctype html>
<html>
<head>
  <title>CueMentor (desktop, dev build)</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 900px; margin: 40px auto; color: #222; }
    h1 { margin-bottom: 4px; }
    .sub { color: #666; margin-bottom: 24px; }
    .card { border: 1px solid #ddd; border-radius: 8px; padding: 20px; margin-bottom: 20px; }
    .warn { background: #fff8e1; border-color: #e6c200; }
    .fail { background: #fde8e8; border-color: #c0392b; }
    .pass { background: #e8f8ee; border-color: #2e7d32; }
    img { max-width: 100%; border: 1px solid #ccc; border-radius: 4px; }
    table { border-collapse: collapse; width: 100%; }
    td, th { border: 1px solid #ddd; padding: 6px 10px; text-align: left; font-size: 14px; }
    button { padding: 8px 16px; font-size: 15px; }
    .editor-wrap { position: relative; display: inline-block; max-width: 100%; }
    .editor-wrap img { display: block; max-width: 100%; cursor: crosshair; }
    .ball-marker {
      position: absolute; width: 22px; height: 22px; margin-left: -11px; margin-top: -11px;
      border-radius: 50%; border: 2px solid red; background: rgba(255,0,0,0.15);
      display: flex; align-items: center; justify-content: center; padding: 0;
    }
    .ball-marker button {
      width: 100%; height: 100%; border: none; background: transparent; color: #a00;
      font-weight: bold; font-size: 13px; padding: 0; cursor: pointer; line-height: 1;
    }
    .inline-form { display: inline; }
    .row-form select, .row-form input[type=text] { font-size: 13px; padding: 2px 4px; }
    #add-ball-card { display: none; }
    #setup-photo { width: 100%; box-sizing: border-box; border: 0; }
    #setup-preview { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
    #setup-preview polygon { stroke: #ffdd57; stroke-width: 3; fill: none; vector-effect: non-scaling-stroke; }
    #setup-preview circle { fill: #ff52e0; stroke: white; stroke-width: 2; vector-effect: non-scaling-stroke; }
    .setup-fields input { width: 7em; }
    .setup-actions { display: flex; flex-wrap: wrap; gap: 8px; }
  </style>
  <script>
    function previewTableSetup() {
      const form = document.getElementById('table-setup');
      const preview = document.getElementById('setup-preview');
      const corners = [];
      preview.replaceChildren();
      for (const row of form.querySelectorAll('[data-point]')) {
        const [x, y] = row.querySelectorAll('input');
        const point = x.value && y.value ? [x.value, y.value] : row.dataset.default.split(',');
        if (point.length !== 2) continue;
        if (row.dataset.point.startsWith('corner_')) {
          corners.push(point.join(','));
        } else {
          const marker = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
          marker.setAttribute('cx', point[0]);
          marker.setAttribute('cy', point[1]);
          marker.setAttribute('r', preview.viewBox.baseVal.width / 120);
          preview.append(marker);
        }
      }
      if (corners.length === 4) {
        const outline = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
        outline.setAttribute('points', corners.join(' '));
        preview.prepend(outline);
      }
    }

    function placeSetupPoint(event, width, height) {
      const rect = event.currentTarget.getBoundingClientRect();
      const point = document.getElementById('setup-point').value;
      const form = document.getElementById('table-setup');
      form.elements[point + '_x'].value = Math.min(width - 1, Math.max(0,
        Math.round((event.clientX - rect.left) * width / rect.width)));
      form.elements[point + '_y'].value = Math.min(height - 1, Math.max(0,
        Math.round((event.clientY - rect.top) * height / rect.height)));
      previewTableSetup();
    }

    function placeNewBall(evt, naturalW, naturalH) {
      var img = evt.currentTarget;
      var rect = img.getBoundingClientRect();
      var relX = (evt.clientX - rect.left) / rect.width;
      var relY = (evt.clientY - rect.top) / rect.height;
      document.getElementById('new_x').value = Math.round(relX * naturalW);
      document.getElementById('new_y').value = Math.round(relY * naturalH);
      document.getElementById('add-ball-card').style.display = 'block';
      document.getElementById('add-ball-card').scrollIntoView({behavior: 'smooth', block: 'nearest'});
    }
  </script>
</head>
<body>
  <h1>CueMentor (desktop, dev build)</h1>
  <div class="sub">
    8-ball only, one photo per session -- no after-shot photo, no skill tiers,
    always exactly one recommended shot.
  </div>

  <div class="card">
    <form action="/analyze" method="post" enctype="multipart/form-data">
      <p>Pick a before-shot photo (whole table in frame, taken from the midpoint of one long rail):</p>
      <input type="file" name="photo" accept="image/*" required>
      <p>Your group:
        <select name="group">
          <option value="open">Open (not yet determined)</option>
          <option value="solids">Solids</option>
          <option value="stripes">Stripes</option>
        </select>
      </p>
      <button type="submit">Analyze</button>
    </form>
  </div>

  {% if result %}
  <div class="card {{ 'pass' if result.symmetry_pass else ('warn' if result.quad_found else 'fail') }}">
    <h2>Table detection</h2>
    {% if result.quad_found %}
      <p>Quad found. Symmetry score: <b>{{ '%.3f' % result.symmetry.overall }}</b>
         ({{ 'PASS' if result.symmetry_pass else 'FAIL -- consider retaking from the rail midpoint' }})</p>
    {% else %}
      <p><b>No table boundary found.</b> {{ result.note or '' }}</p>
    {% endif %}
  </div>

  {% if result.image_size %}
  {% set width, height = result.image_size %}
  <div class="card" id="setup">
    <h2>Table setup</h2>
    {% if setup_error %}<p role="alert">{{ setup_error }}</p>{% endif %}
    <p>Enter the inside rail-to-rail measurements in inches. Use the directions as seen in the photo.
       Leave both measurements blank to score shots using the photo's scale.</p>
    <form id="table-setup" action="/edit_table/{{ result.run_id }}#setup" method="post" oninput="previewTableSetup()">
      <div class="setup-fields">
        <label>Left to right <input type="number" name="horizontal" min="1" max="500" step="any"
          value="{{ result.dimensions[0] if result.dimensions else '' }}"></label>
        <label>Top to bottom <input type="number" name="vertical" min="1" max="500" step="any"
          value="{{ result.dimensions[1] if result.dimensions else '' }}"></label>
      </div>
      <p><label>Point to move
        <select id="setup-point">
          {% for point in result.setup_points %}
            <option value="{{ point.key }}">{{ point.label }}</option>
          {% endfor %}
        </select>
      </label> Then click its location on the photo.</p>
      <div class="editor-wrap">
        <img id="setup-photo" src="/photo_file/{{ result.run_id }}" alt="Pool table photo for placing rail corners and pockets"
             onclick="placeSetupPoint(event, {{ width }}, {{ height }})">
        <svg id="setup-preview" viewBox="0 0 {{ width }} {{ height }}" preserveAspectRatio="none" aria-hidden="true"></svg>
      </div>
      <details class="setup-fields">
        <summary>Edit photo coordinates</summary>
        <p>Leave a coordinate pair blank to use the detected corner or estimated pocket. Enter X and Y in photo pixels.</p>
        <table>
          <tr><th>Point</th><th>X</th><th>Y</th></tr>
          {% for point in result.setup_points %}
          <tr data-point="{{ point.key }}" data-default="{{ point.default | join(',') }}">
            <th scope="row">{{ point.label }}</th>
            {% for axis, limit in [('x', width), ('y', height)] %}
              <td><input type="number" name="{{ point.key }}_{{ axis }}" min="0" max="{{ limit - 1 }}" step="any"
                         aria-label="{{ point.label }} {{ axis | upper }}"
                         value="{{ point.value[loop.index0] if point.value else '' }}"
                         placeholder="{{ point.default[loop.index0] | round(1) if point.default else '' }}"></td>
            {% endfor %}
          </tr>
          {% endfor %}
        </table>
      </details>
      <p class="setup-actions">
        <button type="submit">Apply table setup</button>
        <button type="submit" name="action" value="reset" formnovalidate>Reset table setup</button>
      </p>
    </form>
    <script>previewTableSetup();</script>
  </div>
  {% endif %}

  <div class="card">
    <h2>Detected balls ({{ result.ball_count }})</h2>
    <p><small>Click anywhere on the photo to add a ball there. Click the red &times; on a
       marker to remove that ball. Use the table below to relabel a ball the detector
       got wrong. Every change here re-runs the recommendation immediately.</small></p>
    <div class="editor-wrap">
      <img id="editor-img" src="/photo_file/{{ result.run_id }}"
           onclick="placeNewBall(event, {{ '%d' % result.image_size[0] if result.image_size else 0 }}, {{ '%d' % result.image_size[1] if result.image_size else 0 }})">
      {% if result.image_size %}
      {% for b in result.balls %}
      <div class="ball-marker" style="left: {{ '%.3f' % (100.0 * b.x / result.image_size[0]) }}%; top: {{ '%.3f' % (100.0 * b.y / result.image_size[1]) }}%;"
           title="{{ b.color_label }} ({{ b.kind_guess }})">
        <form class="inline-form" action="/edit_balls/{{ result.run_id }}" method="post" onsubmit="event.stopPropagation();">
          <input type="hidden" name="action" value="remove">
          <input type="hidden" name="ball_id" value="{{ b.id }}">
          <button type="submit" title="Remove this ball">&times;</button>
        </form>
      </div>
      {% endfor %}
      {% endif %}
    </div>

    <table>
      <tr><th>#</th><th>x</th><th>y</th><th>kind</th><th>label</th><th></th></tr>
      {% for b in result.balls %}
      <tr>
        <td>{{ loop.index }}</td><td>{{ b.x }}</td><td>{{ b.y }}</td>
        <form class="row-form" action="/edit_balls/{{ result.run_id }}" method="post">
          <input type="hidden" name="action" value="update">
          <input type="hidden" name="ball_id" value="{{ b.id }}">
          <td>
            <select name="kind_guess">
              <option value="cue" {{ 'selected' if b.kind_guess == 'cue' }}>cue ball</option>
              <option value="solid_or_8" {{ 'selected' if b.kind_guess == 'solid_or_8' }}>8-ball</option>
              <option value="solid" {{ 'selected' if b.kind_guess == 'solid' }}>solid</option>
              <option value="stripe" {{ 'selected' if b.kind_guess == 'stripe' }}>stripe</option>
              <option value="uncertain" {{ 'selected' if b.kind_guess == 'uncertain' }}>uncertain</option>
            </select>
          </td>
          <td><input type="text" name="color_label" value="{{ b.color_label }}" size="18"></td>
          <td><button type="submit">Save</button></td>
        </form>
      </tr>
      {% endfor %}
    </table>
  </div>

  <div class="card" id="add-ball-card">
    <h3>Add a ball</h3>
    <form action="/edit_balls/{{ result.run_id }}" method="post">
      <input type="hidden" name="action" value="add">
      x: <input type="number" id="new_x" name="x" required>
      y: <input type="number" id="new_y" name="y" required>
      r: <input type="number" name="r" value="25" required>
      kind:
      <select name="kind_guess">
        <option value="cue">cue ball</option>
        <option value="solid_or_8">8-ball</option>
        <option value="solid" selected>solid</option>
        <option value="stripe">stripe</option>
      </select>
      label: <input type="text" name="color_label" placeholder="e.g. red" value="manually added">
      <button type="submit">Add ball</button>
    </form>
  </div>

  <div class="card {{ 'pass' if result.recommendation and result.recommendation.shot else 'warn' }}">
    <h2 id="recommendation">Recommended shot</h2>
    <form action="{{ url_for('edit_group', run_id=result.run_id) }}#recommendation" method="post">
      <label for="result-group">Your group</label>
      <select id="result-group" name="group">
        <option value="open" {{ 'selected' if result.group == 'open' }}>Open (not yet determined)</option>
        <option value="solids" {{ 'selected' if result.group == 'solids' }}>Solids</option>
        <option value="stripes" {{ 'selected' if result.group == 'stripes' }}>Stripes</option>
      </select>
      <button type="submit">Update group</button>
    </form>
    {% if result.recommendation and result.recommendation.shot %}
    <img src="/result_file/{{ result.run_id }}/shot_overlay.png?v={{ result.version }}"
         alt="Shot overlay: arrow from cue ball to target ball, and to the pocket it's aimed at">
    <p><small>Orange arrow: cue ball &rarr; target ball. Magenta arrow + circle:
       {{ 'target ball' if result.recommendation.shot_type == 'defensive' else 'the pocket' }} it's aimed toward.
       {% if result.recommendation.shot_type == 'defensive' %}Green arrow: where the cue ball is projected to land after contact.{% endif %}</small></p>
    {% endif %}
    {% if result.recommendation and result.recommendation.shot and result.recommendation.shot_type == 'offensive' %}
      {% set s = result.recommendation.shot %}
      <p><b>Offensive shot.</b> Pot the <b>{{ s.target_group }}</b> ball at ({{ s.target_ball.x }}, {{ s.target_ball.y }})
         into the <b>{{ s.pocket_name }}</b> pocket.</p>
      <p>Cut angle: {{ '%.1f' % s.cut_angle_deg }}&deg; &nbsp;|&nbsp;
         Difficulty: {{ '%.3f' % s.difficulty_score }} (0=easiest, 1=at the makeable limit)
         {% if s.payoff_score is not none %} &nbsp;|&nbsp; Payoff (next-shot difficulty): {{ '%.3f' % s.payoff_score }}{% endif %}</p>
    {% elif result.recommendation and result.recommendation.shot and result.recommendation.shot_type == 'defensive' %}
      {% set s = result.recommendation.shot %}
      <p><b>No makeable offensive shot was found -- defensive (safety) shot instead.</b></p>
      <p>Contact the <b>{{ s.target_group }}</b> ball at ({{ s.target_ball.x }}, {{ s.target_ball.y }}),
         aiming roughly toward <b>{{ s.aim_direction_pocket }}</b> (not trying to pot it -- see note below).</p>
      <p>Projected cue-ball landing spot after contact: ({{ '%.0f' % s.projected_cue_landing[0] }}, {{ '%.0f' % s.projected_cue_landing[1] }})</p>
      <p>Estimated difficulty of the opponent's best next shot from there:
         {% if s.opponent_best_next_difficulty is not none %}{{ '%.3f' % s.opponent_best_next_difficulty }} (0=easy for them, 1=at their makeable limit){% else %}n/a -- no opponent target ball visible{% endif %}</p>
      <p><small>Defensive shots are a simplified heuristic: it does not model rail cushions, spin,
         or snookering, and only samples 6 discrete aim directions (via the 6 pockets) rather than
         a continuous aim angle. See README.md.</small></p>
    {% elif result.recommendation %}
      <p>{{ result.recommendation.reason }}</p>
    {% else %}
      <p>No cue ball found -- can't compute a recommendation without one.</p>
    {% endif %}
  </div>
  {% endif %}

  <div class="card">
    <small>
      Known limitations in this build: corner-pocket overlap biases detected table corners
      inward by roughly the pocket radius; stripe/solid color classification can still
      misfire near hue-bucket boundaries; a badly occluded rail can fail to produce a
      4-point table quad at all (you'll see "no table boundary found" above). None of
      these are hidden -- see README.md.
    </small>
  </div>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(PAGE, result=None)


def _run_dir(run_id):
    return os.path.join(RESULT_DIR, run_id)


def _load_state(run_id):
    with open(os.path.join(_run_dir(run_id), "summary.json")) as fh:
        return json.load(fh)


def _save_state(run_id, state):
    with open(os.path.join(_run_dir(run_id), "summary.json"), "w") as fh:
        json.dump(state, fh, indent=2)


SHOT_OVERLAY_FILENAME = "shot_overlay.png"


def _recompute_recommendation(run_id, table_result, balls, group, photo_filename, setup=None):
    """
    Shared by initial analysis and result edits -- re-running this after every manual
    ball edit (not just at initial detection time) is the whole point of
    letting someone correct the detector by hand: a manually added/removed/
    relabeled ball should immediately change the recommended shot, not just
    the ball list on screen.

    Also (re-)draws the shot-overlay image -- the arrow from cue ball to
    target ball, and the pocket (or aim direction) it's headed toward --
    on every call, so a manual ball edit that changes the recommendation
    also immediately updates the picture, not just the text description.
    """
    overlay_path = os.path.join(_run_dir(run_id), SHOT_OVERLAY_FILENAME)
    # Always start from a clean slate: if this recompute ends up with no
    # shot (or errors out), any overlay drawn for a PREVIOUS shot must not
    # keep being shown as if it still applied.
    if os.path.exists(overlay_path):
        os.remove(overlay_path)

    setup = setup or {}
    corners = setup.get("corners", table_result.get("corners"))
    if not balls or not corners:
        return None
    cue = next((b for b in balls if b.get("kind_guess") == "cue"), None)
    if cue is None:
        return None
    try:
        recommendation = recommend_with_setup(
            (cue["x"], cue["y"]), balls, corners, group, setup,
        )
    except Exception as e:
        traceback.print_exc()
        return {"shot": None, "reason": f"recommendation error: {e}"}

    shot = recommendation.get("shot")
    if shot is not None:
        photo_path = os.path.join(_run_dir(run_id), photo_filename)
        try:
            draw_shot_overlay(photo_path, (cue["x"], cue["y"]), shot,
                               recommendation.get("shot_type"), overlay_path)
        except Exception:
            # Drawing the overlay is a nice-to-have on top of the text
            # recommendation, which is the part that actually matters --
            # never let a drawing bug take down the whole response.
            traceback.print_exc()
    return recommendation


@app.route("/analyze", methods=["POST"])
def analyze():
    f = request.files["photo"]
    group = request.form.get("group", "open")
    run_id = str(int(time.time() * 1000))
    run_dir = _run_dir(run_id)
    os.makedirs(run_dir, exist_ok=True)

    # Keep the extension so the browser can render it back via /photo_file
    # (the editor overlay below needs to display the ORIGINAL photo, not
    # just the already-annotated balls_debug.png, so a person can still see
    # real ball colors/numbers while correcting the detector).
    ext = os.path.splitext(f.filename)[1] or ".jpg"
    photo_filename = f"source{ext}"
    photo_path = os.path.join(run_dir, photo_filename)
    f.save(photo_path)

    try:
        table_result = detect_table(photo_path, run_dir)
    except Exception as e:
        # Mirrors the fix we just made to symmetry_score itself: this route
        # should never 500 just because one photo is geometrically ugly.
        table_result = {"quad_found": False, "note": f"detection error: {e}"}
        traceback.print_exc()

    ball_result = {"ball_count": 0, "balls": []}
    if table_result.get("quad_found") and table_result.get("corners"):
        try:
            ball_result = detect_balls(photo_path, table_result["corners"], run_dir)
        except Exception as e:
            ball_result = {"ball_count": 0, "balls": [], "note": f"ball detection error: {e}"}
            traceback.print_exc()

    # Every ball gets a stable id, assigned once here and never reused or
    # reassigned by index afterward -- the manual editor below (add/remove/
    # relabel) needs something that still identifies "the same ball" even
    # after other balls are removed and the list is no longer contiguous.
    next_id = 1
    for b in ball_result.get("balls", []):
        b["id"] = next_id
        next_id += 1

    recommendation = _recompute_recommendation(
        run_id, table_result, ball_result.get("balls", []), group, photo_filename)

    state = {
        "table": table_result,
        "balls": ball_result,
        "recommendation": recommendation,
        "group": group,
        "photo_filename": photo_filename,
        "next_id": next_id,
        "version": 1,
    }
    _save_state(run_id, state)

    return _render_run(run_id, state)


def _render_run(run_id, state, setup_error=None):
    setup = state.get("setup", {})
    detected = state["table"].get("corners") or []
    corners = setup.get("corners", detected)
    corner_edits = setup.get("corner_edits", {})
    pocket_edits = setup.get("pockets", {})
    defaults = estimate_setup_pockets(corners, setup.get("dimensions")) if corners else {}
    points = [
        {"key": f"corner_{name}", "label": f"{POINT_LABELS[name]} rail corner",
         "default": detected[index] if detected else [], "value": corner_edits.get(name)}
        for index, name in enumerate(CORNER_NAMES)
    ]
    points.extend(
        {"key": f"pocket_{name}", "label": f"{POINT_LABELS[name]} pocket",
         "default": defaults.get(name, []), "value": pocket_edits.get(name)}
        for name in POINT_LABELS
    )
    result = {
        **state["table"], **state["balls"], "run_id": run_id,
        "recommendation": state["recommendation"], "group": state["group"],
        "version": state["version"], "dimensions": setup.get("dimensions"),
        "setup_points": points,
    }
    return render_template_string(PAGE, result=result, setup_error=setup_error)


def _form_pair(form, fields, label, minimum, maxima):
    raw = [form.get(field, "").strip() for field in fields]
    if not any(raw):
        return None
    try:
        values = [float(value) for value in raw]
        if all(math.isfinite(value) and minimum <= value <= maximum
               for value, maximum in zip(values, maxima)):
            return values
    except ValueError:
        pass
    raise ValueError(f"Enter two valid values for {label}.")


def _read_table_setup(form, table):
    width, height = table["image_size"]
    dimensions = _form_pair(form, ("horizontal", "vertical"), "the table dimensions", 1, (500, 500))
    setup = {}
    for kind, names in (("corner", CORNER_NAMES), ("pocket", POINT_LABELS)):
        edits = {}
        for name in names:
            point = _form_pair(form, (f"{kind}_{name}_x", f"{kind}_{name}_y"),
                               f"{POINT_LABELS[name].lower()} {kind}", 0, (width - 1, height - 1))
            if point is not None:
                edits[name] = point
        if edits:
            setup["corner_edits" if kind == "corner" else "pockets"] = edits

    detected = dict(zip(CORNER_NAMES, table.get("corners") or []))
    detected.update(setup.get("corner_edits", {}))
    if len(detected) != 4:
        raise ValueError("Place all four rail corners before applying table setup.")
    if "corner_edits" in setup:
        corners = [detected[name] for name in CORNER_NAMES]
        for i, (ax, ay) in enumerate(corners):
            bx, by = corners[(i + 1) % 4]
            cx, cy = corners[(i + 2) % 4]
            if (bx - ax) * (cy - by) - (by - ay) * (cx - bx) <= 1:
                raise ValueError("Place the four rail corners in order around the table.")
        setup["corners"] = corners
    if dimensions:
        setup["dimensions"] = dimensions
    return setup


def _refresh_run(run_id, state):
    state["recommendation"] = _recompute_recommendation(
        run_id, state["table"], state["balls"]["balls"], state["group"],
        state["photo_filename"], state.get("setup"),
    )
    state["version"] = state.get("version", 1) + 1
    _save_state(run_id, state)
    return _render_run(run_id, state)


@app.route("/edit_table/<run_id>", methods=["POST"])
def edit_table(run_id):
    state = _load_state(run_id)
    if request.form.get("action") == "reset":
        state.pop("setup", None)
    else:
        if not state["table"].get("image_size"):
            return _render_run(run_id, state, "The photo could not be read."), 400
        try:
            state["setup"] = _read_table_setup(request.form, state["table"])
        except ValueError as error:
            return _render_run(run_id, state, str(error)), 400
    return _refresh_run(run_id, state)


@app.route("/edit_group/<run_id>", methods=["POST"])
def edit_group(run_id):
    group = request.form.get("group")
    if group not in ("open", "solids", "stripes"):
        abort(400, description="Select Open, Solids, or Stripes.")
    state = _load_state(run_id)
    state["group"] = group
    return _refresh_run(run_id, state)


@app.route("/edit_balls/<run_id>", methods=["POST"])
def edit_balls(run_id):
    state = _load_state(run_id)
    table_result = state["table"]
    balls = state["balls"].setdefault("balls", [])
    action = request.form.get("action")

    if action == "remove":
        ball_id = int(request.form["ball_id"])
        balls[:] = [b for b in balls if b.get("id") != ball_id]

    elif action == "update":
        ball_id = int(request.form["ball_id"])
        for b in balls:
            if b.get("id") == ball_id:
                b["kind_guess"] = request.form.get("kind_guess", b["kind_guess"])
                b["color_label"] = request.form.get("color_label", b["color_label"])
                # A manual correction is deliberate, so it should never get
                # silently overridden by the cue/8-ball dedupe tiebreak the
                # way two auto-detected candidates can (see
                # detect_balls._dedupe_cue_and_eight) -- mark it maximum
                # confidence so it always wins that tiebreak if it recurs.
                b["wb_confidence"] = 99
                break

    elif action == "add":
        new_ball = {
            "id": state.get("next_id", 1),
            "x": int(request.form["x"]),
            "y": int(request.form["y"]),
            "r": int(request.form.get("r", 25) or 25),
            "color_label": request.form.get("color_label", "manually added"),
            "kind_guess": request.form.get("kind_guess", "solid"),
            "hsv": [0.0, 0.0, 0.0],
            "wb_confidence": 99,
        }
        balls.append(new_ball)
        state["next_id"] = state.get("next_id", 1) + 1

    # A person can only manually mark one ball as "cue ball" / "8-ball" at a
    # time in this editor (each edit is a single row's dropdown), but two
    # could still end up double-marked across separate edits -- enforce the
    # same "at most one of each" rule the auto-detector itself follows,
    # keeping whichever was edited/added most recently (highest id).
    for kind in ("cue", "solid_or_8"):
        matches = [b for b in balls if b.get("kind_guess") == kind]
        if len(matches) > 1:
            keep = max(matches, key=lambda b: b["id"])
            for b in matches:
                if b is not keep:
                    b["kind_guess"] = "uncertain"
                    b["color_label"] += " (demoted: only one {} allowed)".format(
                        "cue ball" if kind == "cue" else "8-ball"
                    )

    state["balls"]["ball_count"] = len(balls)
    return _refresh_run(run_id, state)


@app.route("/result_file/<run_id>/<path:filename>")
def result_file(run_id, filename):
    return send_from_directory(_run_dir(run_id), filename)


@app.route("/photo_file/<run_id>")
def photo_file(run_id):
    state = _load_state(run_id)
    return send_from_directory(_run_dir(run_id), state["photo_filename"])


if __name__ == "__main__":
    print("CueMentor desktop dev build -- open http://127.0.0.1:5000 in your browser")
    app.run(host="127.0.0.1", port=5000, debug=False)
