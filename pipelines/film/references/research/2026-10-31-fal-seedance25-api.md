# fal.ai Seedance 2.5 Reference-to-Video: HTTP contract (no SDK)

Researched 2026-10-31. Every fact is tagged:
- **A** = fal or ByteDance first-party: the queue OpenAPI, model page metadata, llms.txt, fal docs or fal's own guides.
- **B** = a third party (reseller, wrapper API, blog).
- **D** = inferred or computed here.

All sources were fetched on 2026-10-31 and are listed in section 8. Queue mechanics, auth, CDN upload, polling, errors and
billing-on-failure are the same as in `_archive/tasks/research_fal_kling4_api_2026-10-31.md` sections 1, 4 and 5. They are not repeated here.

---

## 0. Verdict

**Use `bytedance/seedance-2.5/us/reference-to-video`.** It is the public, catalogued endpoint (A). It takes reference
images, reference videos and reference audio in one job (A). Its input schema is byte-identical to the unlisted global
endpoint (A, diffed), and the price text is identical (A).

```
POST https://queue.fal.run/bytedance/seedance-2.5/us/reference-to-video
Authorization: Key $FAL_KEY
Content-Type: application/json
```

- Then poll the returned `status_url` and fetch the returned `response_url`, exactly as for Kling.
- By the fal_client rule (owner = first segment, alias = second), the status URL should be
  `https://queue.fal.run/bytedance/seedance-2.5/requests/{id}/status` (D from the A rule in the Kling file).
  The OpenAPI lists the longer endpoint-path form instead. **Always use the URLs the submit returns.**
- No call was made, because that needs a key. The first real submit is the proof.

### Every Seedance 2.5 endpoint id (A)

| Endpoint id | Status today | Notes |
|---|---|---|
| `bytedance/seedance-2.5/us/reference-to-video` | **public**, catalog `active`, published 2026-09-19, updated 2026-10-29 | **The target.** Images + videos + audio. |
| `bytedance/seedance-2.5/us/image-to-video` | public, active | `image_url` (first frame) + optional `end_image_url`. No video or audio refs. |
| `bytedance/seedance-2.5/us/text-to-video` | public, active | Prompt only. |
| `bytedance/seedance-2.5/us/draft/complete` | public, active, published 2026-10-30 | Re-renders a draft at 1080p from `draft_id`. See section 5. |
| `bytedance/seedance-2.5/reference-to-video` | **unlisted** (page metadata), published 2026-08-07 | Same schema and price. Absent from fal's model catalog API. Still used in fal's docs examples and in fal's August guides, which call it "live". |
| `bytedance/seedance-2.5/image-to-video`, `.../text-to-video` | unlisted, published 2026-08-07 | Same as above. |

- Not found (404 on the OpenAPI route): `fal-ai/bytedance/seedance/v2.5/reference-to-video`, any `seedance-2.5/fast/...`. There is no "omni" id.
- Why the global ids went unlisted is not stated anywhere. Whether they still accept calls is unverified.
- App metadata (A, page JSON): `hostingType proxy`, `licenseType commercial`, `max_concurrency 60`, `request_timeout 3600` s.

---

## 1. Request schema: `.../us/reference-to-video` (A, full schema, in fal's field order)

No field is required. The schema has no `required` list.

| Field | Type | Default | Values, limits, meaning |
|---|---|---|---|
| `prompt` | string or null | none | **No maxLength in the schema** (A, by absence). See section 2 for the third-party 15,000-character figure. |
| `task` | enum string | **"reference"** | `"auto"`, `"reference"`, `"editing"`, `"extension"`. "Reference uses the supplied media as guidance. Editing modifies a reference video and automatically coerces aspect_ratio and duration to auto. Extension continues a reference video and automatically coerces aspect_ratio to auto." **Keep `"reference"` for a clay motion reference.** `editing` would repaint the clay clip itself (D). |
| `image_urls` | list of URL strings | none | **Up to 30 images.** JPG, PNG, WebP, BMP, TIFF, GIF, HEIC, HEIF. Max 30 MB each. "Total files across all modalities must not exceed 50." |
| `video_urls` | list of URL strings | none | **Up to 10 videos.** MP4 or MOV. Each 1.8-30.2 s and 200 MB max. **Combined 30.2 s max.** 300-6,000 px per side, aspect 0.4-2.5, **24-60 fps**. |
| `audio_urls` | list of URL strings | none | **Up to 10 files.** MP3 or WAV. Each 1.8-30.2 s and 15 MB max. Combined 30.2 s max. fal's guide adds: "audio references need at least one image or video reference alongside them." |
| `resolution` | enum string | **"720p"** | `"480p"`, `"720p"`, `"1080p"`. |
| `draft` | boolean | false | "Generate a draft preview at 480p, overriding resolution. Returns a draft_id for completing the draft at 1080p within 14 days." |
| `duration` | **enum string** | **"auto"** | `"auto"` or `"4"` through `"30"`, every whole second. **5, 9 and 13 are all allowed.** It is a string in the schema, so send `"9"`, not `9`. Whether an integer is coerced is unverified. There is no 3 s. |
| `aspect_ratio` | enum string | "auto" | `"auto"`, `"21:9"`, `"16:9"`, `"4:3"`, `"1:1"`, `"3:4"`, `"9:16"`. Send `"16:9"` explicitly (D). Cost scales with output pixels, so "auto" can change the bill. |
| `generate_audio` | boolean | **true** | "The cost of video generation is the same regardless of whether audio is generated or not." |
| `bitrate_mode` | enum string | "standard" | `"standard"` or `"high"` (a larger, higher-quality encode). |
| `codec` | enum string | "auto" | `"auto"`, `"H264"`, `"H265"`. Send `"H264"` for editing-tool compatibility (D). |
| `seed` | integer or null | none | "Results may still vary slightly even with the same seed." |
| `end_user_id` | string or null | none | "The unique user ID of the end user." Purpose not documented. Omit it (D). |

