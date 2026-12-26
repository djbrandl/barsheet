"""The guides reach the work: core/guides.py names files that are there and that a turn may read, the turn is told them by what
it is asked, and the routines and the table every turn is sent to name the same ones."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import server  # noqa: E402
from film_production.core import guides  # noqa: E402
from film_production.core.stills import STILLS  # noqa: E402
from test_film_desk import pdesk  # noqa: E402,F401
from test_picture_prompts import hand  # noqa: E402,F401
from test_targets import fp  # noqa: E402

CRAFT = ROOT / guides.CRAFT
ROUTINES = ROOT / "pipelines/film/routines"


def test_every_guide_is_there_and_in_a_folder_a_turn_may_read():
    for g in guides.every():
        assert any(g.startswith(d + "/") for d in server.DOC_DIRS), g
        home = ROOT if (ROOT / g).exists() else fp.comfy_home()
        if home is not ROOT and (home == ROOT or not (home / "_shared").is_dir()):
            continue  # no ComfyUI workspace on this PC
        assert (home / g).is_file(), g


def test_every_model_a_run_can_have_has_its_guide_and_the_acting_one():
    for target, row in fp.load_targets().TARGETS.items():
        if row["kind"] != "own":
            its = guides.for_prompt(target)
            assert its and guides.ACTING in its, target
    assert guides.for_prompt(None) == guides.for_prompt("own") == ()


def test_every_craft_file_is_named_by_a_routine_a_contract_or_the_registry():
    """But for those the craft index says are not in use, or only look up from another file of the folder."""
    aside = {"castless-guide.md", "shot-block-grammar.md", "ownership.md", "takes-tool.md"}
    said = " ".join(p.read_text(encoding="utf-8") for p in [*ROUTINES.glob("*.md"), *(ROOT / "pipelines/film").glob("*/CONTEXT.md"),
                                                            ROOT / "pipelines/film/CONTEXT.md"]) + " ".join(guides.every())
    assert [p.name for p in CRAFT.glob("*.md") if p.name not in {"CONTEXT.md", *aside} and p.name not in said] == []


def test_the_table_every_turn_is_sent_to_names_the_registrys_guides():
    index = guides.CRAFT.rstrip("/") + "/CONTEXT.md"
    assert f'"Words and their guide" in `{index}`' in (ROOT / "pipelines/film/CONTEXT.md").read_text(encoding="utf-8")
    table = (ROOT / index).read_text(encoding="utf-8").split("## Words and their guide")[1].replace("`C/", f"`{guides.CRAFT}")
    for g in {guides.PROMPT[t][0] for t in guides.PROMPT} | {guides.ACTING, guides.DESIGN, guides.PICTURES, guides.VOICE, guides.PLATES}:
        assert f"`{g}`" in table, g


@pytest.mark.parametrize("routine, wants", [
    ("scenes-to-prompt", [guides.ACTING, *(guides.PROMPT[t][0] for t in guides.PROMPT)]), ("plan-from-beats", [guides.ACTING]),
    ("cast-designs", [guides.DESIGN]), ("asset-pictures", [guides.DESIGN, guides.PICTURES, STILLS["nano-banana-3"].guides[0]]),
    ("story-from-idea", [guides.HOOK]), ("sound-for-a-scene", [guides.VOICE])])
def test_a_routine_names_the_guides_of_what_it_writes(routine, wants):
    text = (ROUTINES / f"{routine}.md").read_text(encoding="utf-8")
    assert [w for w in wants if w not in text] == []


def test_every_file_a_routine_names_is_there():
    for f in ROUTINES.glob("*.md"):
        for rel in re.findall(r"`(pipelines/film/[\w./-]+\.md)`", f.read_text(encoding="utf-8")):
            assert (ROOT / rel).is_file(), (f.name, rel)


def test_a_request_that_names_a_run_is_told_its_models_guides(hand):
    app, L = hand.app, hand.app.load("beta")[0]
    item, jobs = app.thread_item("beta", "project"), {jb["id"]: jb for sc in L.data["scenes"] for jb in sc["jobs"]}
    jid, jb = next(iter(jobs.items()))
    line = app.guide_line("beta", item, f"Write a new version of the prompt of job {jid}.")
    assert f"the prompt of {jid}," in line and all(g in line for g in guides.for_prompt(fp.load_targets().job_target(jb))) and guides.SYMPTOMS not in line
    assert guides.SYMPTOMS in app.guide_line("beta", item, f"Rewrite {jid} for its next take. I set take 1 aside: the face.")
    assert app.guide_line("beta", item, "Make the film shorter.") == ""


def test_an_items_own_conversation_is_told_the_guides_of_its_words(hand):
    app = hand.app
    jid = next(jb["id"] for sc in app.load("beta")[0].data["scenes"] for jb in sc["jobs"])
    for key, want in ((f"job:{jid}", guides.ACTING), ("scene:s01", guides.ACTING), ("rung:s01/plan", guides.ACTING)):
        assert want in app.guide_line("beta", app.thread_item("beta", key), "Make it better."), key
    assert guides.for_item("cast") == (guides.DESIGN, guides.PICTURES)
    assert guides.for_item("library", entry={"route": "krea2", "cast": ["Ada"]}) == (*STILLS["krea2"].guides, guides.DESIGN)
    assert guides.for_item("library", entry={"route": "blender"}) == ()


NO_GUIDE = """## Subject

