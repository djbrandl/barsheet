"""Make one wanted picture with a model that is not on this PC: a provider's, for money, or one on a plan the director has. The
director starts it; Claude never does.

    python scripts/film_production/picture_send.py <project folder> <rNNN>              # dry run: what would be sent, and its price
    python scripts/film_production/picture_send.py <project folder> <rNNN> --go         # sends it
    add --n N (that many to choose from, each asked for by itself), --rev SHA1 (refuse when the ledger is not the one with this mark),
    --sends MARK (refuse when what would be sent is not what the dry run showed: the words, the size, the price, each file's bytes),
    --stop-file FILE (ask for no more pictures when FILE appears; the one that was asked for is waited for),
    --tool PATH (the program that makes it on a plan, in place of the PC's own)

This program names no model and no provider: the entry's `route` is a row of core/stills.py, which says over which provider of
sends.PROVIDERS it goes, what is sent and what it costs, or by which program it is made on a plan (PLAN: no price, no request to bring
back; one that did not come is made again). Its lines are still_run.py's, so the desk reads both the same way.

Every paid request is written down before it goes out (requests_store, sent/<rNNN>/take_N.json) and is asked for once. A picture that was
paid for and not brought in, because the run or the connection ended, is brought in by the next run of the entry, for nothing; no
new one is asked for by that run. While a request got no answer, no other goes out for the entry until the director has looked.
The picture lands in refs/ and fills the entry, or in refs/candidates/ to choose from; its cost goes into the ledger in the same save.
Reference pictures are uploaded as copies without the text that ComfyUI writes into them.

--go refuses inside a desk panel turn. A dry run sends nothing, writes nothing, and only looks whether the key is there.

Exit codes: still_run.py's.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import bare_media, fp, still_run  # noqa: E402
from film_production.core import requests_store as store, sends, shelf, stills  # noqa: E402
from film_production.core.picture_model import PLAN, NotMade  # noqa: E402
from film_production.still_run import (EXIT_FAILED, EXIT_INPUT, EXIT_LEDGER, EXIT_OK, EXIT_REFUSED, EXIT_STOPPED,  # noqa: E402
                                       EXIT_UNREGISTERED, PANEL_REFUSAL, one_line)

pictures = fp.pictures
POLL_S, REPORT_S, TIMEOUT_S = 2.0, 20.0, 1200


class Stop(Exception):
    """The run ends here: its exit code, and why in the director's words."""

    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code = code


def there(provider) -> bool:
    """Whether the provider's key is on this PC; the file is not opened."""
    return bool(os.environ.get(provider.key_env, "").strip()) or provider.key_file.is_file()


def no_key(provider) -> list[str]:
    return [] if there(provider) else [f"{provider.name}'s key is missing, and nothing starts without it: add it under "
                                       "Settings, Tools and keys"]


def files_of(L, x: dict) -> list[tuple[Path, bytes]]:
    """The reference pictures as they are uploaded: (the world's file, its bytes without the text inside)."""
    out = []
    for y in x["references"]:
        f = fp.abs_path(L, y["path"])
        out.append((f, bare_media.without_words(f.read_bytes())))
    return out


def sends_mark(x: dict, files: list[tuple[Path, bytes]], n: int) -> str:
    return hashlib.sha1(json.dumps([x, n, [hashlib.sha1(data).hexdigest() for _, data in files]], sort_keys=True).encode()).hexdigest()


def blockers(L, entry: dict, x: dict, not_there: list[str]) -> list[str]:
    rid, out = entry["id"], []
    if entry.get("kind") != "image":
        return [f"Library {rid} wants a {entry.get('kind')} file, not a picture."]
    if not shelf.to_make(entry):
        return [f"Library {rid} already has its picture. Ask for another like it."]
    if fp.state_of(entry) == "locked":
        out.append(f"Library {rid} is locked. Unlock it first.")
    return [*out, *pictures.sending_blocked(fp, L, entry, x), *not_there]


