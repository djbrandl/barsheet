"""The contract of the picture models (core/picture_model.py): every one of them keeps it, what is shared names none of them, and one
that is made up here works everywhere from its own class alone. And a picture that a provider makes for money (picture_send.py),
on a stand-in for the provider: nothing is sent anywhere and no key is read."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))
from film_production import fp  # noqa: E402
from world_file import picture_of  # noqa: E402
from film_production.core import guides, paid, requests_store as store, sends, stills  # noqa: E402
from film_production.core.picture_model import HAND, LOCAL, PLAN, SENT, PictureModel, SentPicture  # noqa: E402
from test_film_desk_runs import FAKE, TOOLS, refused, runs, tool_done  # noqa: E402
import tool_health  # noqa: E402  (the desk's folder is on the path by now)
from test_making import edit, entry, fp_run, ledger, png  # noqa: E402
import fields  # noqa: E402

FP, ROUTE = REPO / "scripts/film_production", "seedream-5.5"
PAID = [m for m in stills.STILLS.values() if m.how == SENT]
pictures = fp.pictures


# --------------------------------------------------------------------------- the contract
@pytest.mark.parametrize("m", stills.STILLS.values(), ids=list(stills.STILLS))
def test_a_picture_model_says_all_of_itself(m):
    assert isinstance(m, PictureModel) and m.how in (LOCAL, HAND, SENT, PLAN) and stills.how(m.route) == m.how
    assert m.route in fp.LIB_ROUTES and m.route in fp.STILLS_ROUTES and (m.route in fp.HAND_ROUTES) == (m.how == HAND)
    assert guides.for_item("library", entry={"route": m.route}) == m.guides and m.guides
    assert all((REPO / g).is_file() for g in m.guides if g.startswith("pipelines/"))
    assert (m.runner is None) == (m.how == HAND) and (m.runner is None or (FP / m.runner).is_file())
    row = m.row()
    assert row["label"].startswith(m.name) and json.loads(json.dumps(row)) == row


@pytest.mark.parametrize("m", PAID, ids=[m.route for m in PAID])
def test_a_paid_picture_model_asks_for_what_it_priced(m):
    assert isinstance(m, SentPicture) and m.way.provider in sends.PROVIDERS and m.size in m.sizes and set(m.sizes) == set(m.way.rates)
    for size, most in m.sizes.items():
        assert m.price(size, 2) == pytest.approx(m.way.rates[size] + 2 * m.picture_usd)
        for shape in (16 / 9, 1, 9 / 16, 21 / 9, 40, 1 / 40):
            w, h = m.frame(size, shape)
            assert 0.9 * most < w * h <= most and not w % m.step and not h % m.step
    assert all(pictures.shape_of(x) for x in m.aspects)
    for urls in ([], ["u1", "u2"]):
        body = json.dumps(m.body("a mill", urls, 1024, 1024))
        assert "a mill" in body and all(u in body for u in urls) and "/" in m.endpoint(bool(urls))
    assert m.words("a mill", []) == "a mill" and m.words("a mill", ["Ada's face"]).endswith(f"{m.picture_name(1)} is Ada's face.")
    said = f"a mill, as in {m.picture_name(1)}"
    assert m.words(said, ["the mill"]) == said  # it names them itself
    assert any(m.name in t["use"] for t in tool_health.PAID if t["id"] == m.way.provider)


def test_what_is_shared_names_no_picture_model():
    """Krea's own modules name Krea; a library route may be asked for by no other name than the registry's."""
    pat = re.compile(rf"""["'`](?:{'|'.join(map(re.escape, stills.STILLS))})["'`]""")
    own = {"krea2.py", "nano_banana.py", "seedream.py", "render_recipes.py", "looks.py"}
    files = [f for f in (*FP.glob("*.py"), *(FP / "core").glob("*.py"), *(FP / "desk").glob("*.py"), *(FP / "desk/static/js").rglob("*.js")) if f.name not in own]
    text = {f.name: f.read_text(encoding="utf-8").replace('"--stills", default="krea2"', "") for f in files}  # a new world's, until it says another
    assert [f"{n}: {m.group(0)}" for n, t in text.items() for m in pat.finditer(t)] == []


TOY = r'''
import json, sys
from pathlib import Path
sys.path[:0] = [r"@REPO@/scripts", r"@REPO@/tests", r"@REPO@/scripts/film_production/desk"]
from film_production.core import stills
from film_production.core.paid_model import Way
from film_production.core.picture_model import SentPicture

class Toy(SentPicture):
    route, name, guides = "toy", "Toy", ("pipelines/film/references/craft/reference-set.md",)
    way, rates_date = Way("replicate", "a/toy", {"S": 0.01, "L": 0.02}), "2026-01-01"
    sizes, size, most_pictures = {"S": 1000 * 1000, "L": 2000 * 2000}, "S", 1
    def body(self, prompt, urls, width, height): return {"input": {"words": prompt, "pics": urls}}
    def endpoint(self, pictures): return self.way.model
    def picture_name(self, n): return f"picture {n}"

stills.STILLS["toy"] = Toy()
from film_production import fp, picture_send
import tool_health
p = sys.argv[1]
do = lambda *a: fp.main([a[0], p, *a[1:]]) or 0
said = [do("init", "--title", "W", "--stills", "toy"), do("cast", "add", "Ada", "--about", "A woman of forty."), do("picture", "want", "cast:Ada"),
        do("ref", "set", "r001", "--size", "L", "--aspect", "1:1"), do("ref", "set", "r001", "--size", "2K"), picture_send.main([p, "r001"])]
e = fp.Ledger(p).load().data["library"][0]
print("SAID" + json.dumps({"codes": said, "route": e["route"], "as": e["sent_as"], "health": [t["use"] for t in tool_health.PAID if t["id"] == "replicate"]}))
'''


def test_a_model_made_up_here_works_from_its_class_alone(tmp_path):
    f = tmp_path / "toy.py"
    f.write_text(TOY.replace("@REPO@", REPO.as_posix()), encoding="utf-8")
    r = subprocess.run([sys.executable, str(f), str(tmp_path / "w")], capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=REPO,
                       env={**os.environ, "REPLICATE_API_TOKEN": "test", "PYTHONIOENCODING": "utf-8"})
    assert "SAID" in r.stdout, r.stdout + r.stderr
    got = json.loads(r.stdout.split("SAID")[1])
    assert (got["codes"], got["route"], got["as"]) == ([0, 0, 0, 0, 1, 0], "toy", {"size": "L", "aspect": "1:1"}) and "Toy pictures" in got["health"][0]
    assert "The size '2K' is not one of Toy's: S, L." in r.stderr
    facts = json.loads(next(x for x in r.stdout.splitlines() if x.startswith("facts: "))[7:])
    assert (facts["maker"], facts["provider"], facts["usd"], facts["width"], facts["height"]) == ("Toy", "Replicate", 0.02, 2000, 2000)


# --------------------------------------------------------------------------- fal's answers
class Session:
    """fal's queue, as its pages describe it, without a network."""
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def _next(self, url, kw):
        self.asked.append((url, kw.get("json")))
        code, body = self.answers.pop(0)
        return SimpleNamespace(status_code=code, json=lambda: body, text=json.dumps(body), headers={}, ok=code < 400, content=b"{}",
                               is_redirect=False, is_permanent_redirect=False)

    def post(self, url, **kw):
        return self._next(url, kw)

    get = post

    def request(self, method, url, **kw):
        return self._next(url, kw)


def test_fal_takes_the_request_and_gives_the_picture():
    import requests
    m, p = stills.STILLS[ROUTE], sends.PROVIDERS["fal"]
    q = "https://queue.fal.run/bytedance/seedream/requests/abc"
    s = Session((200, {"request_id": "abc", "status": "IN_QUEUE", "status_url": f"{q}/status", "response_url": q}),
                (200, {"status": "COMPLETED"}), (200, {"images": [{"url": "https://v3.fal.media/x.png", "width": 8, "height": 8}]}))
    rec = p.submit(requests, s, "k", m.body("a mill", ["u"], 2720, 1536), {"model": m.way.model}, m.endpoint(True), m.way.app)
    url, body = s.asked[0]
    assert url == "https://queue.fal.run/bytedance/seedream/v5.5/edit" and store.id_of(rec) == "abc"
    assert body == {"prompt": "a mill", "image_size": {"width": 2720, "height": 1536}, "num_images": 1, "output_format": "png", "image_urls": ["u"]}
    state, (got, final) = p.fetch(requests, s, "k", rec)
    assert (state, got, final["images"][0]["width"]) == ("done", "https://v3.fal.media/x.png", 8)
    assert m.endpoint(False) == "bytedance/seedream/v5.5/text-to-image" and "image_urls" not in m.body("a mill", [], 8, 8)


# --------------------------------------------------------------------------- picture_send.py, on a stand-in provider
STAND_IN = r'''
"""picture_send.py with the provider and the network taken out. FAKE_SAYS: what each answer in turn is, the last one from then on."""
import dataclasses, json, os, sys
from pathlib import Path
sys.path.insert(0, r"@REPO@/scripts")
from film_production import picture_send
from film_production.core import sends
import requests
from PIL import Image

log = Path(os.environ["FAKE_LOG"])
def note(kind, **x):
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"kind": kind, **x}) + "\n")
def rows(kind): return [r for r in map(json.loads, log.read_text(encoding="utf-8").splitlines()) if r["kind"] == kind] if log.exists() else []
says = os.environ.get("FAKE_SAYS", "ok").split(",")
def turn(kind): n = len(rows(kind)); return says[min(n - 1, len(says) - 1)]
def upload(rq, s, key, p):
    note("upload", name=p.name, bytes=len(p.data) if hasattr(p, "data") else 0)
    return f"https://files/{len(rows('upload'))}"
def submit(rq, s, key, body, job, path, app):
    note("submit", body=body, path=path, key=key)
    say = turn("submit")
    if say == "no": raise sends.NotMade("submit refused: HTTP 422 not allowed.")
    if say == "silent": raise sends.NoAnswer("no answer", None)
    if say == "gone": raise requests.ConnectionError("https://secret/" + key)
    return {"prediction_id": f"req{len(rows('submit'))}", "status_url": "x", "response_url": "y"}
def fetch(rq, s, key, rec):
    note("fetch", id=rec.get("prediction_id") or rec.get("request_id"))
    if turn("submit") == "failed": return "failed", ("FAILED", "it was not allowed", {})
    return "done", ("https://cdn/pic?sig=secret", {"images": [{"url": "https://cdn/pic?sig=secret"}]})
def download(rq, url, part):
    note("download")
    if turn("submit") == "lost" and not os.environ.get("FAKE_BACK"): raise requests.ConnectionError(url)
    if os.environ.get("FAKE_THEN"): exec(os.environ["FAKE_THEN"])
    Image.new("RGB", (64, 36), (len(rows("download")) * 20, 90, 120)).save(part, format="PNG")
fal = sends.PROVIDERS["fal"]
sends.PROVIDERS["fal"] = dataclasses.replace(fal, upload=upload, submit=submit, fetch=fetch, can_poll=lambda rec: True)
sends.download = download
sys.exit(picture_send.main())
'''


@pytest.fixture
def env(tmp_path, monkeypatch):
    p, tool, log = tmp_path / "projects" / "alpha", tmp_path / "stand_in.py", tmp_path / "asked.jsonl"
    tool.write_text(STAND_IN.replace("@REPO@", REPO.as_posix()), encoding="utf-8")
    assert fp.main(["init", str(p), "--title", "Alpha", "--stills", ROUTE]) in (0, None)
    assert fp_run(p, "cast", "add", "Ada", "--about", "A woman of forty. Short grey hair.") == 0
    assert fp_run(p, "picture", "want", "cast:Ada") == 0
    for k in ("FILM_DESK_PANEL", "FAKE_SAYS", "FAKE_BACK", "FAKE_THEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FAL_KEY", "k-secret")
    monkeypatch.setenv("FAKE_LOG", str(log))
    asked = lambda kind: [r for r in map(json.loads, log.read_text(encoding="utf-8").splitlines()) if r["kind"] == kind] if log.exists() else []

    def run(rid, *extra, **more):
        r = subprocess.run([sys.executable, str(tool), str(p), rid, *extra], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                           encoding="utf-8", timeout=60, env={**os.environ, **more})
        assert "secret" not in r.stdout and "Traceback" not in r.stdout, r.stdout
        return r.returncode, r.stdout
    return SimpleNamespace(p=p, tool=tool, asked=asked, run=run, projects=p.parent)


def facts(out: str) -> dict:
    return json.loads(next(x for x in out.splitlines() if x.startswith("facts: "))[7:])


def end(out: str) -> str:
    return next(x for x in reversed(out.splitlines()) if x.startswith(("end: ", "refused: ")))


def test_a_dry_run_says_what_it_costs_and_sends_nothing(env):
    before = sorted(str(x) for x in env.p.rglob("*"))
    code, out = env.run("r001")
    f = facts(out)
    assert code == 0 and "blocked" not in out and (f["maker"], f["usd"], f["size"], f["aspect"], f["references"]) == ("Seedream 5.5", 0.0525, "2K", "16:9", [])
    assert sorted(str(x) for x in env.p.rglob("*")) == before and env.asked("submit") == []
    assert "nothing starts without it" in env.run("r001", FAL_KEY="")[1] or (REPO / "pipelines/film/tools/fal_token.txt").is_file()
    code, out = env.run("r001", "--go", FILM_DESK_PANEL="")
    assert code == 3 and env.asked("submit") == []


def test_the_sheet_is_made_and_its_cost_stands_with_the_worlds(env):
    code, out = env.run("r001", "--go")
    assert code == 0, out
    e, led = entry(env.p), ledger(env.p)
    assert fp.shelf.path(e) == f"refs/r001_{ROUTE}_1.png" and e["state"] == "draft" and picture_of(led, "Ada") == fp.shelf.path(e)
    m = fp.shelf.in_use(e)["made_with"]
    assert (m["by"], m["route"], m["usd"], m["request_id"], m["width"]) == ("sent", ROUTE, 0.0525, "req1", 64)
    assert [(c["usd"], c["picture"], c["request_id"]) for c in led["costs"]] == [(0.0525, "r001", "req1")]
    L = fp.Ledger(str(env.p)).load()
    assert fp.world_spend(L)["total"] == 0.05 and fp.off_ledger(L) == []  # counted once
    view = fp.looks.made_view(e)
    assert view["sent"] and not view["by_run"] and view["usd"] == 0.0525 and end(out).startswith("end: Ada's sheet is made")
    assert "What was spent stays on record" in fp.on_record(L, fp.history(L.data)[0])


def test_pictures_go_along_named_in_their_order(env):
    env.run("r001", "--go")
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "Ada at the bell", "--cast", "Ada", "--route", ROUTE, "--prompt", "Ada rings a bell") == 0
    f = facts(env.run("r002")[1])
    assert f["usd"] == 0.0645 and [x["path"] for x in f["references"]] == [fp.shelf.path(entry(env.p))]
    assert env.run("r002", "--go")[0] == 0
    asked = env.asked("submit")[-1]
    assert asked["path"].endswith("/edit") and asked["body"]["image_urls"] == ["https://files/1"]
    assert asked["body"]["prompt"] == "Ada rings a bell\n\nImage 1 is Ada, the whole figure." and env.asked("upload")[0]["name"] == "01.png"
    made = fp.shelf.in_use(entry(env.p, "r002"))["made_with"]
    assert (made["prompt"], made["plain"]) == (asked["body"]["prompt"], "Ada rings a bell")
    # another take of it asks for the same words, not for the names a second time
    assert fp_run(env.p, "ref", "another", "r002") == 0
    e = entry(env.p, "r003")
    assert (e["route"], e["prompt"]) == (ROUTE, "Ada rings a bell") and facts(env.run("r003")[1])["prompt"] == asked["body"]["prompt"]


