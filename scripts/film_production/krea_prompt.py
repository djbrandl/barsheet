"""A Krea 2 prompt as nine fields, and the check against the Krea guide. Pure functions; fp.py holds the commands.

The guide is one file of the ComfyUI workspace, _shared/models/krea/prompting.md, read only: its "Order of a new prompt"
list says what goes in each field, and guide() hands those lines to the form. The checks below are that file's rules, as
far as words can be checked; they judge the wording, never the picture. A field that fails is named; nothing is blocked.
The nine fields are the guide's slots in its order, with hair apart from skin, and body build beside skin.
Stdlib only."""
from __future__ import annotations

import hashlib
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
_SENTENCE = re.compile(r"""(?<=[.!?])\s+(?=["'“‘(\[A-Z0-9])""")
_COMMA = re.compile(r"(?<!\d),|,(?!\d)")  # not the one in 1,000
_SHORT = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|St|Prof|Sr|Jr|vs|Lt|Col|Capt|Sgt|Gen|Rev|Mt|e\.g|i\.e|approx|ca)|(?:^|[\s.])[A-Z])\.$")
# what stands between a pair of marks is never cut; an apostrophe inside a word is no mark
_WHOLE = re.compile(r"""\"[^\"]*\"|“[^”]*”|‘[^’]*(?:’(?=\w)[^’]*)*’|(?<!\w)'[^']*(?:'(?=\w)[^']*)*'(?!\w)""")
_BRACKETS = re.compile(r"\([^()\[\]{}]*\)|\[[^()\[\]{}]*\]|\{[^()\[\]{}]*\}")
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


def text_mark(prompt: str) -> str:
    """A prompt as a short mark: whether the one that was read is still the one on record."""
    return hashlib.sha1(prompt.encode("utf-8", "replace")).hexdigest()[:16]


def _parts(text: str, at: re.Pattern) -> list[str]:
    """A text cut where `at` finds a place for it, never inside quotes or brackets nor after Mr. or an initial."""
    held = _WHOLE.sub(lambda m: "\0" * len(m[0]), text)  # the same length, so a place in one is the place in the other
    while (more := _BRACKETS.sub(lambda m: "\0" * len(m[0]), held)) != held:
        held = more
    out, start = [], 0
    for m in at.finditer(text):
        before = text[:m.start()]
        if "\0" in held[m.start():m.end()] or (at is _SENTENCE and (
                _SHORT.search(before) or (before.endswith(" No.") and text[m.end()].isdigit()))):
            continue
        out.append(text[start:m.start()].strip())
        start = m.end()
    return [x for x in [*out, text[start:].strip()] if x]


def _cut(text: str) -> tuple[list[str], str]:
    """(its sentences, " "), or for a single line of phrases (them, ", ")."""
    text = " ".join(text.split())
    parts = _parts(text, _SENTENCE)
    phrases = _parts(text, _COMMA) if len(parts) == 1 else []
    return (phrases, ", ") if len(phrases) > 1 else (parts, " ")


def join(fields: dict) -> str:
    """The nine fields as the one paragraph that is sent, in the guide's order; an empty one leaves nothing."""
    out = []
    for text in text_of(fields).values():
        text = " ".join(text.split())
        out.append(text if re.search(r"""[.!?]["')”’]?$""", text) else text.rstrip(",;: ") + ".")
    return " ".join(out)


def split(prompt: str) -> dict:
    """A prompt written as one text, as the nine fields: a sentence goes where its first telling word belongs, one with none
    stays with the sentence before it, the first is the camera's. A single line of phrases is taken phrase by phrase. No
    word is dropped or changed inside a sentence or phrase; they stand in the guide's order, not the prompt's."""
    parts, glue = _cut(prompt or "")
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


def _place_words(about: str) -> tuple[list[str], list[str]]:
    """A place's own words as (background, light): its first part names the place; a later one goes to the light when that is
    the first thing it speaks of. The parts are its sentences, or the phrases of a single one."""
    parts, glue = _cut(about)
    back, light = parts[:1], []
    for part in parts[1:]:
        lit, seen = _CUES["light"].search(part), _CUES["background"].search(part)
        (light if lit and (not seen or lit.start() < seen.start()) else back).append(part)
    return ([", ".join(back)], [", ".join(light)] if light else []) if glue == ", " else (back, light)


