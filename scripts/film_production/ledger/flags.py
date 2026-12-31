"""Flags, reports, and the facts of a file."""
from __future__ import annotations

import json
import re

from film_production.core import cut, cuts, sources
from film_production.ledger.drift import affected
from film_production.ledger.find import find_take
from film_production.ledger.scenes import OWNED, find_line, free_text
from film_production.ledger.store import Ledger, find_film, find_ref, find_scene, id_owners, locate, need_file, store_path
from film_production.ledger.takes import job_scene, review_flags
from film_production.ledger.words import ABOUT_MAX, FILM_SCOPE, KINDS, KIND_SAID, LEGACY, UserError, facts, now, refusal, the_tool


def cmd_affected(a):
    L = Ledger(a.project).load()
    found = affected(L, find_film(L.data, a.film) if a.film else None)
    if a.json:
        print(json.dumps(found, indent=2, ensure_ascii=False))
        return 0
    for x in found:
        print(f"{x['kind']:<13} {x['item']}: {x['text']}")
    print(f"affected: {len(found)}")
    for x in sources.pictures_behind(L.data) if not a.film else ():
        print(f"worth a look  {x['item']}: {x['text']}")
    return 0


def cmd_still_right(a):
    """fp still-right <item>: what is out of date still fits as it is: it is kept as made from what is in use now."""
    L = Ledger(a.project).load()
    said = sources.still_right(the_tool(), L, check_item(L, a.item))
    if said is None:
        raise UserError(f"{a.item} has nothing that was made from something else")
    L.save(f"still right as it is: {said}")
    print(f"still right as it is: {said}")
    return 0


ITEM_RE = re.compile(r"(project|story|script|song)|(scene|timeline):(.+)|rung:([^/]+)/(.+)|(shot|job):(.+)|"
                     r"take:([^/]+)/(\d+)|audio:([^/]+)/(.+)|(cast|location|prop|ref|library):(.+)|line:([^/]+)/(.+)|"
                     r"film:([^/]+)|cut:([^/]+)/([^/]+)")


def item_scene(key) -> str | None:
    """The scene a thread key names in itself: the scene, its timeline, a rung, a sound or a line of it."""
    m = ITEM_RE.fullmatch(str(key or "").strip())
    return m and ((m.group(3) if m.group(2) else None) or m.group(4) or m.group(10) or m.group(14))


def check_item(L: Ledger, key: str) -> str:
    """A desk thread key, shape checked; its scene, job, shot or entry must exist."""
    data = L.data
    m = ITEM_RE.fullmatch((key or "").strip())
    if not m:
        raise refusal(f"'{key}' does not name a part of the project (the project, story, script, song, a scene, "
                      f"step, shot, take, version, timeline, sound, cast member, location, reference, library entry, "
                      f"line or film).", "project, story, script, scene:<sid>, rung:<sid>/<kind>, shot:<id>, job:<jid>, "
                      "take:<jid>/<n>, timeline:<sid>, audio:<sid>/<aNN>, cast:<name>, location:<name>, ref:<path>, "
                      "library:<rNNN>, line:<sid>/<lNN>, song, film:<fid>")
    key = m.group(0)
    if m.group(2):
        find_scene(data, m.group(3))
    elif m.group(4):
        sc = find_scene(data, m.group(4))
        if m.group(5) not in KINDS["scene"] + LEGACY["scene"]:
            raise UserError(f"'{m.group(5)}' is not a scene kind")
    elif m.group(6):
        cat = m.group(6)
        if not any(c == cat for c, _, _ in id_owners(data, m.group(7))):
            raise UserError(f"no {KIND_SAID.get(cat, cat)} {m.group(7)}")
    elif m.group(8):
        job = next((o for c, o, _ in id_owners(data, m.group(8)) if c == "job"), None)
        if job is None:
            raise UserError(f"no take {m.group(8)}")
        find_take(job, m.group(9))
    elif m.group(10):
        sc = find_scene(data, m.group(10))
        if not any(x["id"] == m.group(11) for x in cuts.named(data, sc)):
            raise UserError(f"scene {sc['id']} has no audio {m.group(11)}")
    elif m.group(12):
        cat, name = m.group(12), m.group(13)
        if cat == "library":
            find_ref(data, name)
        elif cat == "ref":
            if locate(L, name, "any") is None:
                raise UserError(f"file not found: {name}")
        elif name not in (data["bible"].get(OWNED[cat][0]) or {}):
            raise UserError(f"no {cat} {name}")
    elif m.group(14):
        find_line(find_scene(data, m.group(14)), m.group(15))
    elif m.group(16):
        find_film(data, m.group(16))
    elif m.group(17) and not any(c["id"] == m.group(18) for c in find_film(data, m.group(17))["cuts"]):
        raise UserError(f"film {m.group(17)} has no cut {m.group(18)}")
    return key


