"""Working on the cut from the command line: the pieces of a scene (fp scene P cut) and the cuts of a film (fp cut P). What plays, and when, is
core/cut.py's answer; what is stored, core/cuts.py's. fp.py hands itself in, as to things.py."""
from __future__ import annotations

from film_production.core import cut, cuts, mix

SAID = {"earlier": "{} plays earlier", "later": "{} plays later", "off": "{} is left out", "on": "{} is back", "again": "{} plays once more",
        "planned": "plays as planned", "trim": "{} is trimmed", "whole": "{} plays its planned part"}
ONE = {"again", "take", "trim", "whole", "earlier", "later", "off", "sound"}  # of a piece that plays


def _piece(fp, L, a, sc: dict, shots: list[dict]) -> dict:
    """The piece a command is about: --piece, else the shot's first; for one that was left out, what is kept of it."""
    c, sid = cuts.of(L.data, sc), sc["id"]
    timed = {cut.short_id(sc, s["id"]): s["id"] for s in shots if cut.range_of(s)}
    if a.piece:
        p = next((p for p in (*cuts.pieces(c, sid), *cuts.left(c, sid)) if p["id"] == a.piece), None)
        if p is None or cut.short_id(sc, p["shot"]) not in timed or a.shot and cut.short_id(sc, a.shot) != cut.short_id(sc, p["shot"]):
            raise fp.refusal("This piece is not in the cut any more. Load the page again.")
        return p
    if cut.short_id(sc, a.shot) not in timed:
        raise fp.refusal(f"Scene {sid} has no shot {a.shot} with a time.", ", ".join(timed) or "no shot has a time yet")
    there, aside = cuts.pieces(c, sid, a.shot), cuts.left(c, sid, a.shot)
    return ([*aside, *there] if a.value_ == "on" else [*there, *aside])[0]


def _trim(fp, L, a, sc: dict, shots: list[dict], p: dict) -> bool:
    """A piece plays from --from to --to of its take's file, its own sound from --lead before the picture to --tail after it; what is not
    given stays as it is. `whole`: as planned again."""
    now_ = cut.source_of(L.data, sc, shots, p)
    if not now_:
        raise fp.refusal("No version of this shot is in the cut yet, so there is nothing to trim.", f"fp take {L.cli} JOB TAKE approve")
    if a.value_ == "whole":
        return cuts.set_trim(p, None)
    was = cuts.trim(p)
    pick = lambda given, old: old if given is None else round(given, 3)  # noqa: E731
    lo, hi = pick(a.from_, now_[0]), pick(a.to, now_[1])
    lead, tail = pick(a.lead, was.get("lead_s") or 0), pick(a.tail, was.get("tail_s") or 0)
    if lo < 0 or hi - lo < cut.TRIM_LEAST_S - 1e-6:
        raise fp.refusal(f"A shot starts at 0 s of its version or later, and plays at least {cut.TRIM_LEAST_S} s.")
    lead = min(lead, lo)  # there is no sound before the file starts
    if -lead - tail > hi - lo - 1e-6:
        raise fp.refusal("Its sound would end before it starts.")
    return cuts.set_trim(p, {"in_s": fp.num(lo), "out_s": fp.num(hi), **{k: fp.num(v) for k, v in (("lead_s", lead), ("tail_s", tail)) if v}})


def _sound(fp, L, a, sc: dict, p: dict) -> bool:
    """How a piece's own sound is heard, whichever version plays; what is not given stays as it is."""
    if not cut.playing(L.data, sc, p):
        raise fp.refusal("No version of this shot is in the cut yet, so it has no sound of its own.", f"fp take {L.cli} JOB TAKE approve")
    within = lambda what, x, span, unit: None if x is None else fp.num(fp.audio_range(what, x, *span, unit))  # noqa: E731
    return cuts.set_mix(p, gain_db=within("The volume", a.gain_db, fp.AUDIO_GAIN, "dB"), mute=None if a.mute is None else a.mute == "on",
                        fade_in_s=within("The fade in", a.fade_in_s, fp.AUDIO_FADE, "s"), fade_out_s=within("The fade out", a.fade_out_s, fp.AUDIO_FADE, "s"))