def upload(provider, rq, s, key, folder: Path, files: list[tuple[Path, bytes]]) -> list[str]:
    """The addresses of the reference pictures at the provider, in their order."""
    urls, route = [], SimpleNamespace(provider=provider)
    for i, (f, data) in enumerate(files, 1):
        p = sends.Piece(Path(f"{i:02d}{f.suffix.lower()}"), data)  # no name of the world's goes along
        urls.append(sends.cached_upload(route, p, folder, lambda p=p: provider.upload(rq, s, key, p), f))
    return urls


def ask(folder: Path, m, provider, body: dict, kept: dict, rq, s, key) -> store.PaidRequest:
    """The one paid submission of a picture: written down first, sent once, its id kept before anything else."""
    lock = store.send_lock(folder)
    if not store.got(lock, 2):
        raise Stop(EXIT_REFUSED, "Another run of this picture still waits for the provider's answer")
    try:
        r = store.ask(folder, m.route, f"one picture, {kept['size']}", kept["usd"], kept)
        try:
            more = provider.submit(rq, s, key, body, {"model": m.way.model}, m.endpoint(bool(kept["references"])), m.way.app)
        except sends.NotMade:
            store.refuse(r)
            raise
        except sends.NoAnswer as e:
            store.lose(r, e.pid)
            raise
        print(f"  request {store.id_of(more)} submitted -> take_{r.take}.json", flush=True)
        return store.answer(r, store.id_of(more), more)
    finally:
        lock.release()


def wait(r: store.PaidRequest, m, provider, rq, s, key) -> tuple[store.PaidRequest, str]:
    """(the request, the address of its picture) once the provider is done with it."""
    rec, t0, last, pause = r.record, time.time(), time.time(), POLL_S
    if not provider.can_poll(rec):
        rec = {**rec, **provider.rec_for_id(r.id, m.way.app)}
    while True:
        try:
            state, info = provider.fetch(rq, s, key, rec)
        except rq.RequestException as e:
            state, info = "retry", type(e).__name__
        if state == "done":
            url, final = info
            return store.done(r, url, final), url
        if state == "failed":
            status, error, final = info
            store.fail(r, status, error, final)
            print(f"  {status}: {one_line(error)[:600]}")
            raise Stop(EXIT_FAILED, f"{m.name} made no picture of it; the run log has its reason")
        if state == "stop":
            print(f"  {info}")
            raise Stop(EXIT_FAILED, f"{provider.name} did not say how it stands; the picture was asked for, and the next press brings it in for nothing")
        if time.time() - t0 > TIMEOUT_S:
            raise Stop(EXIT_FAILED, f"{provider.name} is still at it after {TIMEOUT_S // 60} minutes; the next press brings it in for nothing")
        if time.time() - last >= REPORT_S:
            last = time.time()
            print(f"  {info}  {time.time() - t0:.0f} s", flush=True)
        pause = min(30.0, pause * 2) if state == "retry" else POLL_S
        time.sleep(pause)


def land(L, rid: str, route: str, take: int, choose: bool, put, lost: str) -> tuple[Path, tuple[int, int]]:
    """A finished picture in its place on this PC, (the file, its size); put(part) writes it. lost: what to say when it is not whole."""
    import requests
    from PIL import Image
    folder = L.dir / (pictures.FOLDER if choose else "refs")
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f".{rid}_{take}.{os.getpid()}.part"
    try:
        try:
            put(part)
            with Image.open(part) as im:
                im.load()
                size, kind = im.size, im.format
        except (requests.RequestException, OSError, ValueError) as e:  # its text can hold a signed address
            raise Stop(EXIT_FAILED, f"The picture was made and did not arrive whole ({type(e).__name__}); {lost}")
        base, k = folder / f"{rid}_{route}_{take}{'.jpg' if kind == 'JPEG' else '.webp' if kind == 'WEBP' else '.png'}", 1
        out = base
        while out.exists():
            k += 1
            out = base.with_stem(f"{base.stem}_{k}")
        fp.files_.move_new(part, out)
    finally:
        part.unlink(missing_ok=True)
    return out, size


