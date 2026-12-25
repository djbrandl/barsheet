"""Check a prompt that gives each shot its time ("0-4s:") against its model's guide: HappyWan's pipelines/film/08-happywan/prompt.md,
MAGI-2's pipelines/film/09-magi/prompt.md (a paid model whose `timed` is set, core/paid_model.py). Seedance's grammar is prompt_lint.lint.

    python scripts/film_production/guide_lint.py <prompt file> --target happywan|magi --duration S [--images N] [--videos N] [--audios N] [--music]

rows() is what the desk and `fp package` show beside a job aimed at such a model, at every quality. Notices: nothing is refused for
them. What no program can judge is named on its row (`read`). The director's own prompt laws are prompt_lint.laws. Stdlib only.
"""
import argparse
import re
import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import prompt_lint as pl  # noqa: E402
from film_production.core import idents  # noqa: E402
from film_production.core.paid import PAID  # noqa: E402
from film_production.core.paid_model import KINDS  # noqa: E402

LONG_S = 15  # from here on a take without timed shots drifts
SHORTEST_S = 0.5  # a shot shorter than this is not made as one
WORDS_PER_S = 3  # spoken faster than this, words are rushed or dropped
SPLIT = re.compile(r"\b(?:hard|jump|smash|match) cuts?\b|\bcuts? to\b|\bshot \d", re.I)
ONE_TAKE = re.compile(r"\b(?:no cuts|one (?:continuous |single )?(?:take|shot)|single (?:take|shot)|continuous shot)\b", re.I)
JOB = re.compile(r"^\W{0,3}(?:'s\b|is\b|are\b|sets?\b|shows?\b|gives?\b|owns?\b|holds?\b|defines?\b|plays?\b|[:=(]|[-–—] )", re.I)
TAKEN_FROM = re.compile(r"\b(?:from|of|in|as in|follow|match|like|with|use|by|on)\s+(?:the\s+)?$", re.I)
QUOTED = re.compile(r"[“\"]([^”\"\n]{2,400})[”\"]")
SPEAKS = re.compile(r"\b(?:says?|said|saying|asks?|answers?|repl(?:y|ies)|whispers?|murmurs?|mutters?|shouts?|yells?|calls?|cries|screams?|"
                    r"sings?|speaks?|tells?|adds?|begins?|continues?|reads?|voice|voiceover|narrat\w+|line|lyrics?)\b", re.I)
WRITTEN = re.compile(r"\b(?:sign|title|label|lettering|letters?|logo|text|caption|poster|card|screen|book|page|plate|engrav\w+|written|"
                     r"printed|called|named|word)\b[^.\n]{0,40}$", re.I)
BARE_SPEECH = re.compile(r"\b(?:says?|asks?|whispers?|shouts?|answers?)\b[^.:\n\"“]{0,80}:[ \t]*(?=[A-Za-z])", re.I)
SOUND = re.compile(r"^[ \t>*_#-]*(?:sound|audio|sound design|soundscape|sfx)\b[ \t*_]*(?::|[-–—]|$)", re.I | re.M)
NO_MUSIC = re.compile(r"\b(?:no|without(?: any)?|zero|never any)\s+(?:\w+,?\s+){0,3}(?:or\s+)?(?:music|score|soundtrack)\b|\bmusic\s*:\s*(?:none|no\b)", re.I)
MUSIC = re.compile(r"\b(?:music|musical score|soundtrack|songs?)\b", re.I)
EVERY = re.compile(r"\b(?:same|unchanged|identical|consistent|throughout|every shot|all shots|whole time|entire (?:clip|film|take))\b", re.I)
DRAWN = re.compile(r"\b(?:anime|cel[- ]shad\w+|cartoon|hand[- ](?:drawn|painted)|watercolou?r|painterly|brush ?strokes?|brushwork|illustrat\w+|"
                   r"comic[- ]book|graphic novel|stop[- ]motion|claymation|clay|felt|2D|3D animat\w+|animated|animation|ink(?:ed)? (?:outlines?|lines?))\b", re.I)
REAL = re.compile(r"\b(?:photo-?\s?real\w*|8k|live[- ]action|real skin|skin (?:pores|texture)|pores|film stock|film grain|35 ?mm film|"
                  r"photograph(?:ed|ic)?)\b", re.I)


