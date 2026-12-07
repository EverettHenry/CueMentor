# CueMentor

CueMentor helps casual 8-ball players choose a shot from a photo of the table. Upload a photo, select your group, and get a shot recommendation drawn on the original image. The app runs locally in a browser using Flask.

## Solution architecture

| Component | Responsibility |
| --- | --- |
| `app.py` | Serves the browser interface, handles photo uploads and manual corrections, and saves each analysis locally. |
| `src/detect_table.py`, `src/detect_balls.py` | Use OpenCV and NumPy to find the playing surface and identify likely balls and their groups. |
| `src/pockets.py`, `src/table_setup.py` | Estimate pocket positions and use optional rail, pocket, and dimension corrections to calibrate the playing surface. |
| `src/rules.py`, `src/scoring.py`, `src/recommend.py` | Filter legal targets, check for obstructions, rank shots, and consider a safety when no offensive shot is available. |
| `src/shot_overlay.py` | Draws the recommendation on the original photo. |

See the [development notes](docs/development-notes.md) for prototype milestones and earlier experiments.

## Prerequisites

- Python 3.10 or newer with pip and virtual environment support
- Git and a web browser
- Internet access for the initial dependency install

The dependencies in `requirements.txt` are Flask, OpenCV (`opencv-python-headless`), and NumPy.

## Install and run

Clone the repository using its HTTPS URL from GitHub’s **Code** menu.

```bash
git clone https://github.com/EverettHenry/CueMentor.git
cd CueMentor
python -m venv .venv
```

If you downloaded the source, open a terminal in the extracted project folder and start with the virtual environment command.

On Windows PowerShell, run:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

On macOS or Linux, run:

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Press Ctrl+C in the terminal to stop the server. If your system uses `python3` or `py`, use that command when creating the virtual environment.

## Use and configure the app

1. Upload [a bundled test photo](test_images/photo_02.jpg) or a photo you have permission to use. For a real table, include the entire playing surface and take the photo from near the midpoint of a long rail.
2. Select **Open**, **Solids**, or **Stripes** and click **Analyze**. To switch groups after analyzing, use **Your group** under **Recommended shot** and click **Update group**. CueMentor recalculates the shot with your existing table and ball edits.
3. In **Table setup**, enter the inside rail-to-rail measurements in inches as seen in the photo. Select a rail corner or pocket and click its actual location on the photo to reposition it. Click **Apply table setup** to recalculate the shot.
4. In **Detected balls**, click the photo to add a missed ball, use the row controls to correct a ball’s label or group, or click its marker’s × to remove a false detection.

The server listens on localhost by default. It needs no API keys or database. Photos, run summaries, and overlays are saved locally in `app_results/`. Keep private photos and generated run files out of Git.

## Run the tests

From the project root, use the virtual environment’s Python:

```text
Windows:      .venv\Scripts\python.exe -m unittest discover -s tests -v
macOS/Linux:  .venv/bin/python -m unittest discover -s tests -v
```

The tests use an authorized pool-table photo and temporary output directories. They exercise Flask photo analysis, table and ball edits, and the use of corrected pocket positions in recommendations.

### Manual testing with the bundled photos

1. Start CueMentor using the run command above and open [http://127.0.0.1:5000](http://127.0.0.1:5000).
2. Click **Choose File** and select [`test_images/photo_02.jpg`](test_images/photo_02.jpg) from your local checkout. Select **Open** and click **Analyze**.
3. Compare the detected ball markers with the photo. When CueMentor finds a shot, check that the overlay points at the intended target. If no shot is available, check the explanation on the results page.

   ![Recommended shot with the group selector and shot path overlay](docs/testing/recommended-shot.webp)

4. In **Table setup**, select a pocket, click its center on the photo, and click **Apply table setup**. Check that the pocket marker stays where you placed it and that the shot analysis refreshes.

   ![Table setup showing the detected rail outline and six pocket markers](docs/testing/table-setup.webp)

5. In **Detected balls**, correct an incorrect label or add a missed ball by clicking its position on the photo. Check that the ball list and recommendation update.

   ![Detected balls with editable group and label fields](docs/testing/detected-balls.webp)

6. Repeat with the other [test photos](test_images), `photo_01.jpg` and `photo_03.jpg` through `photo_06.jpg`. On the results page, switch to **Solids** or **Stripes** and click **Update group** to see how the recommendation changes without uploading the photo again. Compare detections against each photo to spot missed balls, incorrect labels, or misplaced pockets.

## Sample data

The six photos in `test_images/` are real pool-table photos authorized for inclusion by the project owner. Upload any of them to try the analysis workflow. You can also generate a synthetic photo and ground-truth JSON locally with `python src/synth_photo.py`. Personal test photos can be used locally through the upload form. Use photos you own or have permission to use, and confirm they can be shared before adding them to a public repository.

## Known limitations

- Automatic table geometry and pocket positions can be inaccurate, especially in angled or obstructed photos. Use **Table setup** to enter the table dimensions and place the rail corners and pockets manually.
- Ball detection may miss balls or give them incorrect labels. Add missed balls and edit their group or label in the web interface. Correct the cue ball and your group before relying on the recommendation.
- CueMentor supports 8-ball. Shot difficulty and projected safety positions use simplified geometry and do not model spin or cushion rebounds.

## Repository

[EverettHenry/CueMentor on GitHub](https://github.com/EverettHenry/CueMentor)