def next_id(items: list[dict], prefix: str, data: dict, seq_key: str, width: int = 3) -> tuple[str, int]:
    issued = [int(m.group(1)) for x in items if (m := re.fullmatch(prefix + r"(\d+)", x["id"]))]
    given = data.get(seq_key)
    n = max([given if type(given) is int else 0, *issued]) + 1  # a removed id is never reused
    return f"{prefix}{n:0{width}d}", n


def cmd_flag(a):
    """Judged problems on an item (Claude, the director, Gemini, the platform). Nothing is blocked by a flag."""
    L = Ledger(a.project).load()
    flags = L.data.setdefault("flags", [])
    if a.op == "list":
        hits = [x for x in flags if (not a.state or x.get("state") == a.state) and (not a.item or x["item"] == a.item)]
        if a.json:
            print(json.dumps(hits, indent=2, ensure_ascii=False))
        elif not hits:
            print("no flags")
        for x in hits if not a.json else ():
            at = " ".join(y for y in (review_flags.stamp(x), x.get("kind")) if y)
            without = review_flags.without_words(x.get("without"))
            print(f"{x['id']} [{x['state']}] {x['item']} by {x['by']}: " + (f"{at}: " if at else "") + x["text"]
                  + (f" ({without})" if without else "")
                  + (f" (cause: {x['cause']})" if x.get("cause") else "") + (f" | note {x['note']}" if x.get("note") else ""))
        return 0
    if a.op == "add":
        if a.target or a.state or a.note is not None:
            raise refusal("Adding a flag takes no flag id.", f"fp flag {L.cli} add --item KEY --text T [--cause C] [--by B]")
        if not a.item or a.text is None:
            raise refusal("A new flag needs what it is about and what it says.", f"fp flag {L.cli} add --item KEY --text T")
        item = check_item(L, a.item)
        text = free_text(a.text, "the flag's text", ABOUT_MAX)
        if not text:
            raise refusal("The flag's text is empty.")
        fid, n = next_id(flags, "F", L.data, "flags_seq")
        entry = {"id": fid, "item": item, "text": text, "cause": free_text(a.cause or "", "the cause", ABOUT_MAX),
                 "by": a.by, "state": "open", "date": now(), "note": ""}
        flags.append(entry)
        L.data["flags_seq"] = n
        L.save(f"flag {fid} on {item} by {a.by}: {text}")
        print(f"flag {fid} added on {item} (open)")
        return 0
    if not a.target or not a.state:
        raise refusal("Name the flag to change.", f"fp flag {L.cli} set FNNN --state open|addressed|task|ignored [--note T]")
    if a.item or a.text is not None or a.cause is not None:
        raise refusal("A flag's state and note are all that change.")
    entry = next((x for x in flags if x["id"] == a.target), None)
    if entry is None:
        raise UserError(f"no flag {a.target} (have: {', '.join(x['id'] for x in flags) or 'none'})")
    was = entry["state"]
    entry["state"] = a.state
    if a.note is not None:
        entry["note"] = free_text(a.note, "the note", ABOUT_MAX)
    L.save(f"flag {entry['id']} {a.state} (was {was})" + (f": {entry['note']}" if entry["note"] else ""))
    print(f"flag {entry['id']} {a.state} (was {was})")
    return 0


def cmd_report(a):
    """A reviewer's written report, kept as a file and registered on the item it reviews."""
    L = Ledger(a.project).load()
    reports = L.data.setdefault("reports", [])
    if a.op == "list":
        hits = [x for x in reports if not a.item or x["item"] == a.item]
        if a.json:
            print(json.dumps(hits, indent=2, ensure_ascii=False))
        elif not hits:
            print("no reports")
        for x in hits if not a.json else ():
            print(f"{x['id']} {x['item']} by {x['by']}" + (f" ({x['model']})" if x.get("model") else "")
                  + f" {x['date']}: {x['path']} (of {x.get('of')})")
        return 0
    if not a.item or not a.file or not a.of or not a.by:
        raise UserError("fp report <p> add --item KEY --by gemini|claude --file <report.md> --of <reviewed file> "
                        "[--model M] [--flags <flags.json>]")
    item = check_item(L, a.item)
    rep, of = need_file(L, a.file), locate(L, a.of, "any")
    if of is None:
        raise UserError(f"file or directory not found: {a.of}")
    rid, n = next_id(reports, "R", L.data, "reports_seq")
    entry = {"id": rid, "item": item, "by": a.by, "model": free_text(a.model or "", "--model", 120) or None,
             "path": store_path(L, rep), "sha1": facts(rep)[0], "of": store_path(L, of), "of_sha1": facts(of)[0],
             "date": now(), **({"brief": a.brief} if a.brief else {})}
    tail = file_facts(L, entry, a.flags) if a.flags else ""
    reports.append(entry)
    L.data["reports_seq"] = n
    L.save(f"report {rid} on {item} by {a.by}: {entry['path']} of {entry['of']}{tail}")
    print(f"report {rid} registered on {item}: {entry['path']}{tail}")
    return 0


