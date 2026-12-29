# Craft: where a rejected version goes back to

Used at Shoot. A rejection names what was wrong (`fp take <p> <job> <n> reject --symptom <key>`); the symptom names the step that owns the cause and the page that holds the fix. The table is the same one `fp symptoms` prints. It is the house fix ladder (`pipelines/film/rules.md`, Fix ladder) in finer keys; where the two differ, the ladder wins.

| Key | The version shows | Goes back to | The fix is in |
|---|---|---|---|
| `identity` | Face or costume drifts from the sheet | Assets: the character's sheet, then the stills, then the prompt | `design-method.md`, Locking and "When the director says" |
| `place` | The place is wrong or changes between shots | Assets: the place's plate and lock | `look-plates.md`; `reference-scoping.md` |
| `look` | Light, lens or colour is off the look | Assets: the place's light lock and the lens lock, then the plates | `look-plates.md`, "When the director says" |
| `voice` | The voice changes, the accent slips or speech is rushed | Assets: the voice lock; then the line against the shot's seconds | `voice-lock.md`, "When the director hears" |
| `acting` | Acting reads false: cartoon emotion, a frozen listener, a repeated tic, a figure that slides or floats | Shots: the performance lines of the prompt | `performance-direction.md` |
| `staging` | A figure is in the wrong spot, at the wrong size or facing the wrong way, or two swap places | Assets: the blockout, where position, scale and facing are keyed. With no guide: the measured positions in the prompt | `pipelines/film/03-previs/references/blockout-rules.md` |
| `camera` | The camera path, the framing or the cut frame is not the plan's | Assets: the blockout's camera; the shot's plate owns its framing | `pipelines/film/03-previs/references/blockout-rules.md` |
| `missing` | An event never appears, or one was invented | Assets: the blockout, where every event the audience must see is keyed. With no guide: the beat line in the prompt | `pipelines/film/rules.md`; `pipelines/film/06-seedance/prompt.md` |
| `pacing` | Shot order, a hold too long, a beat that lands wrong | Storyboard: the plan or the beats, then the pre-vis | `pipelines/film/01-premise/references/beats.md` |
| `artefact` | A sound setup that rendered badly: a glitch, burned-in text, extra limbs or people | Shots: a new version with the same inputs, once; then name it in the prompt's exclusions | `pipelines/film/06-seedance/references/framework-constraints.md` |
| `sound` | Music or sound is wrong | Cut: the sound under the cut, or the sound reference | `pipelines/film/06-seedance/references/audio-voice.md` |
| `other` | Something else | Shots | Say what in the note |

## Rules

- **One change per version,** as the fix ladder says. Name the symptom that explains the most, fix that one thing, and generate again. A second symptom is recorded, not fixed in the same pass.
- **An asset that fails in a version goes back to `draft`,** with the version as its note. A locked asset is unlocked by the director first.
- **Same failure twice on one take:** read the take's earlier versions and their notes before writing anything. Then change one thing, or step up one rung: the draft size to the final size, a voice described in words to a voice clip.
- **A version that contradicts a page:** trust the version. Record it as a learning (`fp learn add`); the page is changed only after the director rules on it.
