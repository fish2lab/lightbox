# AGENTS.md

Lightbox turns a folder of photographs into a film shot on a light table: film strips, mounted slides or negatives, and an overhead camera on rails. You run it; the user only looks at the result.

## If someone just gave you this repo

1. `git clone https://github.com/fish2lab/lightbox` somewhere permanent, not a temp folder: the installed command points back here.
2. Run `./install.sh` (macOS, Linux) or `powershell -ExecutionPolicy Bypass -File install.ps1` (Windows). It installs `uv` if missing, the Python dependencies inside this folder, a `lightbox` command in `~/.local/bin`, and the skill for Claude Code and Codex. No admin rights.
3. Follow [`skills/lightbox/SKILL.md`](skills/lightbox/SKILL.md) now. Newly installed skills usually load only in the next session, so read the file yourself this time.
4. No folder given? Ask for it. Then ask once what the title, credit, film-edge text and captions should say; the skill has the wording and the defaults.

Photographs stay on this machine. Nothing here uploads them, and you should not either.

## If you are changing the code

One pass, one file per idea:

| file | owns |
| --- | --- |
| `style.py` | colours, light, grain, tempo. Taste changes go here |
| `motion.py` | springs for things, rails for the camera, and the lens: perspective and focus |
| `scan.py` | decode, colour management, EXIF, faces, focus, scenes, contact sheet |
| `plan.py` | the automatic edit, and the schema with its error messages |
| `table.py` | what lies where, in millimetres |
| `draw.py` | film, mounts, prints, wax pencil, lettering |
| `mount.py` | the slide mount: a height field under light, in a shader |
| `loupe.py` | the stand loupe, ray-traced in a shader |
| `film.py` | plan to camera path and cues; draws any single frame |
| `gpu.py` | the renderer: Skia on OpenGL, shutter samples, focus, bloom, grain, NV12 |
| `cpu.py` `pixels.py` | the same picture without a GPU, and the photographs its workers share |
| `sound.py` `render.py` `negative.py` | sound from cues; frames to encoder; density inversion, and what a transparency does to the lamp |

- A frame is a pure function of its number. No state between frames; every random number is seeded.
- Never draw a real object from memory. Find photographs of it and its published dimensions first, put your render beside them, and say what you could not verify. Slide mounts were once drawn as pale cards this way.
- Sizes are millimetres and real. Every photograph has a format (`table.FORMATS`) and all formats share one scale, never equal sizes. Left alone, a photograph gets the format of its shape and stays whole; on 35 mm, or in a format named in the plan, it is cropped to that gate around faces and focus (`table._crop`).
- Every option must look right unset. Prefer a better default to a new option.
- The default camera is a rail over one row: constant height, no turning, one direction, neighbour to neighbour. Anything livelier is opt-in.
- Physics before effects. A transparency is dark until the lamp comes on; removing a mask is a density operation on every pixel at once, so nothing sweeps; clear film turns black in the positive; a perforation shows the bare lamp; with the lamp off, film is seen by room light that crossed it twice, dim but there.
- Screen lettering is drawn after the lens (`Film.overlay`), or depth of field blurs it.
- What is printed on the film is true (camera, exposure, date, frame number). Never print a film stock the user did not name.
- No frame touches the disk. Skia holds the interpreter lock while the GPU works, so anything slow belongs in another process, and anything soft that never changes is drawn once (`draw.shadow`).
- On the lamp a photograph is a transparency (`negative.TRANSMIT`): dimmer than the bare glass, steeper, with the film's own grain. Filling the screen, it is the file again, in its own colours; `Film.body` and the bloom fade together.
- Look before you finish: `lightbox sheet out/<name>/plan.json`, open the image, then `uv run --group dev pytest -q -n 4`.