def _choose(fp, L, a, sc: dict, p: dict) -> bool:
    """This piece plays another take that shows its shot; the shot's other pieces keep theirs."""
    found = cut.takes_of(sc, p["shot"])
    at = next(((jb, t) for jb, t in found if cuts.ref(jb, t) == a.take), None)
    if at is None:
        raise fp.refusal(f"{a.take} is not a version that shows {p['shot']}.", ", ".join(cuts.ref(*x) for x in found) or "no version shows it yet")
    if at[1].get("verdict") == "rejected":
        raise fp.refusal("This version is set aside. Use it on Shoot first.", f"fp take {L.cli} {at[0]['id']} {at[1]['n']} approve")
    if p["take"] == a.take:
        return False
    cut.choose(p, *at)
    at[0].pop("rehearses", None)  # used in the film: a run like any other
    return True


def arrange(fp, L, a) -> int:
    """A scene's pieces moved, left out, trimmed, put back, used again or given another take on the cut alone: the plan and the runs stay as they
    are. A sound goes with the piece it lies under; a song stays."""
    whole = a.value_ == "sound" and bool(a.take) and not (a.shot or a.piece)  # every piece of the scene that plays that version
    if not a.sid or a.value_ not in cut.STEPS or (a.value_ != "planned") != bool(a.shot or a.piece or whole):
        raise fp.refusal("Name the scene, what to do and the shot.",
                         f"fp scene {L.cli} cut SID earlier|later|off|on|again|whole --shot SHOT [--piece PIECE] | fp scene {L.cli} cut SID take --shot SHOT "
                         f"--take JOB/N | fp scene {L.cli} cut SID trim --shot SHOT --from S --to S --lead S --tail S | fp scene {L.cli} cut SID sound --shot SHOT --mute on|off --gain DB --fade-in S --fade-out S "
                         f"| the same for all of a version: fp scene {L.cli} cut SID sound --take JOB/N --gain DB | fp scene {L.cli} cut SID planned")
    given = [x for x in (a.from_, a.to, a.lead, a.tail) if x is not None]
    if bool(given) != (a.value_ == "trim"):
        raise fp.refusal("A trim says where the shot starts and ends in its version, in seconds, or where its sound does.",
                         f"fp scene {L.cli} cut SID trim --shot SHOT --from S --to S --lead S --tail S")
    if any(x is not None for x in (a.gain_db, a.mute, a.fade_in_s, a.fade_out_s)) != (a.value_ == "sound"):
        raise fp.refusal("Say what changes of the shot's own sound.",
                         f"fp scene {L.cli} cut SID sound --shot SHOT --mute on|off --gain DB --fade-in S --fade-out S")
    if bool(a.take) != (a.value_ == "take") and not whole:
        raise fp.refusal("Say which version plays.", f"fp scene {L.cli} cut SID take --shot SHOT --take JOB/N")
    data, sc = L.data, fp.find_scene(L.data, a.sid)
    shots = fp.sibling("cut_reel").shots_of(L, sc)[0]
    cut.settle(data, sc, shots)
    p = _piece(fp, L, a, sc, shots) if a.value_ != "planned" and not whole else None
    its = [x for x in cuts.pieces(cuts.of(data, sc), sc["id"]) if (on := cut.playing(data, sc, x)) and cuts.ref(*on) == a.take] if whole else [p]
    if whole and not its:
        raise fp.refusal(f"Version {a.take} is not in the cut of {sc['id']}, so its sound is not heard there.", f"fp take {L.cli} JOB TAKE approve")
    c, step, sid = cuts.of(data, sc), a.value_, next((s["id"] for s in shots if p and cut.short_id(sc, s["id"]) == cut.short_id(sc, p["shot"])), None)
    aside = p is not None and any(p is x for x in c["left_out"])
    if aside == (step != "on") and p is not None:
        if aside and step in ONE - {"off"}:
            raise fp.refusal("This shot is left out of the cut. Put it back first.", f"fp scene {L.cli} cut {sc['id']} on --shot {sid}")
        print("nothing changed")
        return 0
    if step == "off" and len([x for x in cut.lined(data, sc, shots)]) < 2:
        raise fp.refusal("It is the only shot left on the cut.", f"fp scene {L.cli} cut {sc['id']} planned")
    before, at = cut.moments(data, sc, shots), cut.sound_times(data, sc, shots)
    if not (_trim(fp, L, a, sc, shots, p) if step in ("trim", "whole") else _choose(fp, L, a, sc, p) if step == "take"
            else any([_sound(fp, L, a, sc, x) for x in its]) if step == "sound" else cut.arrange(data, sc, shots, step, p)):
        print("nothing changed")
        return 0
    if step != "take":  # another take's file has other moments: nothing of the old one is in it
        cut.follow(data, sc, before, cut.moments(data, sc, shots))
    said = f"{a.take if whole else sid} has its own sound at {mix.of(its[0].get('mix'))['gain_db']:g} dB{mix.said(its[0].get('mix') or {})}" if step == "sound" else SAID[step].format(sid) if step in SAID else f"{sid} plays take {a.take}"
    now_ = cut.sound_times(data, sc, shots)
    if moved := sum(1 for k, t in now_.items() if abs(t - at[k]) > 1e-6):
        said += f", {moved} {'sound' if moved == 1 else 'sounds'} moved along"
    L.save(f"cut of {sc['id']}: {said}")
    print(fp.desk_event(f"cut of {sc['id']}: {said}"))
    return 0


