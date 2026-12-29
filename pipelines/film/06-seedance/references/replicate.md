# Seedance 2.5 on Replicate — inputs, constraints, prices

Verified 2026-10-28 from the schema and billing config embedded in https://replicate.com/bytedance/seedance-2.5
(`curl` the page and read `billingConfig` / the input schema; the rendered page does not show prices).

## Inputs
| Field | Values | Notes |
|---|---|---|
| `prompt` | string | "Works best with detailed, structured 'production brief' style prompts." Optional when media is supplied. |
| `image` | URI | First frame. **Cannot be combined with reference images, videos or audios.** |
| `last_frame_image` | URI | Needs `image`. Same exclusivity. |
| `reference_images` | up to 30 URIs | Character consistency, style, composition. Cited as `[Image1]`, `[Image2]` ... in upload order; the current grammar writes the slot labels `image_1`, `image_2` ... and the runner accepts both. |
| `reference_videos` | up to 10, combined <= 30 s | Motion transfer, style, editing, extension. `[Video1]` / `video_1` ... Triggers the video-input price tier. The blockout guide clip goes here, sent together with the stills in `reference_images`. |
| `reference_audios` | up to 10, combined <= 30 s | "Audio-driven generation and lip-sync." Needs at least one reference image or video. `[Audio1]` / `audio_1` ... |
| `duration` | 4-30, or -1 | -1 = model picks; editing mode requires -1. |
| `resolution` | 480p, 720p | No 1080p on Replicate (BytePlus direct has it). |
| `aspect_ratio` | 16:9, 4:3, 1:1, 3:4, 9:16, 21:9, adaptive | |
| `generate_audio` | bool, default true | Dialogue in double quotes gets lip movement and voice; also sound effects and music. |
| `seed` | int | Reproducibility "not guaranteed". |
| `watermark` | bool, default false | Leave off. |
| `output_format` | mp4, mov | |

## Prices per second of output
| | 480p | 720p |
|---|---|---|
| No video input (images and/or audio references, or text only) | $0.1028 | $0.2312 |
| With video input | $0.4304 | $0.9676 |

Tiers depend only on resolution and video input, so **audio on/off does not change the price**. Billing is by output
seconds, so `duration` is the cost lever. Seedance 2.0 for comparison: $0.08 / $0.18 (2.0 Fast $0.07 / $0.15).

## Length budget
- Current Replicate 2.5 schema has **no prompt length limit** (the August 2026 version had `maxLength: 2000`; it was
  removed by the 2026-10-23 version). Seedance 2.0 on Replicate is capped at 4,000 characters.
- ByteDance's soft guidance: at most 1,000 English words; past that "the model may ignore details". Its own 2.5 examples
  run 570-740 words (3.5-4.8k characters).
- **No word cap** (director's ruling 2026-11-01). The working Haunted Subway prompt is 4,198 words. Length follows the
  number of event phases (`framework.md` section 8). The runner prints the word count and enforces a limit only when
  `job.json` sets `word_cap` to a number.

## Things that make a take fail or misbehave
- **Faces:** Seedance 2.5 refuses references with real human faces upstream, and the classifier has also flagged
  synthetic ones (error like `InputImageSensitiveContentDetected.PrivacyInformation`). Replicate appears to proxy
  BytePlus, so expect the same check. Painterly references pass more often than photoreal ones. Treat this error as a
  reference problem, not a prompt problem.
- **Reference size:** high-resolution references cause a fingerprint-like texture in dense areas. Downscale each
  reference to no more than the output resolution (about 854 px on the long side for 480p, 1280 px for 720p).
- **Mode words:** with a reference video attached, "edit", "add", "remove", "replace", "change", "extend",
  "continue" can flip the take into edit or extend mode (locks aspect ratio and duration). Avoid them unless intended.
  The grammar's prohibitions use "add", "extend" and "change" ("Do not add or extend pauses", "no changes to the
  blockout timing"). The ByteDance node and the fal runner set task `reference` explicitly, which makes that safe there.
  Replicate has no task field, so on the first Replicate version check that duration and aspect ratio were honoured.
- **Complex takes:** many references plus edits in one take is unstable — split into separate passes.
- **Soft keyframe (untested on Replicate; first-frame mode is not used on our ladder, the blockout owns the opening):**
  a keyframe still can go in as an ordinary reference image named in the prompt — "`image_4` is the first frame" or
  "Use `image_4` to `image_6` in order as keyframes". ByteDance documents it as
  approximate, not exact, but it lets keyframes and character sheets share one take despite the exclusivity rule.

## Running a take
- In ComfyUI: the **🎬 Seedance 2.5 (Replicate)** node (`custom_nodes/comfyui_replicate_video`, updated 2026-10-28).
  Wire references top-down so `reference_image_N` = `image_N` / `[ImageN]` and `reference_audio_N` (a file path) =
  `audio_N` / `[AudioN]`. It checks the take against the model's limits before uploading or billing and downscales
  images to the output resolution. Outside ComfyUI: Replicate's web playground or the HTTP API with the user's token.
- Never submit without the user's go-ahead on that specific spend.