def shown(entry: dict, cast: dict, places: dict, scenes: list = ()) -> tuple[dict | None, list[str], list[str]]:
    """(how it opens when it is a sheet or plate, its cast, its places) of a picture: those it is tagged with and those its
    description names, and with no place the one its scenes are all in."""
    def meant(key, known):
        tagged = [x for x in entry[key] if isinstance(x, str)] if isinstance(entry.get(key), list) else []
        about = entry["about"].strip() if isinstance(entry.get("about"), str) else ""
        return tagged + [n for n in known if n not in tagged and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", about, re.I)]

    kind, _, whose = str(entry.get("fills") or "").partition(":")
    opens = OPENS.get(kind)  # a sheet or plate: its description says whose it is, which no camera sees
    who, where = ([whose] if kind == "cast" else [], [whose] if kind == "location" else []) if opens else (
        meant("cast", cast), meant("locations", places))
    if not where and len(there := set().union(*(v["places"] for v in scenes))) == 1:
        where = list(there)
    return opens, who, where


def lock_words(locks: list, where: list[str]) -> tuple[list[dict], list[dict]]:
    """(the light locked for these places, the world's lens) among the locks, those with words."""
    has = [k for k in locks if isinstance(k, dict) and isinstance(k.get("text"), str) and k["text"].strip()]
    return [k for k in has if k.get("kind") == "light" and k.get("owner") in where], [k for k in has if k.get("kind") == "lens"]


def prefill(entry: dict, cast: dict, places: dict, locks: list, scenes: list = ()) -> dict:
    """The nine fields for an entry with no prompt, from what the world has written and nothing else: what the picture shows;
    (a sheet or plate opens as OPENS says); its cast and places in their own words, those it is tagged with and those its description names (with no place, the one
    its scenes are all in); what its scenes say of the time of day, the props and what each cast member wears and carries,
    where they agree; the light locked for the place and the world's lens. What is not written stays empty. scenes: the
    continuity.view of each, with its `places`."""
    def text(x):
        return x.strip() if isinstance(x, str) else ""

    def about(x):
        return text(x.get("about")) if isinstance(x, dict) else ""

    def agreed(values):
        values = [x for x in values if x]
        return values[0][0].upper() + values[0][1:] if len({" ".join(x.casefold().split()).strip(" .") for x in values}) == 1 else ""

    out = {k: [] for k in FIELDS}
    opens, who, where = shown(entry, cast, places, scenes)
    for k, words in (opens or split(about(entry))).items():
        out[k] += [words] if words else []
    for name in who:
        own = {f: agreed(v["cast"].get(name, {}).get(f) for v in scenes) for f in ("wardrobe", "props", "injuries")}
        words = split(about(cast.get(name)))
        words["clothing"] = own["wardrobe"] or words["clothing"]  # what they wear in this scene stands for what they mostly wear
        for k, x in words.items():
            more = {"arms": own["props"] and f"With {own['props'][0].lower()}{own['props'][1:]}", "skin": own["injuries"]}.get(k)
            out[k] += [f"{name}: {y}" if k == "camera" and not opens or len(who) > 1 else y for y in (x, more) if y]
    for name in where:
        back, light = _place_words(about(places.get(name)))
        out["background"] += back
        out["light"] += light + [text(k["text"]) for k in lock_words(locks, [name])[0]]
    if props := agreed(v["scene_props"] for v in scenes):
        out["background"].append(props)
    if time := agreed(v["time"] for v in scenes):
        out["light"].insert(0, f"It is {time[0].lower()}{time[1:]}")
    out["capture"] += [text(k["text"]) for k in lock_words(locks, [])[1]]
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
        if len(_parts(text, _SENTENCE)) > (4 if k == "skin" else 2):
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
    if not lines:
        return {}
    out = {k: " ".join(lines[str(n)].replace("*", "").replace("`", "") for n in SLOTS[k]) for k in FIELDS}
    if m := re.match(r"(hair[^,;]*)[,;] *(?:and )?then (.+)", out["skin"], re.I):  # one slot of the guide, two fields here
        out["hair"], out["skin"] = m[1].rstrip(".") + ".", m[2][0].upper() + m[2][1:]
    return out