def register(L, rid: str, out: Path, made: dict, choose: bool, cost: dict | None = None, onto: str | None = None) -> tuple[bool, str]:
    """The picture into the ledger, with its cost: (whether it did, the ledger's line)."""
    line = "" if choose else fp.record_still(L.dir, rid, out, made, cost, onto)
    if "registered (draft)" not in line:  # the entry was filled or locked meanwhile: the picture is there, and stays with it
        line = pictures.record(fp, L.dir, rid, out, made, cost=cost)
    print(f"picture: {fp.posix(out)}")
    print(f"took: {made['seconds']} s")
    print(line, flush=True)
    return "registered (draft)" in line, line


def bring(L, entry: dict, m, r: store.PaidRequest, url: str, rq, t0: float, onto: str | None = None) -> tuple[bool, str]:
    """The finished picture that was paid for onto this PC and into the ledger, with its cost. onto: the shot this press was on; one that an
    earlier press on its shot asked for, and that comes in only now, goes where that press said (kept with that one paid request, nowhere else)."""
    rid, kept = entry["id"], r.record.get("sent") or {}
    onto = onto or kept.get("onto")
    choose = kept.get("choose") is True
    out, size = land(L, rid, m.route, r.take, choose, lambda part: sends.download(rq, url, part), "the next press brings it in for nothing")
    seconds = round(time.monotonic() - t0, 1)
    made = {"by": "sent", "date": fp.now(), "route": m.route, "model": m.way.model, "prompt": kept.get("prompt"), "plain": kept.get("plain"),
            "references": [y["path"] for y in kept.get("references") or []], "size": kept.get("size"), "width": size[0], "height": size[1],
            "usd": r.usd, "request_id": r.id, "seconds": seconds, **({"style": kept["style"]} if kept.get("style") else {})}
    cost = {"date": fp.now(), "usd": r.usd or 0.0, "what": f"a picture made with {m.name}: {one_line(entry.get('about'))[:120]}",
            "route": m.route, "picture": rid, "request_id": r.id}
    return register(L, rid, out, made, choose, cost, onto)


