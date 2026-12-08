# Person Labeling Tool

Desktop app for building a dataset to train a model that detects people and their
**gender**, **age group** and **eye direction**, the data needed for footfall and
impression counting.

## Run it

```bash
cd ~/Desktop/llm-label
python3 -m venv .venv            # first time only
.venv/bin/pip install -r requirements.txt   # first time only
.venv/bin/python -m labeltool
```

On a Mac you can also double-click `run.command`.

## Stand-alone app (no Python needed for labelers)

**Mac:** run `./build_mac.sh` and share `dist/Person Labeling Tool-mac.zip`.
The labeler unzips it and drags the app to Applications. The first time, they
**right-click the app → Open → Open**, because macOS warns about apps that weren't
downloaded from the App Store. The build only runs on the kind of Mac it was made
on: a build from an Apple-silicon (M1–M4) Mac does not run on an Intel Mac.

**Windows:** an .exe can only be built on Windows. Copy this folder (without
`.venv`, `build` and `dist`) to a Windows PC that has Python 3.10 or newer, then
double-click `build_windows.bat`. Share `dist\Person Labeling Tool-windows.zip`. The
labeler unzips it and runs `Person Labeling Tool.exe`. If SmartScreen warns, they
click **More info → Run anyway**.

## How it works

### Admin (once)
1. Open the app → **Choose…** a *workspace folder* (for example `~/Desktop/dataset`).
2. Click **Admin** → **Import images…** and pick the folder with your photos.
   They are copied into `workspace/images/`.

### Each labeler (10 people × 100 images)
1. Open the app, pick the same workspace folder, type your **name**, then click **Start labeling**.
2. The tool gives you **100 images nobody else has**. Close and come back any time:
   typing the same name opens your unfinished batch.
3. For each image:
   - Drag a **body box** around each person (`Z`).
   - Drag a **face box** on that person (`X`). It attaches to the selected person.
   - Choose **Gender** (`M` `F` `O` · `U` can't tell), **Age group** (`1`–`5` · `6` can't tell)
     and **Eye direction** (`T` toward camera/screen · `A` away · `C` can't tell).
   - No one in the picture? Press `N` (*No person in this image*).
   - `→`/`D` next image, `←`/`S` previous, `Tab` next person, `Del` delete person.
   - Scroll to zoom, right-drag to pan, `0` to fit. Drag a box to move it, drag its edge to resize it.
4. Everything saves automatically. An image counts as **done** when every person has
   a body box, gender, age and eye direction. The face box is optional.

### Several computers
Put the workspace folder on a shared drive (Google Drive, Dropbox or a network share).
Each image has its own label file, so labelers on different machines don't overwrite
each other. Avoid two people pressing **Start labeling** at the same moment the first time.

## Export (Admin → Export dataset…)

Only finished images are exported.

| Output | Use |
|---|---|
| `annotations_coco.json` | Body (`person`) and `face` boxes, each with `gender`, `age`, `gaze` and `person_id` attributes |
| `yolo/` + `data.yaml` | Detector training: class 0 = person, 1 = face, 80/20 train/val split |
| `crops/body`, `crops/face`, `attributes.csv` | Training the gender, age and eye-direction classifiers |

Footfall = unique tracked person detections. Impression = a tracked person whose eye
direction is *toward* for a minimum time. Both come from the model at run time, not from labels.

## Workspace layout

```
workspace/
  images/                 image pool
  assignments/<name>.json batches given to each labeler
  labels/<image>.json     one label file per image
```
