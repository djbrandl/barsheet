"""A Krea 2 prompt as nine fields, and the check against the Krea guide. Pure functions; fp.py holds the commands.

The guide is one file of the ComfyUI workspace, _shared/models/krea/prompting.md, read only: its "Order of a new prompt"
list says what goes in each field, and guide() hands those lines to the form. The checks below are that file's rules, as
far as words can be checked; they judge the wording, never the picture. A field that fails is named; nothing is blocked.
The nine fields are the guide's slots in its order, with hair apart from skin, and body build beside skin.
Stdlib only."""
from __future__ import annotations

import re
from pathlib import Path

GUIDE = "_shared/models/krea/prompting.md"  # under comfy_home
FIELDS = ("camera", "head", "hair", "skin", "clothing", "arms", "background", "light", "capture")
LABELS = {"camera": "Camera, who and what they do", "head": "Head and gaze", "hair": "Hair", "skin": "Skin and body",
          "clothing": "Clothing", "arms": "Arms and legs", "background": "Background", "light": "Light",
          "capture": "Capture look"}
SLOTS = {"camera": (1,), "head": (2,), "hair": (3,), "skin": (3, 4), "clothing": (5,), "arms": (6,), "background": (7,),
         "light": (8,), "capture": (9,)}  # the numbers of the guide's list that a field holds
PERSON = ("head", "hair", "skin", "clothing", "arms")  # the fields only a picture with somebody in it has
FIELD_MAX = 1500

# the words a sentence is known by; the earliest in the sentence decides its field
_CUES = {k: re.compile(r"\b(?:" + v + r")\b", re.IGNORECASE) for k, v in {
    "camera": r"captured (?:from|at|in)|camera|close-up|closeup|medium shot|wide shot|full shot|full-body shot|\d+ ?mm|eye[- ](?:level|height)|"
              r"low angle|high angle|framed|framing",
    "head": r"heads?|gaze|gazes|gazing|eyes?|expression|face|facial|lips?|mouth|smil\w+|looks? (?:at|toward|towards|directly|down|up|off|away)|looking",
    "hair": r"hair|hairstyle|haired|braids?|braided|ponytail|bob|bangs|curls|fringe|plaits?|bun|beard|moustache|bald",
    "skin": r"skin|complexion|freckles?|tattoos?|piercings?|jewell?ery|earrings?|necklace|bracelets?|rings?|tan lines|scars?|"
            r"body|build|physique|figure|slender|muscular|stocky|waist|hips|breasts?|chest|torso|makeup",
    "clothing": r"wears|wearing|dressed|clothing|outfit|clad|garments?|dress|shirt|t-shirt|jacket|coat|skirt|jeans|trousers|"
                r"pants|sweater|robe|cloak|armou?r|uniform|boots|shoes|gown|bikini|lingerie|hat",
    "arms": r"(?:right|left|both|her|his|their|one|other) (?:arms?|hands?)|arms?|hands?|fingers?|legs?|knees?|thighs?|feet",
    "background": r"background|backdrop|behind (?:her|him|them)|surroundings|setting|environment|scene|walls?|windows?|"
                  r"floor|furniture|shelves|street|trees?|sky",
    "light": r"light|lighting|lit|illuminat\w+|sun|sunlight|shadows?|glow|daylight|lamplight|backlit|candlelight",
    "capture": r"photographic style|photograph(?:y|ic)?|photo style|style is|the style|aesthetic|the image (?:has|is|features)|film grain|grain|"
               r"digital (?:capture|photo\w*|illustration|painting)|shot on|illustration|painting|rendered|quality",
}.items()}
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[\"'(A-Z0-9])")
_WHO = re.compile(r"\b(?:\d{1,2} ?yo|wom[ae]n|m[ae]n|girls?|boys?|person|people|child(?:ren)?|figures?|crowd|couple|she|he|they)\b", re.I)

_DIRECTION = re.compile(r"\b(?:left|right|above|below|behind|overhead|front|side|sides|beside|back|from|through|under|"
                        r"backlit|rim|low sun|top|underneath)\b", re.I)
_SIDE = re.compile(r"\b(?:left|right|behind|above|below|cent(?:re|er)|middle|beside|either side|both sides|front|foreground|"
                   r"far (?:end|wall|side)|horizon|corner|under|beyond|next to|along|opposite)\b", re.I)
