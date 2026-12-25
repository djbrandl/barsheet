# Scenes to one prompt

Asks first: which model runs it (recommend local H3 for a draft: no spend; HappyWan is a paid go at a price by quality; MAGI-2 is a paid go at 1080p, one price a second; Seedance is a paid go and works best with a guide clip).

Turns one scene's plan and the cast's descriptions into one multi-shot prompt and a draft job that is ready to check.

## Inputs

- **Working:** `projects/<p>/jobs/<jid>/` (the prompt version, the package).
- **Reference:** the job's brief (`fp brief <p> <jid>`: the job, its shots, the scene, its people and places, the style and the pictures in one); `pipelines/film/references/craft/performance-direction.md` (acting) and, beside it, `reference-scoping.md` (what to take from a picture, and what to leave) and `generation-method.md` (Seven rules; Breaking a scene into generations). Then the one model's, all of its row before a word is written:

| Model | Its contract | How its prompt is written |
|---|---|---|
| H3 | `pipelines/film/07-h3-local/CONTEXT.md` | `.claude/skills/h3-prompt-writing/SKILL.md` and the guide it names for the mode; `_shared/models/h3/prompting.md`; with pictures `_shared/models/h3/ref2va-references.md`; a fight `_shared/models/h3/fight-shots.md` |
| Seedance | `pipelines/film/06-seedance/CONTEXT.md` | `pipelines/film/06-seedance/prompt.md`; with no guide clip its last section |
| HappyWan | `pipelines/film/08-happywan/CONTEXT.md` | `pipelines/film/08-happywan/prompt.md` |
| MAGI-2 | `pipelines/film/09-magi/CONTEXT.md` | `pipelines/film/09-magi/prompt.md` |

## Do NOT load

- The other models' folders; pre-vis and blockout files (a direct job has no guide). A prompt written for another model: its form is not carried over.

## Process

1. `fp status <p>`. A cast member in the scene with no `about`: write it first (`fp cast <p> set <Name> --about "..."`), or ask if it cannot be read from the story.
2. Ask the one question. Then settle what this run is for: a performance (the lines and the faces; blocking only as far as the lines need it) or an action (the moment itself, no dialogue). A scene with both is one run as long as its lines and its action do not fall together; say which it is in the report.
   How much goes in one run: the whole scene when its length fits the model and it stands in one place. A longer scene is cut into runs at the turn of its beats, never in the middle of a line or an action, each as long as you can afford to make again: one bad shot costs the whole run.
3. `fp job <p> <sid> add <jid> --duration <the plan's runtime> --shots <ids> --target <t>` (a draft). The page calls it after its shots; when several runs make the same ones, add `--name "<what sets it apart, a few words>"`.
4. The pictures. A new job already sends the sheet of every cast member and the plate of every place in its shots, and the example pictures of the style in use; what it prints says which. Never leave one out: `fp job <p> <sid> ref <jid> fill` adds what is missing. A shot that names nobody although someone is in it: `fp shot <p> <sid> set <shot> --cast A,B --location "..."` first. Then add, of a cast member's set, the face and only the sides, expressions and details these shots show: `fp job <p> <sid> ref <jid> add <rNNN> --role character|location|look`. Someone with no picture at all: say so in the report.
5. `fp brief <p> <jid>`. What it lists as not said yet: decide it from the script and the plan and save it on its object with the command beside it; a fact marked [director] stays as it is. Then `fp brief` again and write the prompt from it alone, by that model's contract. It names every picture the job sends by its label and says what it is for (H3: `<Picture 1>`, counted in the order the job sends them; Seedance: `image_1`; HappyWan and MAGI-2: `Image 1`): who or what it shows, and that their face, clothes and the drawing style are kept as it shows them. A picture that is not named has no use. The look asked for is the look of those pictures. Every shot of the plan in order with its range, each character described as the cast entry has it, with the scene's own time of day, wardrobe, props and injuries (`fp continuity <p> list`). What a performer does is written as `performance-direction.md` gives it: brow, eyes, mouth and hands with their time, never the name of a feeling alone; something for the listener to do; no tic twice. A shot's want, change and reaction go in as what is seen of them; a shot's pause goes in at its place with its seconds, what stops and the one small thing that still moves, and no other stillness is written. An art style in use (`fp style <p> list --film F`) goes in whole, word for word, where that model's contract puts the look, and then nothing in the prompt asks for a photograph, film stock or real skin. Register: `fp art <p> <jid> prompt add -`, with the whole text as the call's `text` (fp names and writes the file).
6. `fp package <p> <jid>`: each prompt law the prompt breaks is a notice with its line; a picture that is not sent or not named, a shot or spoken words that are left out are ones too; fix those lines in a new version. Then `fp package <p> <jid> --write`. Fix every problem it lists that is a field; report the rest.
7. Report: length, shot count, anything added to the plan and why, what it does not hold (speech, sound), the package's problems. Name the button; start nothing.

## Outputs

- A draft job with shots, references, a registered prompt and `package.json`.

## Check

`fp package <p> <jid>` lists no problem that a field could fix and no picture, shot or spoken words that are left out, and no run was started.