def cmd_cut(fp, a) -> int:
    """The cuts of a film: list | new [--name N] | set CUT [--name N] [--note T] | use CUT | remove CUT. One is in use: the Cut page shows it and Save the
    film saves it. A new one is a copy of it and is the one in use from then on."""
    L = fp.Ledger(a.project).load()
    film = cuts.start(fp.pick_film(L.data, a.film))
    where = f" of film {film['id']}" if len(L.data["films"]) > 1 else ""
    if a.op == "list":
        for c in film["cuts"]:
            n = len([p for p in c["pieces"] if p["take"]])
            print(f"{c['id']} {cuts.called(c)}{'  [in use]' if c['id'] == film['cut'] else ''}: {len(c['pieces'])} pieces, {n} with a version, {len(c['sounds'])} sounds"
                  + (f" - {c['note']}" if c["note"] else ""))
        return 0
    if (a.name is not None or a.note is not None) and a.op not in ("new", "set"):
        raise fp.refusal("A name and a note go with a new cut, or with `set`.", f"fp cut {L.cli} set CUT --name N")
    if a.op == "new":
        if a.cut:
            raise fp.refusal("A new cut gets its own number.", f"fp cut {L.cli} new [--name N]")
        name, note = _name(fp, film, a.name or "", None), fp.free_text(a.note or "", "the note", 500)
        c = cuts.another(film, name, fp.actor(), fp.now())
        c["note"] = note
        return _done(L, f"cut {c['id']}{where} added as a copy, and in use: {cuts.called(c)}")
    c = next((x for x in film["cuts"] if x["id"] == a.cut), None)
    if c is None:
        raise fp.refusal(f"This film has no cut {a.cut or '(none named)'}.", ", ".join(x["id"] for x in film["cuts"]))
    if a.op == "set":
        if a.name is None and a.note is None:
            raise fp.refusal("Say its new name or its new note.", f"fp cut {L.cli} set {c['id']} --name N")
        new = {**({"name": _name(fp, film, a.name, c)} if a.name is not None else {}),
               **({"note": fp.free_text(a.note, "the note", 500)} if a.note is not None else {})}
        if all(c[k] == v for k, v in new.items()):
            print("nothing changed")
            return 0
        c.update(new)
        return _done(L, f"cut {c['id']}{where} is called {cuts.called(c)}" if "name" in new else f"cut {c['id']}{where} has a new note")
    if a.op == "use":
        if film["cut"] == c["id"]:
            print("nothing changed")
            return 0
        film["cut"] = c["id"]
        return _done(L, f"cut {c['id']}{where} is in use: {cuts.called(c)}")
    if len(film["cuts"]) < 2:
        raise fp.refusal("This is the film's only cut, so it stays.", f"fp cut {L.cli} new")
    cuts.drop(film, c)
    return _done(L, f"cut {c['id']}{where} removed: {cuts.called(c)}")


def _name(fp, film: dict, text: str, c: dict | None) -> str:
    new = fp.free_text(text, "the name", 80)
    if new and any(x is not c and cuts.called(x).casefold() == new.casefold() for x in film["cuts"]):
        raise fp.refusal(f"Another cut of this film is called {new}.")
    return new


def _done(L, said: str) -> int:
    L.save(said)
    print(said)
    return 0
