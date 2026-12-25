---
name: lightbox
description: Turn a folder of photos into a finished video (mp4) with camera moves, zooms and transitions, shot on a light table with real perspective and depth of field, or shown quietly on white paper. Use when the user wants a photo video, slideshow, album film, event recap, portfolio reel or film-photography video from a folder of pictures, or wants colour-negative scans inverted. Triggers include 照片做成视频, 一键出片, 相册视频, 幻灯片, 灯箱, 胶片, 反转片, 去色罩, photo slideshow, Ken Burns, light table.
---

# Lightbox

The program measures (faces, sharpness, time, colour) and films. You look and decide. The user should only have to give a folder.

If `lightbox` is not found, use `~/.local/bin/lightbox`. If that is missing too, run `install.sh` in the repository.

## Make a film

```sh
lightbox look <folder> [--title "…"] [--subtitle "…"] [--credit "…"] [--edge-text "…"] [--format 16:9|9:16|1:1|4:5] [--seconds 42] [--music file]
```

1. **Look.** This writes `contact-1.jpg …`, numbered pictures with a red cross at the guessed point of interest, and `plan.json`, a complete edit. Open every contact sheet with your image viewer.
2. **Ask about the words**, once, in one message (see [Words](#words-ask-the-user)). Then **edit `plan.json`** where your eyes know better (next section). Can't view images? Skip to 4; the automatic plan is fine.
3. **Check the storyboard.** `lightbox sheet <plan.json>` takes seconds: three frames per shot, labelled `[index] do move time`. Open it. Fix wrong crops with `focus`, and anything dull or repeated. Two rounds at most.
4. **Render.** `lightbox render <plan.json>` gives 4K; `--size 1080` for slow machines or quick sharing; `--draft` for 540p. Expect roughly the film's own length on a recent Mac, several times that without a GPU. Run it in the background if your shell times out.
5. **Hand over** the path, open it for the user, and say in a sentence what you chose. Offer one change, such as vertical, their music, or negatives.

In a hurry, `lightbox make <folder>` does all of it unattended, with no title and only true camera data on the film.

Choose `9:16` if the user mentions 抖音, 小红书, Reels, TikTok or Stories.

## Words: ask the user

Everything written in the film that is not part of a photograph can be set. You cannot see any of it in the pictures, so **ask the human before rendering**, in their language, in a single message. Show what you will do if they say nothing, so "都行" is a complete answer:

> 片子里这些文字你想怎么定？不说就按括号里的来。
> 1. 片头标题和副标题（没有就不放，直接开始）
> 2. 片尾署名（不放）
> 3. 胶片边缘的字：真拍胶片的话是哪款，或任意一行字（印相机、焦距、光圈、快门，取自 EXIF）
> 4. 片边的日期和画幅号要不要（要）
> 5. 有没有哪张照片需要图注，比如地点、人名（不加）

| field | where it appears | unset |
| --- | --- | --- |
| `title`, `subtitle` | on the glass before the first frame; `title` again at the end | nothing |
| `credit` | on the glass after the last frame; `\n` starts a new line | nothing |
| `edge_text` | along the edge of the film, or on slide mounts | `""` prints camera and exposure from EXIF; `false` prints nothing |
| `edge_date` | film edge, from EXIF | `true` |
| `edge_number` | film edge and mounts: frame number | `true` |
| `caption` (per shot) | printed under the frame like a museum label; on the screen for close, leaning or full-frame shots. `"Name\none small fact"` | nothing |

Ask only about what applies: `print` has no film edge. Skip the question if the user already answered it or said not to be asked. Two short answers are common and enough: "数码的，你看 EXIF 办" means leave `edge_text` unset; "玛米亚 RB67，90mm，Velvia 50" means `"edge_text": "MAMIYA RB67  90mm  VELVIA 50"`. Never invent places, names, dates or a film stock; use the user's words exactly. If a caption belongs to a picture, repeat back which picture you mean.

## What to change in the plan

This is where you add what the program cannot see:

- **Story.** Order shots so the film goes somewhere: arrive, meet people, the moment, the whole room. Open on a strong picture, end on the one that feels like an ending.
- **Pairs.** `spread` puts 2 to 4 pictures side by side. Best when they rhyme: the same gesture, two umbrellas, before and after. The program only knows time and colour.
- **Threads.** Look for the same thing in different pictures: an umbrella, a violin, a doll, a colour, a gesture. Put those pictures next to each other as two `fill` shots and give each a `subject`, a box `[left, top, right, bottom]` round the thing. The camera moves in on it, cuts, and moves out again with the thing in the same place at the same size. This ties a film together better than any other transition. To read the numbers, run `lightbox grid <plan.json> 6 9`: it writes those pictures under a grid in tenths. One to three threads in a film; the thing must be sharp and larger than about a twentieth of the picture. Do not force it: two pictures that merely both contain people are not a thread.
- **Focus.** `[x, y]` from the top left, 0 to 1. Set it when the cross misses the subject; `fill` crops around it.
- **Leave out.** Skip weak or near-duplicate pictures (`~dup`). They stay on the film; they just get no shot.
- **Words.** `title` is a name, not a sentence. `caption` only for what the picture cannot say.

```json
{"do": "light"}                                                   every picture laid out on a dark table, then the lamp strikes; first shot, for transparencies
{"do": "open"}                                                    title on the glass beside the first frame
{"do": "look",   "photo": 3}                                      the frame on its film; "mark": true adds red wax pencil, "zoom" goes close to `focus`
{"do": "low",    "photo": 3}                                      down at the glass, looking across the film, shallow focus
{"do": "fill",   "photo": 3, "focus": [0.4, 0.3]}                 the photograph fills the screen
{"do": "fill",   "photo": 9, "subject": [0.57, 0.55, 0.66, 0.68]} a match cut from the shot before, if that has a "subject" too
{"do": "detail", "photo": 3, "focus": [0.4, 0.3], "zoom": 2.4}    close-up; needs a sharp, large file
{"do": "spread", "photos": [4, 5, 6], "beats": 6}                 pictures leave the film and sit together
{"do": "loupe",  "photo": 7}                                      a loupe slides in, stops on `focus` or a face, slides out
{"do": "table",  "beats": 3}                                      step back, breathe
{"do": "close"}                                                   past the last frame: title and credit, lamp off
```

Pictures go by contact-sheet number (`3`) or file name in quotes (`"IMG_0412.jpg"`). `beats` is optional (about 0.7 s each); so is `move`: `auto`, `match`, `track`, `slide`, `rail`, `arc`, `push`, `cut`. Leave `auto` unless you want a hard `cut`; two neighbours with `subject` match by themselves, so set `track` or `cut` where one thread ends and another begins. A mistake in the plan is reported with its place and the valid choices.

**The camera.** By default (`"arrange": "line"`) the photographs lie in one row, in the order of your shots, and the camera hangs from a rail above it: same height, always level, always the same way, one neighbour at a time. The order of `shots` is therefore the order on the table. Keep it that quiet: mostly `look`, 4 to 6 beats each, a `fill` on the same picture every fourth or so, a `low` or `loupe` once or twice. Do not return to an earlier picture; the camera would have to run back.

With `tidy` or `loose` the film lies across the whole table and the camera swings between places. Livelier; use it when the user asks for energy. Rhythm there: `look` or `low` 3 then `fill` 3 on the same picture; `low` two or three times in a film, on pictures that survive being seen at an angle; a `spread` or `loupe` every four or five shots; one `table` in a long film; at most one `detail` in four. Never the same pair of shots three times running.

## Look

| `medium` | when |
| --- | --- |
| `film` (default) | reversal film with black borders. Each photograph gets the format of its shape: 3:2 is 35 mm with perforations, 4:3 (also 44x33 sensors) 645, 5:4 67, square 66; see [Formats](#formats) |
| `negative` | orange negatives. A scan lifts off each one, loses its orange mask, then its tones turn over into the picture; the film below stays a negative. Give each `look` at least 5 beats. Works from ordinary photos and from real scans |
| `print` | digital photographs shown plainly on white rag paper: no film, no grain, no lettering. Chosen by `--surface rag` (or `white`, `paper`, `darkroom`), each picture with a wide margin like a matted print. Use it when the user wants something restrained |
| `slides` | plastic 50 mm mounts; only when asked for |
| `135`, `120`, `135-negative`, `120-negative` | force a stock. 4:3 pictures belong on 120, where they stay whole. 35 mm and slides have a 24x36 gate, so there they are cropped to 3:2 around faces and `focus`; check the storyboard, and set `focus` if the crop loses something |

## Formats

All film lies on the table at one scale, so a 4x5 sheet is truly eleven times the area of a 35 mm frame. That variety is what makes a table of a whole year's work worth looking at; use it when the pictures come from different cameras, or to give the few best ones weight:

```json
"medium": "film", "formats": {"4x5": [11], "67": [14], "135": [4, 8, 15]}
```

`135` (24x36), `645` (56x42), `66`, `67`, `69`, `4x5` (sheet film). Photographs not listed keep the format of their shape. A listed photograph is cropped to its format around faces and `focus`; look at the storyboard. If the user shot film, ask which cameras or formats and use those; if they shot digital, choose, and say what you chose. One or two `4x5` at most. The rail rises for large film and comes down for small, but only part of the way, so the sizes still show. `formats` applies to `film` and `negative`; `slides` are always 35 mm.

`surface`: `lightbox` (warm sage lamp) or `daylight` (neutral). `arrange`: `line`, `tidy` or `loose`.

The only sound of its own is the lamp being switched on, when the film opens on `light`; `"sound": false` removes it. `"sound": true` adds synthesised table sounds; they are unfinished, so only on request.

**Several looks in one film:** write one plan each and join them, `lightbox reel a.json b.json --music song.mp3 --out film.mp4`. Set the same `bpm` in all of them and give shots whole bars, so the cuts land on the music.

Defaults follow the photographs. Change them for a reason, not for variety.

## Real negatives

One frame per file. A folder that is mostly orange scans is recognised, inverted and shown as `negative` automatically; the contact sheet shows the result, so check it. If the guess is wrong, run `look` again with `--negatives yes` or `--negatives no`. For positives alone: `lightbox invert <folder> [--balance 0..1]`; a little clear film border in the scan gives better colour, but crop out bare light and sprocket holes. View the result: a scene truly dominated by one colour needs `--balance 0`.

## When something is wrong

`lightbox doctor` checks the installation; on a laptop with two GPUs it also says when the NVIDIA one sits idle, and what to set. Too slow or out of memory: `--size 1080`. The previous plan is kept as `plan.previous.json` when you run `look` again.