_PLAIN = re.compile(r"\b(?:plain|seamless|blank|empty|bare|solid|studio)\b", re.I)
_FRAMING = re.compile(r"\b(?:close-?up|medium|wide|full(?:[- ]body)?|portrait|waist|knees?|shoulders?|chest|bust|head-to-toe|"
                      r"cowboy|three-quarter shot|long shot|establishing|panorama\w*|tight|two-shot)\b", re.I)
_ANGLE = re.compile(r"\b(?:angle|eye[- ](?:level|height)|overhead|bird'?s[- ]eye|worm'?s[- ]eye|top[- ]down|from (?:above|below|"
                    r"behind|the (?:side|front|left|right|back)|a low|a high|low|high)|slightly (?:above|below)|\w+ level|looking (?:down|up)\w*|profile|three-quarter|straight on|head-on|low|high)\b", re.I)
_AGE = re.compile(r"\b\d{1,3}[- ]years?[- ]olds?\b", re.I)
_WEIGHT = re.compile(r"\([^()]+:\s*\d+(?:\.\d+)?\)|<lora:|\b[a-z]+_[a-z_]+\b")
_PRAISE = re.compile(r"\b(?:masterpiece|best quality|high quality|highest quality|ultra[- ]detailed|highly detailed|hyper[- ]?detailed|"
                     r"8k|4k|uhd|award[- ]winning|stunning|breathtaking|gorgeous|beautiful|amazing|epic|perfect|trending on \w+)\b", re.I)
_QUOTED = re.compile('["“][^"“”]+["”]')


def words_of(entry: dict) -> str:
    """The prompt of an entry; "" for one written by hand as anything but words."""
    return entry["prompt"] if isinstance(entry.get("prompt"), str) else ""


def text_of(x) -> dict:
    """The fields that hold words, of whatever is on record."""
    return {k: x[k].strip() for k in FIELDS if isinstance(x, dict) and isinstance(x.get(k), str) and x[k].strip()}


def join(fields: dict) -> str:
    """The nine fields as the one paragraph that is sent, in the guide's order; an empty one leaves nothing."""
    out = []
    for text in text_of(fields).values():
        text = " ".join(text.split())
        out.append(text if re.search(r"""[.!?]["')]?$""", text) else text.rstrip(",;: ") + ".")
    return " ".join(out)


def split(prompt: str) -> dict:
    """A prompt written as one text, as the nine fields: a sentence goes where its first telling word belongs, one with none
    stays with the sentence before it, the first is the camera's. A single line of phrases is taken phrase by phrase. No
    word is dropped."""
    text = " ".join((prompt or "").split())
    parts, glue = [x for x in _SENTENCE.split(text) if x], " "
    if len(parts) == 1 and "," in text:
        parts, glue = [x.strip() for x in text.split(",") if x.strip()], ", "
    out, at = {k: [] for k in FIELDS}, "camera"
    for i, part in enumerate(parts):
        found = sorted((m.start(), FIELDS.index(k), k) for k, cue in _CUES.items() if (m := cue.search(part)))
        at = "camera" if i == 0 else found[0][2] if found else at
        out[at].append(part)
    return {k: glue.join(v) for k, v in out.items()}


def fields_of(entry: dict) -> tuple[dict, bool]:
    """(the nine fields of a library entry, whether they are the ones on record). On record only while they still say the
    entry's prompt: a prompt changed as one text is split again."""
    prompt, kept = words_of(entry), text_of(entry.get("prompt_fields"))
    if kept and join(kept) == prompt:
        return {k: kept.get(k, "") for k in FIELDS}, True
    return split(prompt), False


# how a sheet and a plate open, by the house rule for each (pipelines/film/04-character-sheets, craft/design-method.md)
OPENS = {"cast": {"camera": "A full-body shot at eye level, one figure, whole and alone", "background": "A plain white background",
                  "light": "Soft, even light from the front, with a soft shadow on the floor"},
         "location": {"camera": "A wide shot at eye level of the place, with nobody in it"}}