def run(argv=None, sent: list | None = None) -> int:
    """sent: what a longer run has had of the plan (picture_model.Made or NotMade), this one's added. Such a run never pays: a picture
    whose model is a paid one by now is refused."""
    ap = argparse.ArgumentParser(prog="picture_send.py", description="Make one wanted picture with a model that is not on this PC.",
                                 allow_abbrev=False)  # --g must never mean --go
    ap.add_argument("project", help="the project folder")
    ap.add_argument("entry", help="the wanted library entry, rNNN")
    ap.add_argument("--go", action="store_true", help="send it (the director's go); without it, a dry run")
    ap.add_argument("--n", type=int, help=f"make this many to choose from, at most {pictures.MOST}")
    ap.add_argument("--rev", help="the ledger's sha1 when this was quoted; refuse when it is another one now")
    ap.add_argument("--sends", help="the mark of what the dry run showed; refuse when another one would be sent now")
    ap.add_argument("--stop-file", type=Path, help="ask for no more pictures when this file appears")
    ap.add_argument("--onto", metavar="SHOT", help="the press was on this shot itself: its picture is replaced, also a real one (said by the desk's start alone; kept with the one paid request it asks for, so that a picture that comes in later still goes there)")
    ap.add_argument("--tool", help="the program that makes it on a plan, in place of this PC's own")
    a = ap.parse_args(argv)
    if a.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing; before anything is read
        print(PANEL_REFUSAL)
        return EXIT_REFUSED
    if a.n is not None and not 1 <= a.n <= pictures.MOST:
        raise fp.refusal(f"One press makes 1 to {pictures.MOST} pictures.")
    L = fp.Ledger(a.project)
    marks = {still_run.file_mark(L)}
    L.load()
    marks.add(still_run.file_mark(L))
    if a.rev and marks != {a.rev}:
        print("refused: The project changed since this was prepared: prepare the picture again.")
        return EXIT_REFUSED
    entry = fp.find_ref(L.data, a.entry)
    rid, m = entry["id"], stills.away(entry.get("route"))
    if m is None:
        raise fp.refusal(f"Library {rid} is not made with a model it is sent to. Set its route first.")
    plan, folder = m.how == PLAN, store.of_picture(L.dir, rid)
    if sent is not None and not plan:
        print(f"refused: it is to be made with {m.name} by now, which is paid: its own press shows the price.")
        return EXIT_REFUSED
    provider = None if plan else sends.PROVIDERS[m.way.provider]
    entry = pictures.ready(fp, L.data, entry)
    x = pictures.sending(fp, L, entry)
    requests_ = [] if plan else store.of_job(folder)
    opened = [r for r in requests_ if r.open]
    waiting = [r for r in requests_ if r.state in (store.ANSWERED, store.FETCHED) and r.away is None]
    n = len(waiting) or a.n or 1
    choose = a.n is not None if not waiting else any((r.record.get("sent") or {}).get("choose") for r in waiting)
    usd = 0.0 if waiting else round(n * x["usd"], 4)
    not_there = m.not_now(a.tool) if plan else no_key(provider)
    blocked = not_there if waiting else blockers(L, entry, x, not_there)
    files = [] if waiting or blocked else files_of(L, x)
    mark = sends_mark(x, files, n)
    print(f"picture {rid} of {one_line(L.data.get('project'))}: {one_line(entry.get('about'))}")
    print("facts: " + json.dumps({"id": rid, "about": entry.get("about"), "paid": not plan, "maker": m.name, "where": m.where,
                                  "provider": m.provider if plan else provider.name, "rates_date": None if plan else m.rates_date,
                                  **{k: x[k] for k in ("prompt", "references", "size", "aspect", "width", "height")}, "usd_each": x["usd"], "usd": usd,
                                  "n": n, "choose": choose, "bring": len(waiting), "mark": pictures.sending_mark(x), "sends": mark,
                                  "open": [{"take": r.take, "said": r.said, "running": r.state == store.ASKED} for r in opened]}))
    print(f"writes: {n} picture{'s' if n > 1 else ''} to choose from in {fp.posix(L.dir / pictures.FOLDER)}, kept with library {rid}" if choose else
          f"writes: a picture in {fp.posix(L.dir / 'refs')}, which fills library {rid}")
    for b in blocked:
        print(f"  blocked: {one_line(b)}")
    if not a.go:
        print("dry run: nothing sent, nothing written" + (" (--go would be refused)" if blocked or opened and not waiting else ""))
        return EXIT_OK
    if blocked:
        print(f"refused: {one_line(blocked[0])}" + (f" (and {len(blocked) - 1} more above)" if len(blocked) > 1 else ""))
        return EXIT_REFUSED
    if opened and not waiting:
        print(f"refused: {one_line(opened[0].said)}")
        return EXIT_REFUSED
    if a.sends and a.sends != mark:
        print("refused: What would be sent changed since it was shown: prepare the picture again.")
        return EXIT_REFUSED
    try:
        if plan:
            return go_plan(L, a, entry, m, x, files, n, choose, [] if sent is None else sent)
        return go(L, a, entry, m, provider, folder, x, files, waiting, n, choose)
    finally:
        if a.stop_file:
            a.stop_file.unlink(missing_ok=True)


def go_plan(L, a, entry: dict, m, x: dict, files: list, n: int, choose: bool, sent: list) -> int:
    """The same on a plan: each is asked for by itself, and one that does not come is made again by another press."""
    made, code, why, line, warns, rid = 0, EXIT_OK, None, "", [], entry["id"]
    try:
        for i in range(n):
            if i and a.stop_file and a.stop_file.exists():
                raise Stop(EXIT_STOPPED, "You stopped it before the next one was asked for")
            t0 = time.monotonic()
            got = m.make(a.tool, x["prompt"], files, m.aspect_of(x["aspect"]))
            sent.append(got)
            out, size = land(L, rid, m.route, i + 1, choose, lambda part: fp.files_.new(part, got.data), "make it again")
            style = pictures.style_mark(fp, L.data, entry)
            done, line = register(L, rid, out, {
                "by": "sent", "plan": True, "date": fp.now(), "route": m.route, "model": got.model, "prompt": got.prompt,
                "plain": fp.krea_prompt.words_of(entry).strip(), "references": [y["path"] for y in x["references"]], "aspect": m.aspect_of(x["aspect"]),
                "width": size[0], "height": size[1], "seconds": round(time.monotonic() - t0 - got.waited, 1), **style}, choose, onto=a.onto)
            warns += [w.rstrip(".") for w in got.warns if w.rstrip(".") not in warns]
            if not done:
                raise Stop(EXIT_UNREGISTERED, "The picture is in the references folder, but the library did not take it")
            made += 1
            if got.last:
                break
    except Stop as e:
        code, why = e.code, str(e)
    except NotMade as e:
        sent.append(e)
        code, why = EXIT_FAILED, str(e)
    return closing(entry, choose, made, n, line, "; ".join([*warns, *([why] if why else [])]), code)