### Fields that do NOT exist (A, by absence)

- `negative_prompt`
- `camera_fixed` or any camera-lock switch
- a prompt-enhance or rewrite switch
- `enable_safety_checker`
- first-frame or last-frame fields. Those live only on `/us/image-to-video` as `image_url` and `end_image_url`. On reference-to-video, a start look is set by prompt wording against an @Image (D).

### Example body (D, assembled from the A schema)

```json
{
  "prompt": "... Strictly follow the motion and camera work of @Video1 ... painted exactly in the style of @Image1 ... the knight speaks in the voice of @Audio1 ...",
  "task": "reference",
  "image_urls": ["https://v3b.fal.media/files/b/.../style.png", "https://v3b.fal.media/files/b/.../bronson.png"],
  "video_urls": ["https://v3b.fal.media/files/b/.../clay_shots1-3.mp4"],
  "audio_urls": ["https://v3b.fal.media/files/b/.../bronson_voice.wav"],
  "resolution": "720p",
  "duration": "9",
  "aspect_ratio": "16:9",
  "generate_audio": true,
  "codec": "H264",
  "seed": 4242
}
```

---

## 2. Prompt reference syntax and length

### Syntax (A)

- The schema says: "Refer to them in the prompt as **@Image1, @Image2**, etc.", "as **@Video1, @Video2**, etc." and "as **@Audio1, @Audio2**, etc."
- fal's guide says: "References are addressed by position: `@Image1`, `@Video1`, `@Audio1`, **numbered by their order in the list you pass**."
- Tags are capitalised, have no space or underscore, and are 1-based. Each modality numbers separately.

### What changes from the Replicate prompts (D)

- The user's Replicate prompts use bracket tags: `[Image1]`, `[Video1]`, `[Audio1]` (checked in `jobs/*/prompt.txt` and `SEEDANCE_RECIPE.md`).
- **The fal route must rewrite `[ImageN]` to `@ImageN`, `[VideoN]` to `@VideoN` and `[AudioN]` to `@AudioN`.** Whether fal or ByteDance also understands bracket tags is unverified. Do not rely on it.
- Match the closing bracket in the rewrite, so the tag for image 1 never eats the tag for image 10.

### Length

- fal's schema sets no prompt limit (A, by absence). Neither fal guide states one (A).
- useapi.net's Seedance 2.5 table (a Dreamina wrapper API) gives **15,000 characters for 2.5**, up from 4,000 for 2.0 (B).
- The user's current prompts, measured today (D):

| Prompt | Characters | Words | Over 15,000? |
|---|---|---|---|
| `jobs/story_poc_fal/prompt.txt` | 13,347 | 2,201 | No |
| `jobs/bar/prompt.txt` | 12,837 | 2,171 | No |
| `jobs/story/prompt.txt` | 22,740 | 3,799 | **Yes** |

- What fal does above 15,000 characters (a 422, silent truncation or nothing) is unverified. Keep the PoC prompt under 15,000 characters.

---

## 3. Reference input requirements (A, schema text, quoted in section 1)

- **Video:** MP4 or MOV. Each 1.8-30.2 s, 200 MB max. Combined 30.2 s max. 300-6,000 px per side, aspect 0.4-2.5, 24-60 fps.
  - A 16 fps clip fails. Interpolate Wan output first (D).
  - fal publishes no machine-readable `x-fal` limit blocks for this endpoint, unlike Kling. The limits exist only as description text (A).
  - **An audio track is not required by any stated rule** (A, by absence). Whether a silent clip is accepted is unverified.
  - The PoC clay clip `jobs/story_poc_fal/clay_shots1-3.mp4` measures 9.0 s, 1280x720, 24 fps, H.264, 2.6 MB, **no audio track** (D, ffprobe). It passes every published limit.