Reference asset definitions — use these exact labels throughout the generation:

- `image_1` — Baker sheet: defines the baker's face, hair, apron and build. It must not define camera framing, opening composition or the white background.
- `image_2` — Bakery plate: defines the room, its materials and its light. It must not define who stands where.

The baker is a woman of sixty with a flour-dusted brown apron. The boy is ten, in a red coat, his head level with the counter top.
The baker stands left of the counter, the boy right of it, the street door behind him, in every shot.

## Action

What follows establishes the shots in order, each at its time.

### 00:00.000–00:03.000 — Wide: the boy at the door

The baker (`image_1`) wipes the counter of the bakery (`image_2`). At 00:01.500 the boy pushes the door and a bell rings. Hard cut.

### 00:03.000–00:08.000 — Close-up: the baker looks up

Her brow lifts, her eyes go to the door and stay there; her hand stops on the cloth. At 00:05.000 she says the line.

Spoken language lock: English. A low, dry voice, unhurried.
Exact spoken dialogue: "You're late."

She holds his gaze, breathing slowly, the cloth still in her hand.

## Camera

00:00.000–00:03.000: wide, 28 mm, at the baker's eye height, from the counter's end, locked.
00:03.000–00:08.000: close-up, 85 mm, eye height, one slow push that starts at her shoulders and ends on her face.

## Style

Natural morning light through one window, warm wood, fine grain, true skin.

## Constraints

Timing
- Total video duration: exactly 8 seconds.
- Two shots, one cut, at 00:03.000, and no other cut.

Reference fidelity
- `image_1` gives the baker's identity and nothing else.
- `image_2` gives the room and nothing else.

Character and environmental continuity
- The baker stays left of the counter, the boy right of it.

Audio and dialogue performance
- Exact spoken dialogue: "You're late."
- The door bell at 00:01.500, cloth on wood, and no music.

Final frame
- The baker's face, still looking at the door.

Negative prompts
no subtitles, no captions, no text overlays, no extra shots, no altered event order, no changes to the shot timing

Highest-priority instruction: the baker looks up at the boy who came in late and says one line, in two shots, `image_1` as her identity and `image_2` as the room, ending on her held look.
"""


def test_a_seedance_prompt_with_no_guide_clip_has_a_form_of_its_own():
    """prompt.md, With no guide clip: the times are the prompt's own, and no blockout may be named."""
    pl = fp.sibling("prompt_lint")
    assert pl.lint(NO_GUIDE, 2, 0, 0, 8)["failures"] == []
    named = pl.lint(NO_GUIDE.replace("## Style\n", "## Style\n\nFollow the 3D blockout.\n"), 2, 0, 0, 8)["failures"]
    assert len(named) == 1 and "sends no guide clip" in named[0]
    assert any("Blockout fidelity and timing" in f for f in pl.lint(NO_GUIDE, 2, 1, 0, 8)["failures"])  # with a clip: the form as it was
    assert any("never stated" in f and "'Timing'" in f for f in pl.lint(NO_GUIDE.replace("exactly 8 seconds", "short"), 2, 0, 0, 8)["failures"])
