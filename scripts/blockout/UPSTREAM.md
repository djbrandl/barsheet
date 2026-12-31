# Where this comes from

The 3D blockout canvas is `shrimbly/blockout` (MIT, `LICENSE`) at commit `b46d06f5a0568f1776321aaeb0af67aae8f5cd94`. The first
commit of this folder holds it as it came, without its examples, tests and command line; every change since is barsheet's.

## What barsheet changed

- `core/barsheet.js`, `core/reply.js`, `server/barsheet.mjs`, `app/desk.js`, `app/barsheet.css` and `app/controls/` are barsheet's own.
- Which shots there are, their order and lengths, the frame, its rate and the song come from barsheet's ledger. The canvas refuses
  to change them; a length dragged there is saved by the desk.
- Figures are blocks: no poses or joints. Their heads are as high and their shoulders as wide as real ones (`app/blockman.js`); the heads were twice that, the bodies half as wide again.
  Who crouches, kneels or sits is a shorter block: the body gets lower and the head keeps its size (`stoop`; `low` in a reply).
- A 3D model is one of barsheet's library, served from where it lies: one rigid thing in one flat colour, in the box `w h d` it is said to fill
  (`core/doc.js`). Its own materials, animation, lights and cameras are left out; `offset`, `speed` and `length` are gone, and so is the upload.
  It is measured as it is drawn: repeated parts, bones and shape keys at rest, and only the points a face uses (`server/index.mjs` `glbInfo`).
- A click on an object selects it; it aimed the camera.
- An exported video is in colour, with no floor grid and no faces: a video model would copy them.
- A scene file that cannot be read stops the start and is left as it is; a change that cannot be written is not made; an export ends
  when its page is left; what the machine says of an error goes to the log, never to the page.
- A lens is measured on a frame 36 mm wide, as in barsheet's Blender scenes, so one lens frames alike in both.
- A conversation on the desk reads and changes the scene through `/api/barsheet/reply` (`core/reply.js`): all changes of a call or none, one undo
  step for a reply, and a record in the scene's `replies/` that the desk's Undo goes by. A clip that is laid out goes the same way; the
  reading and the cameras are worked out by the desk (`scripts/film_production/clip_layout.py`, `core/match_solve.py`, `core/camera_solve.py`), whose stills with a
  grid and whose split between a reader and a solver follow `cpppppp7/video2threejs` (MIT); none of its code is here.
- A copy takes its path along; a full circle, and a walk there and back, are moves in the words of a shot; a jump at a cut is none.
- Its chat, image mode, saved scenes, comparison views and Comfy renders are out, and their addresses on the server do not answer.

## Vendored with it (`vendor/`)

| What | Version | Licence | Source |
|---|---|---|---|
| three.js, the parts it uses | 0.187.0 | MIT | https://github.com/mrdoob/three.js |
| mediabunny, unchanged | 1.65.2 | MPL-2.0 | https://github.com/Vanilagy/mediabunny |

The fonts in `app/ui/fonts` are under the SIL Open Font License, each with its text beside it.