def test_a_new_version_sends_its_picture_first_and_keeps_its_shape(env):
    env.run("r001", "--go")
    png(env.p / fp.shelf.path(entry(env.p)), (600, 900))
    assert fp_run(env.p, "picture", "new", "cast:Ada", "--change", "a red raincoat", "--route", ROUTE) == 0
    f = facts(env.run("r002")[1])
    assert f["references"][0]["what"] == "the picture to change" and f["width"] / f["height"] == pytest.approx(2 / 3, abs=0.02)
    assert "Image 1 is the picture to change" in f["prompt"] and "a red raincoat" in f["prompt"]


def test_a_real_design_goes_from_its_words_and_with_its_source_pictures_when_it_has_any(env):
    assert fp_run(env.p, "cast", "set", "Ada", "--real", "The Long War") == 0
    f = facts(env.run("r001")[1])
    assert f["references"] == [] and f["prompt"].strip()
    assert fp_run(env.p, "ref", "add", str(png(env.p / "x.png")), "--about", "Ada in the game") == 0
    assert fp_run(env.p, "cast", "set", "Ada", "--real-refs", "r002") == 0
    f = facts(env.run("r001")[1])
    assert "Image 1 is how the real design looks" in f["prompt"] and len(f["references"]) == 1


def test_one_that_was_paid_for_and_did_not_arrive_comes_in_for_nothing(env):
    code, out = env.run("r001", "--go", FAKE_SAYS="lost")
    assert code == 4 and "the next press brings it in for nothing" in end(out) and fp.shelf.to_make(entry(env.p))
    L = fp.Ledger(str(env.p)).load()
    assert fp.world_spend(L)["total"] == 0.05 and [r["job"] for r in fp.off_ledger(L)] == ["library:r001"]  # counted, though the ledger has no picture
    f = facts(env.run("r001")[1])
    assert (f["bring"], f["usd"]) == (1, 0.0)
    code, out = env.run("r001", "--go", FAKE_SAYS="lost", FAKE_BACK="1")
    assert code == 0 and len(env.asked("submit")) == 1 and fp.shelf.in_use(entry(env.p))["made_with"]["request_id"] == "req1"
    L = fp.Ledger(str(env.p)).load()
    assert fp.world_spend(L)["total"] == 0.05 and fp.off_ledger(L) == []


