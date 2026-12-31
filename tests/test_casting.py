"""The pictures of a job come from its shots: who a shot shows is read from the plan, the pictures join the jobs by themselves,
and what is not sent or not named is said beside Start."""
import pytest

from test_one_press import ROOT, fp, job, load, png, run, save, touch, p  # noqa: F401

casting = fp.casting
PLAN = """# The fitting

Location: the shop
Track: direct

## Structure

D1. He waits, beats 1-2
D2. She comes, beats 3-4
TURN = D2

## Beats

1. The TAILOR threads a needle in the tailor's window.
2. He looks up.
3. The CLIENT stands at the door.
4. He measures her arm.
Count: 4 beats

## Shots

| id | beats | size | lens | height | move | dur | intent | cut |
|---|---|---|---|---|---|---|---|---|
| sh010 | 1-2 | wide | 35 | eye 1.5m | HOLD | 4 | calm | hard cut |
| sh020 | 3 | medium | 50 | eye 1.5m | HOLD | 3 | calm | hard cut |
| sh030 | 4 | cu | 85 | eye 1.5m | HOLD | 3 | calm | hard cut |

## Runtime

Total: 10 s | Beats: 4 | Per beat: 2.5 s | Budget: 1.6-1.9 s per beat
"""


@pytest.fixture
def world(p):
    """A scene s09 whose plan names two people and a place, two of the three drawn."""
    run(p, "cast", "add", "Tailor", "--sheet", str(touch(p / "refs/tailor.png", png(8, 8))))
    run(p, "cast", "add", "Client", "--about", "a client")
    run(p, "location", "add", "the shop", "--plate", str(touch(p / "refs/shop.png", png(8, 9))))
    run(p, "scene", "add", "s09", "--name", "Fitting")
    return p


def scene(p, sid="s09"):
    return next(s for s in load(p)["scenes"] if s["id"] == sid)


def told(p):
    return {s["id"][-5:]: (s["cast"], fp.guises.place_of(scene(p), s)) for s in scene(p)["shots"]}


def sends(p, jid):
    by = {e["id"]: e["path"] for e in load(p)["library"]}
    return [by[r["ref"]] for r in job(p, jid)["refs"]]


def imported(p):
    f = touch(p / "plan_in.md", PLAN.encode())
    run(p, "plan", "s09", "add", str(f))
    run(p, "shots", "s09", "import", str(f))


def gaps(p, jid):
    L = fp.Ledger(str(p)).load()
    sc = next(s for s in L.data["scenes"] if any(j["id"] == jid for j in s["jobs"]))
    return casting.gaps(fp, L, sc, next(j for j in sc["jobs"] if j["id"] == jid))


def test_shots_get_who_and_where_from_the_plan(world):
    imported(world)
    assert told(world) == {"sh010": (["Tailor"], "the shop"), "sh020": (["Client"], "the shop"),
                           "sh030": (["Tailor", "Client"], "the shop")}


def test_what_the_director_set_or_cleared_stays(world):
    p = world
    imported(p)
    sid = scene(p)["shots"][0]["id"]
    run(p, "shot", "s09", "set", sid, "--cast", "", "--location", "")
    run(p, "shots", "s09", "import", str(p / "plan_in.md"))
    assert told(p)["sh010"] == ([], "the shop")  # with no place of its own it is where its scene is
    run(p, "scene", "set", "s09", "--location", "")
    run(p, "shots", "s09", "import", str(p / "plan_in.md"))
    assert told(p)["sh010"] == ([], None) and scene(p)["location"] is None
    assert told(p)["sh020"] == (["Client"], "the shop")


def test_a_shot_from_before_still_sends_its_pictures(world):
    p = world
    imported(p)
    led = load(p)
    for sh in next(s for s in led["scenes"] if s["id"] == "s09")["shots"]:
        sh.update(cast=[], location=None)
        sh.pop("made_by", None)
    save(p, led)
    ids = ",".join(s["id"] for s in scene(p)["shots"])
    run(p, "job", "s09", "add", "j9", "--duration", "10", "--shots", ids, "--target", "h3")
    assert sends(p, "j9") == ["refs/tailor.png", "refs/shop.png"]


@pytest.fixture
def made(world):
    imported(world)
    ids = ",".join(s["id"] for s in scene(world)["shots"])
    run(world, "job", "s09", "add", "j9", "--duration", "10", "--shots", ids, "--target", "h3")
    return world


def test_a_picture_that_comes_later_joins_the_job_at_the_end(made):
    p = made
    run(p, "cast", "set", "Client", "--sheet", str(touch(p / "refs/client.png", png(9, 8))))
    assert sends(p, "j9") == ["refs/tailor.png", "refs/shop.png", "refs/client.png"]


def test_a_new_sheet_takes_the_place_of_the_old_one(made):
    p = made
    run(p, "cast", "set", "Tailor", "--sheet", str(touch(p / "refs/tailor2.png", png(9, 9))))
    assert sends(p, "j9") == ["refs/tailor2.png", "refs/shop.png"]