def ruled(L: Ledger, item: str, of: str) -> str | None:
    """Why the facts of a review of this file ask for nothing any more: the verdict its take has, or that another version of
    the text or picture is in use. None: they are open."""
    m = ITEM_RE.fullmatch(item)
    if m.group(8):
        job = next(o for c, o, _ in id_owners(L.data, m.group(8)) if c == "job")
        verdict = cut.verdict(L.data, job_scene(L.data, job), job, find_take(job, m.group(9)))
        return None if verdict == "pending" else f"it was already {verdict}"
    slots = []
    if m.group(4):
        sc = find_scene(L.data, m.group(4))
        slots = [sc.get("plan") if m.group(5) == "plan" else (sc.get("artifacts") or {}).get(m.group(5))]
    elif m.group(6) == "shot":
        shot = next(o for c, o, _ in id_owners(L.data, m.group(7)) if c == "shot")
        slots = (shot.get("artifacts") or {}).values()
    of_it = [v["v"] == sl.get("current") for sl in slots for v in (sl or {}).get("versions") or []
             if v.get("path") and (v["path"] == of or of.startswith(f"{v['path']}/"))]
    return "another version is in use" if of_it and not any(of_it) else None


def file_facts(L: Ledger, entry: dict, given: str) -> str:
    """The facts a review lists (review_run.py's flags file), each filed as an open flag on its shot, in the report's own
    save; as a closed one when the take has its verdict or the version is not in use any more, so they stay with the report
    and ask for nothing. A new reading takes the place of the open flags of earlier reviews of the same file. Returns the tail of the
    line that says so."""
    f = need_file(L, given)
    try:
        facts_ = review_flags.check(json.loads(f.read_text(encoding="utf-8-sig")))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        why = "it is not JSON" if isinstance(exc, (OSError, UnicodeDecodeError, json.JSONDecodeError)) else exc
        raise refusal(f"{f.name} is not a list of a review's facts: {why}.")
    entry.update(answer=facts_["answer"], left=facts_["left"])
    if facts_["unread"]:
        entry["unread"] = facts_["unread"]
    if facts_["answer"] == "text":
        return "; kept as text"
    # it takes the place of the earlier ones of this file, of a version not in use any more, and of any earlier whole cut
    of = [r["of"] for r in L.data["reports"] if r["item"] == entry["item"] and (
        r["of"] == entry["of"] or entry["item"].startswith(FILM_SCOPE) or not entry["item"].startswith("take:") and ruled(L, r["item"], r["of"]))]
    closed = review_flags.close(L.data, entry["item"], f"replaced by a newer review ({entry['id']})", of)
    note = ruled(L, entry["item"], entry["of"]) or ""
    state = "addressed" if note else "open"
    flags = L.data.setdefault("flags", [])
    for x in facts_["flags"]:
        try:
            item = check_item(L, x["item"])
        except UserError:  # a shot that went while the review ran: the fact stays on what was reviewed
            item = entry["item"]
        fid, L.data["flags_seq"] = next_id(flags, "F", L.data, "flags_seq")
        flags.append({"id": fid, "item": item, "text": free_text(x["text"], "the flag's text", ABOUT_MAX), "cause": "",
                      "by": entry["by"], "state": state, "date": entry["date"], "note": note, "report": entry["id"],
                      "kind": x["kind"], "t": x.get("t"), "t_end": x.get("t_end"),
                      **({"without": x["without"]} if x.get("without") else {})})
    n = len(facts_["flags"])
    return (f"; {n} fact{'' if n == 1 else 's'} "
            + (f"kept with the report, no open flags: {note}" if note else "filed as flags") if n else "; it lists nothing to flag") \
        + (f"; {len(closed)} earlier flag{'' if len(closed) == 1 else 's'} closed" if closed else "")