@pytest.mark.parametrize("says", ["silent", "gone"])
def test_no_answer_holds_the_next_request_until_the_director_has_looked(env, says):
    code, out = env.run("r001", "--go", FAKE_SAYS=says)
    assert code == 4 and "may have been charged" in end(out)
    code, out = env.run("r001", "--go")
    assert code == 3 and len(env.asked("submit")) == 1 and end(out).startswith("refused: Picture 1")
    assert facts(out)["open"][0]["take"] == 1 and "look at fal's own page" in facts(out)["open"][0]["said"]
    mgr = runs.RunManager(env.projects, [sys.executable, str(FAKE)], TOOLS, picture_runner=str(env.tool))
    assert mgr.still_prepare("alpha", "r001")["open"][0]["said"].startswith("Picture 1")
    refused(409, mgr.still_not_made, "alpha", "r001", 7)
    refused(400, mgr.still_not_made, "alpha", "../r001", 1)
    assert mgr.still_not_made("alpha", "r001", 1) == {"ok": True}
    assert env.run("r001", "--go")[0] == 0 and len(ledger(env.p)["costs"]) == 1


@pytest.mark.parametrize("says, word", [("no", "nothing was charged"), ("failed", "made no picture of it")])
def test_a_no_of_the_provider_costs_nothing_and_the_next_press_asks_again(env, says, word):
    code, out = env.run("r001", "--go", FAKE_SAYS=says)
    assert code == 4 and word in end(out) and fp.shelf.to_make(entry(env.p)) and ledger(env.p)["costs"] == []
    assert env.run("r001", "--go")[0] == 0