def go(L, a, entry: dict, m, provider, folder: Path, x: dict, files: list, waiting: list, n: int, choose: bool) -> int:
    import requests
    key, _ = sends.read_key(provider.key_env, provider.key_file)
    if not key:
        print(f"refused: {provider.name}'s key is missing.")
        return EXIT_REFUSED
    s, made, code, why, line = requests.Session(), 0, EXIT_OK, None, ""
    kept = {**{k: x[k] for k in ("prompt", "references", "size", "width", "height", "usd")}, "choose": choose,
            "over": provider.name, "plain": fp.krea_prompt.words_of(entry).strip(), **pictures.style_mark(fp, L.data, entry),
            **({"onto": a.onto} if a.onto else {})}
    unsure = f"{provider.name} gave no answer. The picture may have been charged: look at its own page before you make another"
    try:
        body = None
        if not waiting:
            folder.mkdir(parents=True, exist_ok=True)
            body = m.body(x["prompt"], upload(provider, requests, s, key, folder, files), x["width"], x["height"])
        for i in range(n):
            if i and not waiting and a.stop_file and a.stop_file.exists():
                raise Stop(EXIT_STOPPED, "You stopped it before the next one was asked for")
            t0 = time.monotonic()
            r = waiting[i] if waiting else ask(folder, m, provider, body, kept, requests, s, key)
            r, url = wait(r, m, provider, requests, s, key)
            done, line = bring(L, entry, m, r, url, requests, t0, a.onto)
            if not done:
                raise Stop(EXIT_UNREGISTERED, "The picture is in the references folder, but the library did not take it")
            made += 1
    except Stop as e:
        code, why = e.code, str(e)
    except requests.RequestException as e:  # its text can hold the key or a signed address
        code, why = EXIT_FAILED, (unsure if store.open_of(folder) else f"The connection to {provider.name} failed ({type(e).__name__}), and nothing was asked for")
    except sends.NoAnswer as e:
        print(f"  {one_line(e)}")
        code, why = EXIT_FAILED, unsure
    except store.StepRefused as e:
        code, why = EXIT_REFUSED, str(e).rstrip(".")
    except SystemExit as e:  # the provider's no, in its own words
        print(f"  {one_line(e)}")
        code, why = EXIT_FAILED, (unsure if store.open_of(folder) else f"{provider.name} did not take it, so nothing was charged. The run log has its reason")
    return closing(entry, choose, made, n, line, why, code)


def closing(entry: dict, choose: bool, made: int, n: int, line: str, why: str | None, code: int) -> int:
    """The line a run ends with, and its exit code."""
    name = still_run.named(entry)
    if choose:
        of = f"{made} pictures" if made == n > 1 else f"{made} of {n} pictures" if n > 1 else f"{made or 'no'} picture"
        said = f"{of} to choose from {'are' if n > 1 else 'is'} made for {name}"
    else:
        extra = [y for y in line.split("; ")[1:] if y != f"it is {name}"]
        said = "; ".join([f"{name[0].upper()}{name[1:]} is made", *extra]) if made else None
    print("end: " + "; ".join(y for y in (said, why) if y))
    if code in (EXIT_FAILED, EXIT_REFUSED) and made:
        return EXIT_OK  # what is there is there: the end line says what stopped the rest
    return code


def main(argv=None, sent: list | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    try:
        return run(argv, sent)
    except fp.UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_INPUT
    except fp.LedgerError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_LEDGER
    except OSError:
        print("error: a file of the project could not be read or written", file=sys.stderr)
        return EXIT_INPUT


if __name__ == "__main__":
    sys.exit(main())