def prefill(entry: dict, cast: dict, places: dict, locks: list) -> dict:
    """The nine fields for an entry with no prompt, from what the world has written: what the picture shows, its cast and
    places in their own words, and the light locked for a place. Nothing is made up; what is not written stays empty."""
    def about(x):
        return x["about"].strip() if isinstance(x, dict) and isinstance(x.get("about"), str) else ""

    out = {k: [] for k in FIELDS}
    opens = OPENS.get(str(entry.get("fills") or "").partition(":")[0], {})
    if opens:  # a sheet or plate: its own description says whose it is, which no camera sees
        for k, text in opens.items():
            out[k].append(text)
    elif about(entry):
        out["camera"].append(about(entry))
    for name in entry.get("cast") or []:
        for k, text in split(about(cast.get(name))).items():
            if text:
                out[k].append(f"{name}: {text}" if k == "camera" and not opens else text)
    for name in entry.get("locations") or []:
        if about(places.get(name)):
            out["background"].append(about(places[name]))
        out["light"] += [k["text"].strip() for k in locks if isinstance(k, dict) and k.get("kind") == "light"
                         and k.get("owner") == name and isinstance(k.get("text"), str) and k["text"].strip()]
    return {k: " ".join(x if x[-1] in ".!?" or x is v[-1] else x + "." for x in v) for k, v in out.items()}


def check(fields: dict, someone: bool = False, recipe: dict | None = None) -> list[dict]:
    """What the guide asks that the words do not do: [{field, label, says, note}]. note: worth a look, not a failure; a
    prompt passes when every row is a note. `someone`: the picture names cast, so the person's fields are asked for."""
    has, out = text_of(fields), []

    def say(field, words, note=False):
        out.append({"field": field, "label": LABELS.get(field, "The look"), "says": words, "note": note})

    someone = someone or any(k in has for k in PERSON) or bool(_WHO.search(has.get("camera", "")))
    for k in FIELDS:
        text = has.get(k)
        if not text:
            if k not in PERSON or someone:
                say(k, "Nothing is written.")
            continue
        if k == "camera" and not _ANGLE.search(text):
            say(k, "It names no camera angle.")
        if k == "camera" and not _FRAMING.search(text):
            say(k, "It names no framing.")
        if k == "arms" and not re.search(r"\b(?:arms?|hands?|elbows?|fingers?|fists?|paws?|wings?|claws?)\b", text, re.I):
            say(k, "It places no arm or hand.")
        if k == "background" and not _SIDE.search(text) and not _PLAIN.search(text):
            say(k, "It gives no object a side.")
        if k == "light" and not _DIRECTION.search(text):
            say(k, "It gives the light no direction.")
        if k == "light" and not re.search(r"\bshad(?:ows?|owless|owy|e)\b", text, re.I):
            say(k, "It says nothing about the shadows.")
        if m := _AGE.search(text):
            say(k, f"An age is written as a number and yo, like 34yo: '{m[0]}'.")
        if m := _WEIGHT.search(text):
            say(k, f"Krea reads sentences, not tags or weights: '{m[0]}'.")
        if m := _PRAISE.search(text):
            say(k, f"'{m[0]}' names nothing a camera sees. Say what is there.")
        if "8score" in text.lower():
            say(k, "The 8score line is a watermark of the recipes the order came from. Leave it out.")
        if len(_SENTENCE.split(text)) > (4 if k == "skin" else 2):
            say(k, "It is longer than the guide's one or two sentences.", True)
        if re.search(r"\bsilhouettes?\b", text, re.I):
            say(k, "Words alone do not make a silhouette: the face still gets lit.", True)
        if _QUOTED.search(text):
            say(k, "Krea is weak at written words in the picture.", True)
    r = recipe if isinstance(recipe, dict) else {}
    s, p = (r.get(k) if isinstance(r.get(k), dict) else {} for k in ("sampler", "prompts"))
    if s.get("cfg") == 1 and p.get("negative"):
        say("look", "At CFG 1 the negative prompt does nothing. Write what must stay out at the end of the prompt.", True)
    return out


def passes(rows: list[dict]) -> bool:
    return all(x["note"] for x in rows)


_guide: dict[str, tuple] = {}


def guide(home: Path) -> dict:
    """What the workspace's guide says goes in each field, {field: its words}; {} when it is not there or its list no
    longer has the nine slots these fields and checks were written for."""
    f = Path(home) / GUIDE
    try:
        mark = f.stat().st_mtime_ns
        if _guide.get(str(f), (None,))[0] != mark:
            part = re.search(r"^## Order of a new prompt.*?$(.*?)(?=^## |\Z)", f.read_text(encoding="utf-8"), re.M | re.S)
            lines = dict(re.findall(r"^(\d+)\. +(.+?)\s*$", part[1] if part else "", re.M))
            _guide[str(f)] = (mark, lines if set(lines) == {str(n) for n in range(1, 10)} else {})
        lines = _guide[str(f)][1]
    except (OSError, ValueError):
        return {}
    return {k: " ".join(lines[str(n)].replace("*", "").replace("`", "") for n in SLOTS[k]) for k in FIELDS} if lines else {}