def test_a_job_with_a_picked_take_is_left_alone(made):
    p = made
    led = load(p)
    jb = next(j for s in led["scenes"] for j in s["jobs"] if j["id"] == "j9")
    f = touch(p / "jobs/j9/take_1.mp4", b"x")
    jb["takes"].append({"n": 1, "path": "jobs/j9/take_1.mp4", "usd": 0, "date": "2026-01-01", "verdict": "approved",
                        "sha1": fp.facts(f)[0], "bytes": 1, "notes": []})
    save(p, led)
    run(p, "cast", "set", "Client", "--sheet", str(touch(p / "refs/client.png", png(9, 8))))
    assert sends(p, "j9") == ["refs/tailor.png", "refs/shop.png"]


def test_a_picture_taken_off_by_hand_is_not_put_back(made, capsys):
    p = made
    rid = next(e["id"] for e in load(p)["library"] if e["path"] == "refs/shop.png")
    run(p, "job", "s09", "ref", "j9", "remove", rid)
    assert job(p, "j9")["without"] == ["location:the shop"] and gaps(p, "j9")["unsent"] == []
    capsys.readouterr()
    run(p, "job", "s09", "ref", "j9", "fill")
    assert sends(p, "j9") == ["refs/tailor.png"] and "left out by hand: location:the shop" in capsys.readouterr().out
    run(p, "job", "s09", "ref", "j9", "add", rid, "--role", "location")
    assert "without" not in job(p, "j9")


def test_what_is_not_sent_or_not_named_is_said_and_fill_mends_it(made, capsys):
    p = made
    led = load(p)
    next(j for s in led["scenes"] for j in s["jobs"] if j["id"] == "j9")["refs"] = []
    save(p, led)
    assert gaps(p, "j9")["unsent"] == ["Tailor's sheet", "the shop's plate"]
    L = fp.Ledger(str(p)).load()
    sc = next(s for s in L.data["scenes"] if s["id"] == "s09")
    assert any("does not send Tailor's sheet, the shop's plate" in x for x in fp.missing_before(L, sc, sc["jobs"][0]))
    run(p, "job", "s09", "ref", "j9", "fill")
    run(p, "art", "j9", "prompt", "add", str(touch(p / "pr.txt", b"<Picture 1> is the Tailor. He sews.")))
    assert gaps(p, "j9") == {"unsent": [], "unnamed": ["<Picture 2> (the shop)"], "lines": [
        "The prompt never names <Picture 2> (the shop), so the model is not told what it is for."]}
    capsys.readouterr()
    run(p, "package", "j9")
    assert "notice: The prompt never names <Picture 2>" in capsys.readouterr().out
    run(p, "art", "j9", "prompt", "add", str(touch(p / "pr2.txt", b"<Picture 1> is the Tailor, <Picture 2> the shop.")))
    assert gaps(p, "j9")["lines"] == []


def test_a_job_that_starts_from_a_frame_or_was_written_by_hand_is_not_asked_for_pictures(made):
    p = made
    rid = load(p)["library"][0]["id"]
    run(p, "job", "s09", "ref", "j9", "clear")
    run(p, "job", "s09", "ref", "j9", "add", rid, "--role", "first")
    led = load(p)
    next(j for s in led["scenes"] for j in s["jobs"] if j["id"] == "j9").pop("without", None)
    save(p, led)
    assert gaps(p, "j9")["lines"] == []


def test_a_take_attaches_what_its_shots_have_and_it_does_not():
    shots = "".join((ROOT / "scripts/film_production/desk/static/js" / f).read_text(encoding="utf-8") for f in ("views/run.js", "takeform.js"))
    assert 'op: "job.ref.fill"' in shots and 'label: unsent.length ? (has ? byAi : (x) => x)(act("attach", "Attach What Is Missing"))' in shots
    assert "const mend = unsent ? mendOf(job) : null;" in shots  # it stands beside Attach, under the list it adds to


def test_a_scene_sends_the_picture_of_the_look_chosen_for_it(made):
    """The first look's picture stays what every other scene sends; a new one of it does not push the scene's own out."""
    run(made, "ref", "add", str(touch(made / "refs/wet.png", png(9, 9))), "--cast", "Tailor")
    lib = {e["path"]: e["id"] for e in load(made)["library"]}
    jid = scene(made)["jobs"][0]["id"]
    assert "refs/tailor.png" in sends(made, jid)
    run(made, "guise", "add", "cast:Tailor", "--name", "Soaked", "--about", "His coat is dripping wet")
    run(made, "guise", "set", "cast:Tailor/g02", "--picture", lib["refs/wet.png"])
    assert "refs/tailor.png" in sends(made, jid)  # no scene has it yet
    run(made, "guise", "wear", "s09", "cast:Tailor/g02")
    assert "refs/wet.png" in sends(made, jid) and "refs/tailor.png" not in sends(made, jid)
    assert not gaps(made, jid)["unsent"]
    run(made, "cast", "set", "Tailor", "--sheet", str(touch(made / "refs/tailor2.png", png(10, 9))))
    assert "refs/wet.png" in sends(made, jid) and "refs/tailor2.png" not in sends(made, jid)
    assert fp.main(["guise", str(made), "wear", "s09", "cast:Tailor/g07"]) == 1  # no such look
    run(made, "guise", "wear", "s09", "cast:Tailor")
    assert "refs/tailor2.png" in sends(made, jid) and "refs/wet.png" not in sends(made, jid) and "guises" not in scene(made)
