# Krea 2: the prompt of a picture

How a picture's prompt is written for Krea 2 on the director's own ComfyUI. The desk shows it as nine fields and checks it against the list below (`scripts/film_production/krea_prompt.py`).

One paragraph in plain sentences, one or two for each number. Not tags, not weights.

## Order of a new prompt

1. Camera angle and framing, who is in it (an age as "34yo") and what they are doing.
2. Head, gaze and expression.
3. Hair, then skin and what is on it.
4. Body build.
5. Clothing: fabric, colour and the state of each garment.
6. Each arm and hand placed, then the legs.
7. Background: named objects with their side.
8. Lighting with its direction and the shadows it makes.
9. A closing sentence on the capture or medium.

## Rules

- **Things one can point at, not adjectives.** "A chipped blue enamel mug on the left of the sink", not "a cosy kitchen". Praise words change nothing.
- **Everything that matters is said.** Clothes nobody described come from the model's average, or from a LoRA's own pictures.
- **A LoRA's trigger words stand first.** The desk puts them there.
- **At CFG 1, which Krea 2 Turbo runs at, the negative prompt does nothing.** What must not be there goes into a last sentence, as briefly as it can.
- **A head or body that is something else** is described whole, from its shape to its skin; one strange word beside a person's face gives a person's face.
- **Clothes nobody makes:** say "plain" and "without a logo", or lettering turns up.
- **Hands:** say what each one holds or rests on.
- **Weak at** written words, exact counts and exact places in the frame. A shape against the light is easier made by where the light stands than by the word silhouette.
- **A picture that is nearly right** keeps its seed and changes one sentence.