def test_several_are_asked_for_one_by_one_until_stop(env, tmp_path):
    stop = tmp_path / "stop"
    code, out = env.run("r001", "--n", "3", "--go", f"--stop-file={stop}", FAKE_THEN=f"len(rows('download')) == 2 and Path(r'{stop}').touch()")
    e = entry(env.p)
    assert code == 6 and fp.shelf.to_make(e) and [c["n"] for c in e["takes"]] == [1, 2] and "2 of 3 pictures" in end(out)
    assert len(env.asked("submit")) == 2 and len(ledger(env.p)["costs"]) == 2 and not stop.exists()
    assert fp_run(env.p, "picture", "keep", "r001", "2") == 0 and fp.shelf.path(entry(env.p)) == e["takes"][1]["path"]


def test_an_entry_that_was_filled_meanwhile_keeps_its_picture_and_the_paid_one(env):
    f = png(env.p / "own.png")
    then = f"import subprocess; subprocess.run([sys.executable, r'{FP / 'fp.py'}', 'ref', r'{env.p}', 'fill', 'r001', r'{f}'], check=True, capture_output=True)"
    code, out = env.run("r001", "--go", FAKE_THEN=then)
    e = entry(env.p)
    assert code == 0, out
    assert fp.shelf.path(e).endswith("own.png") and [c["made_with"]["request_id"] for c in e["takes"]] == ["req1"] and len(ledger(env.p)["costs"]) == 1


