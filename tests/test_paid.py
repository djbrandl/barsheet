"""The contract of the paid models (core/paid_model.py) and the providers (sends.Provider): every one of them keeps it, what is shared
names none of them, and one that is made up here works everywhere from its own class alone."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from film_production import fp, takes, targets  # noqa: E402
from film_production.core import guides, paid, sends  # noqa: E402
from film_production.core.paid_model import KINDS, PaidModel  # noqa: E402
from test_film_desk_runs import desk, edit_job, ready, runs  # noqa: E402,F401  (desk is a fixture)

FP = REPO / "scripts/film_production"


@pytest.mark.parametrize("m", paid.PAID.values(), ids=list(paid.PAID))
def test_a_paid_model_says_all_of_itself(m):
    assert isinstance(m, PaidModel) and m.quality in m.qualities and set(m.most) == set(KINDS)
    for f in (m.stage, m.guide, f".claude/skills/{m.skill}/SKILL.md"):
        assert (REPO / f).is_file(), f
    assert (FP / f"core/{m.id}.py").is_file()
    for q in m.qualities.values():
        assert m.ways[q.route].rates[q.res] > 0
    for route, way in m.ways.items():
        r = sends.ROUTES[route]
        assert (r.provider.id, r.model, r.durations, r.guide_is_length) == (way.provider, way.model, m.durations, m.guide_is_length)
        assert m.id in route and paid.by_route(route) is m and takes.LOG_ROUTE[route] in takes.RATES  # a job names its model by its route too
    assert fp.default_route(m.id) == m.route and guides.for_prompt(m.id)[0] == m.guide and targets.TARGETS[m.id]["kind"] == "paid"
    # what the runner sends for what a prompt here says: each name, however it is written, becomes the one the model knows
    for kind in KINDS:
        assert m.SENT.fullmatch(m.sent_name(kind, 2))


@pytest.mark.parametrize("m", paid.PAID.values(), ids=list(paid.PAID))
def test_the_ledgers_price_is_the_runners(m):
    for q in m.qualities.values():
        for guide in (0, 5):
            secs, ref, rate = sends.ROUTES[q.route].price({"duration": 5, "resolution": q.res}, [guide] if guide else [])
            pr = m.price(q.route, q.res, 5, guide if m.guide_is_length else 0)
            assert (pr["billed_seconds"], pr["rate_per_s"], pr["usd"]) == (secs, rate, round(secs * rate, 2))
            assert takes.price(5, q.res, guide if m.guide_is_length else 0, takes.LOG_ROUTE[q.route]) == pytest.approx(secs * rate)


def test_what_is_shared_names_no_model():
    """Seedance alone is named, where older jobs and worlds have nothing but its name, and by its own grammar (prompt_lint)."""
    others = [m for m in paid.PAID if m != "seedance"]
    pat = re.compile(rf"""["'](?:{'|'.join([*others, *(r for m in others for r in paid.PAID[m].ways)])})["']""")
    files = [*(FP / x for x in ("targets.py", "takes.py", "fp.py", "guide_lint.py", "prompt_lint.py")), *(FP / "desk").glob("*.py"),
             *(f for f in (FP / "core").glob("*.py") if f.stem not in paid.PAID), *(FP / "desk/static/js").rglob("*.js"),
             REPO / targets.PAID_RUNNER]
    assert [f"{f.name}: {m.group(0)}" for f in files for m in pat.finditer(f.read_text(encoding="utf-8"))] == []


NEW = r'''
import json, sys
from pathlib import Path
sys.path[:0] = [r"@REPO@/scripts", r"@REPO@/tests"]
from film_production.core import paid
from film_production.core.paid_model import Limits, PaidModel, Quality, Way

class Toy(PaidModel):
    id, name, title = "toy", "Toy", "Toy 1"
    stage, guide, skill, grammar = "pipelines/film/09-magi/CONTEXT.md", "pipelines/film/09-magi/prompt.md", "toy", "Toy's guide"
    ways = {"fal-toy": Way("fal", "a/toy", {"720p": 0.02}, app="a/toy"), "replicate-toy": Way("replicate", "a/toy-r", {"720p": 0.03})}
    qualities = {"fal": Quality("fal-toy", "720p"), "rep": Quality("replicate-toy", "720p")}
    quality, rates_date = "fal", "2026-01-01"
    durations, most, aspects, prompt_max = range(1, 9), {"image": 2, "video": 0, "audio": 0}, ("16:9",), 900
    limits = Limits(clip_s=(0, 0), clips_s=0, sound_s=(0, 0))
    def body(self, route, text, inp, urls): return {"words": text, "pics": urls["image"]}
    def endpoint(self, route, files): return self.ways[route].model
    def can(self): return {"Length": "1 to 8 s"}

paid.PAID["toy"] = Toy()
from test_targets import add_job, build, comp, fp, held, targets
from film_production import takes
from film_production.core import sends
p = build(Path(sys.argv[1]))
add_job(p, "j", clip=False, refs=[("r002", "character")], target="toy", route="fal-toy", h3=None)
pkg, problems = comp(p, "j")
spec = pkg["job_json"]["spec"]
rep = sends.ROUTES["replicate-toy"]
assert fp.main(["job", str(p), "s01", "set", "j", "--quality", "rep"]) in (0, None)
said = {"problems": problems, "route": spec["route"], "usd": spec["price"]["usd"], "label": targets.TARGETS["toy"]["label"],
        "rep": comp(p, "j")[0]["job_json"]["spec"]["route"], "host": rep.provider.name, "log": takes.price(5, "720p", 0, "replicate-toy"),
        "card": held(p, "j")["toy"]["usd"], "grammar": targets.prompt_check(fp.Ledger(str(p)).load(), fp.Ledger(str(p)).load().data["scenes"][0]["jobs"][0], comp(p, "j")[0])["grammar"],
        "body": rep.build({"text": "x", "images": ["a"], "videos": [], "audios": []}, {}, {"a": "u"}, {})}
print("SAID" + json.dumps(said))
'''


def test_a_model_made_up_here_over_two_providers_works_from_its_class_alone(tmp_path):
    f = tmp_path / "toy.py"
    f.write_text(NEW.replace("@REPO@", REPO.as_posix()), encoding="utf-8")
    r = subprocess.run([sys.executable, str(f), str(tmp_path / "w")], capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=REPO)
    assert "SAID" in r.stdout, r.stdout + r.stderr
    assert json.loads(r.stdout.split("SAID")[1]) == {
        "problems": [], "route": "fal-toy", "usd": 0.1, "label": "Toy 1 (fal or Replicate, paid)", "rep": "replicate-toy", "host": "Replicate",
        "log": 0.15, "card": 0.15, "grammar": "Toy's guide", "body": {"words": "x", "pics": ["u"]}}


def test_the_price_check_names_the_model_and_what_a_hand_written_file_asks_for(desk):  # noqa: F811
    led = json.loads((desk.alpha / "production.json").read_text(encoding="utf-8"))
    assert led["scenes"][0]["jobs"][0].get("target") is None  # the route it has says which model makes it
    edit_job(desk.alpha, "j_a", duration_s=6)
    f, q = desk.mgr.check_facts("alpha", "j_a"), ready(desk.mgr)
    for x in (f, q):
        assert (x["target"], x["seconds"], x["res"], x["by_hand"], x["usd"]) == ("seedance", 5, "480p", True, 1.32)
    with pytest.raises(runs.RunError):  # the price that was shown is the one that is held to
        desk.mgr.start("alpha", q["id"], 1.31, "performance", None)
    assert desk.calls() == []
    L = fp.Ledger(str(desk.alpha)).load()
    job = L.data["scenes"][0]["jobs"][0]
    assert targets.sends_hand(L, job) and not targets.sends_hand(L, {**job, "target": "h3"})