def _named(m_, text):
    """[(kind, number, start, end)] of every file the prompt names."""
    return [((m.group(1) or m.group(3)).lower(), int(m.group(2) or m.group(4)), m.start(), m.end()) for m in m_.NAMES.finditer(text)]


def _files(m_, text, sent):
    out, seen = [], {}
    for kind, n, a, b in _named(m_, text):
        seen.setdefault((kind, n), []).append((a, b))
    for kind, count in sent.items():
        out += [(0, f"{m_.file_name(kind, n)} is sent and the prompt never names it") for n in range(1, count + 1) if (kind, n) not in seen]
    out += [(at[0][0], f"{m_.file_name(*key)} is named, and the job sends {sent[key[0]] or 'no'} {key[0]}{'' if sent[key[0]] == 1 else 's'}")
            for key, at in seen.items() if not 1 <= key[1] <= sent[key[0]]]
    return out, {k: v for k, v in seen.items() if 1 <= k[1] <= sent[k[0]]}


def _jobs(m_, text, seen):
    """Each file is said once to be or to give something: "Image 1 is the Baker", "the face from Image 1"."""
    return [(at[0][0], f"nothing says what {m_.file_name(*key)} is for: “{m_.file_name(*key)} is ...”, and what to keep of it")
            for key, at in seen.items()
            if not any(JOB.match(text[b:b + 20]) or TAKEN_FROM.search(text[max(0, a - 24):a]) for a, b in at)]


def _times(text, shots, duration):
    if not shots:
        cuts = next((m for m in SPLIT.finditer(text) if not pl.DENIED.search(text[:m.start()][-40:])), None)
        if cuts and not ONE_TAKE.search(text):
            return [(cuts.start(), "shots, and no time range before each (“0-4s: ...”)")]
        if duration and duration > LONG_S:
            return [(0, f"{duration:g} s with no time ranges: over {LONG_S} s, write each part with its own (“0-4s: ...”)")]
        return []
    out, was = [], 0.0
    for i, (at, _, _, a, b) in enumerate(shots, 1):
        if b <= a:
            out.append((at, f"shot {i} ends at {b:g} s and begins at {a:g} s"))
        elif abs(a - was) > 0.05:
            out.append((at, f"the first shot begins at {a:g} s, not at 0" if i == 1 else
                        f"shot {i} begins at {a:g} s and the one before it ends at {was:g} s"))
        was = max(b, was)
    out += [(at, f"shot {i} is {b - a:g} s long: too short to be seen") for i, (at, _, _, a, b) in enumerate(shots, 1) if 0 < b - a < SHORTEST_S]
    if duration and abs(was - duration) > 0.05:
        out.append((shots[-1][0], f"the last shot ends at {was:g} s and the job is {duration:g} s long: "
                                  "the times have to fill it exactly"))
    return out


def _speech(text, shots):
    out = []
    for m in QUOTED.finditer(text):
        said, after = m.group(1), text[m.end():m.end() + 80]
        begins = max((a for _, a, *_ in shots if a <= m.start()), default=0)  # its own shot's words, not those of the one before
        before = text[max(begins, m.start() - 160):m.start()].rstrip()
        before = before[before.rfind("\n") + 1:]  # its line; for words on a line of their own the line above: "She says:"
        if WRITTEN.search(before) and not SPEAKS.search(before[-60:]):
            continue  # words that are seen, not heard
        speaker = SPEAKS.search(before) or SPEAKS.search(after.split("\n")[0]) or re.search(r":\s*$", before)
        if not speaker:
            out.append((m.start(), f"“{said[:40]}”: nothing says who speaks it, and how"))
    for i, (_, a, b, t0, t1) in enumerate(shots, 1):
        lines = [m for m in QUOTED.finditer(text, a, b) if not WRITTEN.search(text[max(a, m.start() - 60):m.start()])]
        n = sum(len(m.group(1).split()) for m in lines)
        if lines and t1 > t0 and n / (t1 - t0) > WORDS_PER_S:
            out.append((lines[0].start(), f"{n} spoken words in the {t1 - t0:g} s of shot {i}: rushed, or words get lost"))
    out += [(m.start(), "spoken words without quotes") for m in BARE_SPEECH.finditer(text)]
    return out


