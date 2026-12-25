# Lightbox: turn a folder of photos into a film on a light table

**English** | [简体中文](README.zh-CN.md)

Lightbox is an open-source command-line tool that turns a folder of photographs into a finished 4K video, staged on a photographer's light table: 35 mm strips, medium format, 4x5 sheet film, colour negatives and mounted slides, filmed by a virtual camera on a rail. It is built to be driven by an AI coding agent such as Claude Code or Codex. You give the agent a folder; it looks at the pictures, edits the film and renders it on your own machine. There is no GUI, no timeline and no upload.

![Fifteen photographs on a light table as 35 mm, 645, 6x6, 6x7 and 4x5 reversal film, all at true relative size](docs/light-table-film-formats.jpg)

## Quick start

Paste this to the agent on your computer:

> Install https://github.com/fish2lab/lightbox by following its AGENTS.md, then turn the photos in `<your folder>` into a video.

The agent installs the dependencies and the bundled skill, asks once what the title, credit and captions should say, and hands you an mp4. After that, "make a video from this folder" is enough. Add "vertical", "use this song" or "as negatives" if you like.

Without an agent:

```sh
git clone https://github.com/fish2lab/lightbox && cd lightbox
./install.sh          # Windows: powershell -ExecutionPolicy Bypass -File install.ps1
lightbox make ~/Pictures/trip --title "Winter"
```

## What it does

| | |
| --- | --- |
| ![An agent marks an umbrella, a violin and a doll that recur across six photographs and joins them with lines](docs/agent-finds-matching-subjects.jpg) **Finds threads.** The agent looks for the same thing in different pictures. | ![Match cut: an umbrella at night and an umbrella in a park, at the same place and size on screen](docs/match-cut-umbrella.jpg) **Match cuts.** The subject keeps its place and size across the cut. |
| ![A scanned colour negative with its orange mask removed, before the tones are inverted](docs/colour-negative-inversion.jpg) **Colour negatives.** The orange mask comes off in density, then the tones turn over. Works on real scans. | ![A stand loupe over a 4x5 sheet of film, magnifying a cat's face](docs/loupe-4x5-sheet-film.jpg) **A loupe,** ray-traced over the film. |
| ![Camera settings printed along the edge of 35 mm film and lens and stock along 6x7 film](docs/film-edge-exif.jpg) **True edge lettering.** Settings and dates come from EXIF; lens and film stock from what you say. | ![A photograph in a grey plastic 35 mm slide mount on a light table](docs/slide-mount.jpg) **Slide mounts,** with the picture lit from behind. |

Prefer no effects? `--surface white` hangs each photograph on plain white with a wide margin:

![A single photograph with a wide white margin](docs/photo-on-white.jpg)

## Film formats

Every format lies on the table at one scale, so a 4x5 sheet really is about eleven times the area of a 35 mm frame.

| Format | Picture | Chosen by default for |
| --- | --- | --- |
| 135 (35 mm) | 24 x 36 mm | 3:2 photographs |
| 645 | 56 x 42 mm | 4:3, including 44x33 digital sensors |
| 6x6 | 56 x 56 mm | square |
| 6x7 | 56 x 69 mm | 5:4 |
| 6x9 | 56 x 84 mm | on request |
| 4x5 | about 94 x 119 mm | on request |

You can assign a format to any photograph. It is then cropped to that gate around faces and the subject; otherwise photographs stay whole.

## Commands

```sh
lightbox look ~/Pictures/trip            # contact sheet and a ready-made plan.json
lightbox sheet out/trip/plan.json        # storyboard in seconds
lightbox render out/trip/plan.json       # 4K film; --size 1080 for smaller
lightbox grid out/trip/plan.json 6 9     # photographs under a grid, for reading off positions
lightbox reel a.json b.json --music song.wav --out film.mp4
lightbox invert ~/Scans                  # colour-negative scans to positives
```

Every field of `plan.json` has a default. The full guide, written for agents, is [skills/lightbox/SKILL.md](skills/lightbox/SKILL.md).

## How the work is divided

- **The program** measures: colour management, EXIF, faces, sharpness, scenes, near-duplicates, musical beat.
- **The agent** looks: story and order, which pictures belong together, where the eye should go. It edits one small JSON file and checks a storyboard before rendering.
- **Taste lives in the defaults**, in [`style.py`](lightbox/style.py) and [`motion.py`](lightbox/motion.py). Nothing has to be set.

## Performance

Frames go from the GPU straight to the hardware encoder and never touch the disk. On an Apple M5 Pro, a 132-second 4K film takes about 101 seconds with a peak of about 2.1 GB of memory. Without a usable GPU it falls back to the CPU: the same picture, slower.

## FAQ

**Are my photos uploaded?** Lightbox makes no network requests while it works; photographs are read and rendered locally. Your agent may send the contact sheets it looks at to its own model provider.

**Do I need to shoot film?** No. Digital photographs can be shown as film or plainly on white. Scanned negatives are recognised and inverted automatically.

**Which formats and sizes can I make?** 16:9, 9:16, 1:1, 4:5, 3:4, 4:3 and 21:9, up to 4K, at 24 to 60 fps, as H.264 mp4. JPEG, PNG, WebP, TIFF and HEIC go in.

**Which systems does it run on?** It is developed and tested on macOS with Apple silicon. Installers for Windows and Linux are included but not yet tested; reports are welcome.

**How is it different from a slideshow maker?** The film, mounts and loupe have real dimensions under a lens with perspective and depth of field, and an agent that can see your pictures makes the edit.

**Is it related to the JavaScript lightbox image viewers?** No. The name means the photographer's light table.

## Licence

[MIT](LICENSE). Bundled fonts are under the SIL Open Font License 1.1: [Cormorant Garamond](assets/fonts/OFL-CormorantGaramond.txt) (modified: lining figures) and [IBM Plex Mono](assets/fonts/OFL-IBMPlexMono.txt). The face detector [YuNet](assets/models/LICENSE-YuNet.txt) is MIT. The photographs in `docs/` belong to their author and are not covered by the MIT licence.