@pytest.mark.parametrize("onto", [True, False])
def test_only_the_press_on_the_shot_puts_it_over_a_real_picture(env, onto):
    p, sid = env.p, "sx1"
    for argv in (("scene", "add", "sx", "--name", "The door"), ("shot", "sx", "add", sid, "--range", "0", "2", "--action", "A door opens."),
                 ("art", sid, "board", "add", str(png(p / "mine.png"))), ("shot", "sx", "picture-want", sid)):
        assert fp_run(p, *argv) == 0, argv
    e = fp.rough_stills.begun(ledger(p), sid)["id"]
    assert fp_run(p, "ref", "set", e, "--route", next(r for r in fp.stills.STILLS if fp.stills.sent(r))) == 0
    code, out = env.run(e, "--go", *([f"--onto={sid}"] if onto else []))
    sh = next(sh for sc in ledger(p)["scenes"] for sh in sc["shots"] if sh["id"] == sid)
    assert code == 0 and ("in the library only" in out) is not onto, out
    assert (fp.current(fp.slot("shot", sh, "board"))["path"] != "mine.png") is onto


@pytest.mark.parametrize("onto", [True, False])
def test_one_that_comes_in_later_goes_where_its_own_press_said(env, onto):
    """Pressed on the shot, paid for, and not arrived: whichever press brings it in, also one from Assets, it is that shot's picture."""
    p, sid = env.p, "sx1"
    for argv in (("scene", "add", "sx", "--name", "The door"), ("shot", "sx", "add", sid, "--range", "0", "2", "--action", "A door opens."),
                 ("art", sid, "board", "add", str(png(p / "mine.png"))), ("shot", "sx", "picture-want", sid)):
        assert fp_run(p, *argv) == 0, argv
    e = fp.rough_stills.begun(ledger(p), sid)["id"]
    assert fp_run(p, "ref", "set", e, "--route", next(r for r in fp.stills.STILLS if fp.stills.sent(r))) == 0
    code, out = env.run(e, "--go", *([f"--onto={sid}"] if onto else []), FAKE_SAYS="lost")
    assert code == 4 and "onto" not in (p / fp.LEDGER).read_text(encoding="utf-8"), out
    code, out = env.run(e, "--go", FAKE_SAYS="lost", FAKE_BACK="1")  # the press that brings it in names no shot
    sh = next(sh for sc in ledger(p)["scenes"] for sh in sc["shots"] if sh["id"] == sid)
    assert code == 0 and ("in the library only" in out) is not onto, out
    assert (fp.current(fp.slot("shot", sh, "board"))["path"] != "mine.png") is onto