def _sound(text, music):
    out = []
    if not SOUND.search(text) and not NO_MUSIC.search(text):
        out.append((len(text.rstrip()) - 1, "no Sound line after this one: the model makes its own"))
    elif not music and not NO_MUSIC.search(text):
        hit = MUSIC.search(text)
        out.append((hit.start(), f"“{hit.group(0)}”: a score is written, and none was asked for") if hit else
                   (SOUND.search(text).start(), "it does not say “No music”: the model may add some"))
    return out


def _keeps(m_, text, shots):
    if len(shots) < 2:
        return []
    tail = text[min(shots[-1][1], len(text)):]
    return [] if EVERY.search(tail) or EVERY.search(text[:shots[0][0]]) else [
        (len(text.rstrip()) - 1, f"no {m_.keeps} line after this one: the same people, clothes, props and light in every shot")]


def _style(text):
    drawn = next((m for m in DRAWN.finditer(text) if not pl.DENIED.search(text[:m.start()][-40:])), None)
    return [(m.start(), f"“{m.group(0)}” beside “{drawn.group(0)}”: it pulls a drawn look to live action")
            for m in REAL.finditer(text) if not pl.DENIED.search(text[:m.start()][-40:])] if drawn else []


def rows(target, text, images=0, videos=0, audios=0, duration=None, music=False):
    """[{"id", "law", "state": ok | broken, "why", "hits": [{"line", "words", "says"}], "read", "listed"}], as prompt_lint.laws has them.
    target: a paid model whose prompt is timed."""
    m_ = PAID[target]
    text = text.replace("\r\n", "\n").replace("’", "'")
    p, shots = pl._Prompt(text, target, duration), pl.timed_shots(text)
    wrong, seen = _files(m_, text, {"image": images, "video": videos, "audio": audios})
    out = []

    def row(key, law, hits, read=None):
        hits = [{"line": p.line(at), "words": p.words_at(at) if at else None, "says": s} for at, s in sorted(dict.fromkeys(hits))]
        out.append({"id": f"{target}-{key}", "law": law, "state": "broken" if hits else "ok", "why": None, "hits": hits, "read": read,
                    "listed": False})

    row("files", "Every file that is sent is named, as Image 1, Video 1 or Audio 1, and no other", wrong)
    row("jobs", "Every file has one job", _jobs(m_, text, seen), "whether a picture is described again instead of being shown")
    row("times", "A time range before every shot, from 0 to the job's end", _times(text, shots, duration),
        "whether each shot has one main action and says how it ends")
    row("speech", "Spoken words in quotes, with who says them, and time to say them", _speech(text, shots),
        "whether everyone in the shot has a place, and the speaker's mouth is in sight")
    row("sound", "Sound on purpose: each one named, and “No music” unless you asked for a score", _sound(text, music))
    row("rules", "What stays the same is said once, for every shot", _keeps(m_, text, shots))
    row("style", "A drawn look has no words for real film", _style(text))
    row("length", f"{m_.prompt_max:,} characters at most", [(m_.prompt_max, f"{len(text):,} characters in all: it is refused")]
        if len(text) > m_.prompt_max else [])
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("prompt", help="the prompt text file (jobs/<jid>/prompt.txt)")
    ap.add_argument("--duration", type=float, required=True, help="the job's seconds")
    ap.add_argument("--target", choices=[m.id for m in PAID.values() if m.timed], required=True, help="the model it is for")
    for kind in KINDS:
        ap.add_argument(f"--{kind}s", type=int, default=0, help=f"how many {kind} files the job sends")
    ap.add_argument("--pause", type=float, action="append", default=[], help="the seconds a shot holds still on purpose, 0 for none: once for each shot, in order")
    ap.add_argument("--music", action="store_true", help="a score was asked for")
    a = ap.parse_args()
    text = idents.read(a.prompt)
    found = [*rows(a.target, text, a.images, a.videos, a.audios, a.duration, a.music), *pl.laws(text, a.target, a.duration, a.music, a.pause)]
    for r in found:
        print(f"  [{ {'ok': 'OK', 'broken': 'FIX'}.get(r['state'], 'READ') }] {r['law']}")
        for x in r["hits"]:
            print(f"         - line {x['line']}: {x['says']}")
    n = sum(r["state"] == "broken" for r in found)
    print(f"{n or 'Nothing'} to mend")
    sys.exit(1 if n else 0)


if __name__ == "__main__":
    main()