- **Images:** JPG, PNG, WebP, BMP, TIFF, GIF, HEIC, HEIF. 30 MB max each, 30 images max. No pixel or aspect limit is published.
- **Audio:** MP3 or WAV. Each 1.8-30.2 s, 15 MB max. Combined 30.2 s max. A 10 s WAV voice clip fits.
- **Total:** 50 files max across all three lists. The user's 20 stills, 1 clay clip and 1 voice clip total 22.
- **Upload:** use the fal CDN v3 flow from the Kling file, section 4. The 64 MiB request-body cap applies (A, fal docs).

---

## 4. Pricing

### Quoted (A, model page `pricingInfoOverride`, identical on the US and global pages)

> "For 480p, your request will cost roughly **$0.2205** per second of generated video, for 720p ... roughly **$0.4730** per second of generated video, and for 1080p, roughly **$1.164** per second ... **$0.0214** per 1,000 tokens for 480p and 720p video and roughly **$0.0234** per 1,000 tokens for 1080p video. The number of tokens is roughly given by (height of output video * width of output video * (input video duration + output video duration) * 24) / 1024. **If video inputs are provided the price is multiplied by 0.6.** With video inputs and 720p resolution, the price is roughly **$0.2838** per second of generated video. **With video references, you will be charged for both input and output videos.**"

- fal's guide adds: "**Image and audio references are free.**" and "Audio does not change the cost." (A)
- The quoted per-second figures are for 16:9 (A, guide). Other aspect ratios change the token count (D).
- Seedance 2.5 is not in fal.ai/pricing.md yet. The model page is the source (A).

### Billing rule (D, a reading of the quote)

- With a reference video: billable seconds = clay-clip seconds + output seconds, at the 0.6x rate.
- 720p with video: **$0.2838 per billable second** (A).
- 480p with video: 0.2205 x 0.6 = **$0.1323 per billable second** (D).
- 1080p with video: 1.164 x 0.6 = **$0.6984 per billable second** (D).

### Worked jobs with a same-length clay reference (D)

| Output | fal 720p | fal 480p | Replicate 720p ($0.9676/s) | Replicate 480p ($0.4304/s) |
|---|---|---|---|---|
| 5 s | 10 x 0.2838 = **$2.84** | 10 x 0.1323 = **$1.32** | $4.84 | $2.15 |
| 9 s | 18 x 0.2838 = **$5.11** | **$2.38** | $8.71 | $3.87 |
| 13 s | 26 x 0.2838 = **$7.38** | **$3.44** | $12.58 | $5.60 |
| 30 s | 60 x 0.2838 = **$17.03** | **$7.94** | $29.03 | $12.91 |

- At 720p with a same-length clay clip, fal costs **$0.5676 per output second**. That is **about 41% below Replicate's $0.9676**.
- The Replicate rates are the lead's figures, taken as per output second. That reading matches the lead's "$29" for 30 s.
- **The existing PoC (9 s clay clip, 9 s output, 720p) costs about $5.11 on fal.**
- Partner-API models get no percentage discounts on fal (A, FAQ, from the Kling file).

---

## 5. Result, timing, draft mode, moderation

### Result (A, output schema)

```
{ "video": { "url", "content_type", "file_name", "file_size" }, "seed": <int>, "draft_id": <string or null> }
```

- The schema example URL is on storage.googleapis.com. Real outputs are probably on v3b.fal.media (D).
- Outputs live at least 7 days by default (A, from the Kling file). Download promptly.

### Timing

- No first-party render time is published (A, by absence).
- The app's per-attempt timeout is **3600 s** (A, page metadata).
- fal's guide warns that "A 30-second render at 720p will sit long enough that a synchronous call looks broken." (A)
- Civitai's Seedance recipe says jobs take "Minutes ... roughly proportional to duration" (B).
- Use the queue. Poll every 5-10 s with a client deadline of about 60 min (D).

### Draft mode (A)

- `draft: true` renders a 480p preview and returns a `draft_id`.
- `POST https://queue.fal.run/bytedance/seedance-2.5/us/draft/complete` with body `{"draft_id": "...", "codec": "H264"}` re-renders it at **1080p only**. The `resolution` field is the constant "1080p". The draft is valid 14 days, for the same account only.
- Completion price is **$1.164/s, x0.6 with video inputs, billed on input plus output** (A). A 13 s completion with a 13 s clay clip is 26 x 0.6984 = **$18.16** (D).
- The draft's own charge is presumably the 480p rate (D, unverified).
- There is no 720p upgrade path from a draft.

### Moderation