def test_what_changed_since_it_was_shown_is_not_sent(env):
    f = facts(env.run("r001")[1])
    assert fp_run(env.p, "ref", "set", "r001", "--size", "4K") == 0
    code, out = env.run("r001", "--go", f"--sends={f['sends']}")
    assert code == 3 and "changed since it was shown" in out and env.asked("submit") == []


# --------------------------------------------------------------------------- the desk
def test_the_desk_shows_the_price_first_and_start_sends_it(env):
    mgr = runs.RunManager(env.projects, [sys.executable, str(FAKE)], TOOLS, picture_runner=str(env.tool))
    q = mgr.still_prepare("alpha", "r001")
    assert (q["paid"], q["usd"], q["one_press"], q["problems"], q["open"]) == (True, 0.0525, False, [], []) and env.asked("submit") == []
    refused(410, mgr.still_start, "alpha", "nonsense", "r001")
    mgr.still_start("alpha", q["quote"], "r001")
    r = tool_done(mgr, "alpha", "still")
    assert (r["state"], r["paid"], r["outcome"]) == ("done", True, "Ada's sheet is made.") and len(env.asked("submit")) == 1
    assert fp.shelf.path(entry(env.p)) and "sent/" not in json.dumps(r)


def test_a_desk_that_makes_nothing_paid_sends_no_picture_either(env):
    mgr = runs.RunManager(env.projects, [sys.executable, str(FAKE)], TOOLS)
    assert "nothing that costs money" in refused(409, mgr.still_prepare, "alpha", "r001").message
    assert "on this PC only" in refused(409, mgr.still_prepare, "alpha", "r001", None, 2, 1).message


def test_the_page_knows_the_models_and_what_a_picture_would_cost(env):
    L = fp.Ledger(str(env.p)).load()
    v = pictures.view(fp, L, fp.find_ref(L.data, "r001"), lambda path: {"path": path})
    assert (v["how"], v["sending"]["usd"], v["sending"]["aspect"], v["sending"]["blocked"]) == (SENT, 0.0525, "16:9", [])
    edit(env.p, lambda led: led["library"][0].update(route="krea2", sent_as={"size": "4K"}))
    L = fp.Ledger(str(env.p)).load()
    v = pictures.view(fp, L, fp.find_ref(L.data, "r001"), lambda path: {"path": path})
    assert v["how"] == LOCAL and "sending" not in v
    from film_production.desk import server
    assert fields.ASSET_VOCAB["picture_makers"] == stills.rows() and set(paid.PAID).isdisjoint(stills.STILLS)