- The endpoint has no safety-checker switch (A, by absence).
- fal reports policy refusals as a 422 `content_policy_violation`, which is not retryable (A, fal errors doc via the Kling file).
- fal's workflow docs list `policy` as a failure reason that triggers a fallback to or from this exact endpoint (A). So policy refusals do occur here.
- useapi.net reports that Seedance 2.5 can reject a **finished** generation with fail_code 2053, "the video may contain third-party content". It fires two to four minutes in, "judges the output, not the prompt", and triggers when the result "would depict something recognisable". That includes unnamed but described celebrities, costumed superheroes and trademarked landmarks (B).
- Replicate's E005 "sensitive" refusal is very likely the same upstream ByteDance filter. **A prompt refused on Replicate should be expected to fail on fal too** (D).
- Third parties report a face check on reference images for Seedance 2.0, which sometimes flags synthetic faces (B). Painterly stills are lower risk (D).
- Whether a policy refusal after generation starts is billed is unverified. fal's FAQ says 5xx errors are never charged, and a 422 "may still be charged" if GPU time was spent (A).

---

## 6. Could not verify

1. A real authenticated submit to the US endpoint, which needs a key. The cheapest useful probe is a 4 s, 480p job with images only: about 4 x $0.2205 = $0.88 (D).
2. Whether the unlisted global `bytedance/seedance-2.5/*` ids still accept calls, and why they were unlisted.
3. The prompt length limit on fal or on ByteDance's API. Only the B figure of 15,000 characters exists.
4. Whether an integer `duration` is coerced, or rejected with a 422.
5. Whether a silent reference video, like the PoC clay clip, is accepted. No rule requires audio.
6. Whether bracket tags like `[Image1]` work on fal. Only `@Image1` is documented.
7. Typical render time.
8. The draft's own price, and billing on post-start policy refusals.
9. ByteDance's first-party Seedance 2.5 API docs. The BytePlus ModelArk navigation lists a "Dreamina Seedance 2.5 tutorial" and "prompt guide", but the page body would not render for fetching.

---

## 7. Fit with the user's Replicate method (D)

- **Up to 20 stills fit.** fal's cap is 30 images and 50 files in total.
- **The clay reference fits** up to 30.2 s combined. The PoC clip is 9 s.
- **A 10 s voice clip fits** as `audio_urls[0]` and is addressed as @Audio1. It needs at least one image or video alongside it, which the method always has.
- **720p, audio on and 5-30 s are all supported.** `duration` must be sent as a string.
- **The full story prompt (22,740 characters) is over the third-party 15,000-character figure.** The PoC prompt (13,347) is under it.
- **Tags must be rewritten** from brackets to @-tags (section 2).

---

## 8. Sources (all fetched 2026-10-31)

- https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=bytedance/seedance-2.5/us/reference-to-video : full input and output schema. A.
- https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=bytedance/seedance-2.5/reference-to-video : identical input properties (diffed). A.
- OpenAPI for `bytedance/seedance-2.5/us/image-to-video`, `.../us/text-to-video`, `.../us/draft/complete`, `.../image-to-video`, `.../text-to-video` : A.
- https://fal.ai/models/bytedance/seedance-2.5/us/reference-to-video and its /llms.txt : status public, pricing text. A.
- https://fal.ai/models/bytedance/seedance-2.5/reference-to-video and its /llms.txt : status unlisted, published 2026-08-07, app timeout 3600 s, concurrency 60. A.
- https://fal.ai/models/bytedance/seedance-2.5/us/draft/complete/llms.txt : completion pricing. A.
- https://api.fal.ai/v1/models?q=seedance&limit=100 and https://fal.ai/api/models?keywords=seedance : the catalog. Only `/us/` 2.5 ids are listed, all `active`. A.
- https://fal.ai/learn/tools/seedance-2-5-workflows (updated 2026-08-12) : tag numbering, 50-file cap, audio-needs-a-visual-reference rule, free image and audio refs. A.
- https://fal.ai/learn/tools/how-to-access-seedance-2-5-on-fal (published 2026-08-18) : "live on fal", 16:9 rates, the 30 s render warning. A.
- https://fal.ai/docs/llms-full.txt : workflow fallback example with reason `policy` on this endpoint. A.
- https://fal.ai/pricing.md : Seedance 2.5 not listed. A.
- https://docs.byteplus.com/docs/ModelArk/2291680 (last updated 2026-09-29) : navigation lists the Seedance 2.5 tutorial and prompt guide. Body not fetchable. A.
- https://useapi.net/blog/260807 : the 15,000-character prompt limit, the reference limits table, the fail_code 2053 output rejection. B.
- https://developer.civitai.com/orchestration/recipes/seedance.md : "Minutes", proportional to duration. B.
- Local, measured today: `projects/dnd_mv_dragon_waltz/jobs/*/prompt.txt` (character counts and tag syntax) and `jobs/story_poc_fal/clay_shots1-3.mp4` (ffprobe). D.
