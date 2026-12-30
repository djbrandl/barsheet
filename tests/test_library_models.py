"""A 3D model (.glb) in the world's library: which file is taken, what the entry can do, where it is shown, and that no picture, video or sound
model is ever given one."""
from __future__ import annotations

import json
import struct

import pytest

from made_glb import glb
from test_assets_library_page import SET
from test_film_desk import beta, desk, fp, ok, pdesk, refused, server, touch  # noqa: F401  (desk and pdesk are fixtures)
from test_find import NODE
from test_pictures_page import answers, page  # noqa: F401  (page is a fixture)
from test_reply_form import undo
from test_take_page import SHOOT, takes

from film_production.core import glb as glb_

UP = "/api/projects/beta/upload?name="


def packed(it, bin_=b"\0" * 64, *, more=b"") -> bytes:
    """A .glb around any list of parts: a dict, or the bytes themselves."""
    words = it if isinstance(it, bytes) else json.dumps(it).encode()
    body = struct.pack("<II", len(words), 0x4E4F534A) + words + (struct.pack("<II", len(bin_), 0x004E4942) + bin_ if bin_ is not None else b"") + more
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def parts(**change) -> dict:
    """The least that can be drawn, with something of it changed."""
    return {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "buffers": [{"byteLength": 64}], "accessors": [{"count": 5}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}], **change}


# --------------------------------------------------------------------------- the file
def why(tmp_path, data: bytes, name="crane.glb"):
    return glb_.why_not(touch(tmp_path / name, data))


@pytest.mark.parametrize("data", [glb(), glb(moves=True, light=True), glb(needs=["KHR_materials_unlit", "EXT_texture_webp", "KHR_texture_basisu"]), packed(parts()),
                                  packed(parts(extensionsUsed=["EXT_meshopt_compression"])), packed(b"\xef\xbb\xbf" + json.dumps(parts()).encode()),
                                  packed(parts(buffers=[{"byteLength": 1, "uri": "data:application/octet-stream;base64,AA=="}]), None),
                                  packed(parts(nodes=[{"children": [1]}, {"mesh": 0}]))])
def test_a_whole_file_is_taken_whatever_its_name_is_spelled_like(tmp_path, data):
    assert why(tmp_path, data) is None and why(tmp_path, data, "CRANE 2.GLB") is None


WHOLE, PACKED, OTHER, OUTSIDE, NONE, PARTS, FACES = "is not a whole .glb file", "is compressed", "of another version than 2", "lies in another file", "has no solid shape", "too many parts", "too many faces"


@pytest.mark.parametrize("data, says", [
    (b"", WHOLE), (b"glTF", WHOLE), (b"\x89PNG\r\n\x1a\n" + b"0" * 60, WHOLE), (json.dumps(parts()).encode(), WHOLE), (glb()[:-40], WHOLE), (glb()[:300], WHOLE), (glb()[:16], WHOLE),
    (glb(version=1), OTHER), (glb(version=3), OTHER),
    (glb(needs=["KHR_draco_mesh_compression"]), PACKED), (glb(needs=["EXT_meshopt_compression"]), PACKED), (glb(needs=["KHR_meshopt_compression"]), PACKED),
    (packed(parts(extensionsUsed=["KHR_draco_mesh_compression"])), PACKED),  # the loader stops at it also where it is not required
    (packed(parts(buffers=[{"byteLength": 64}, {"byteLength": 900}])), PACKED),
    (glb(outside="crane.bin"), OUTSIDE),
    (packed(parts(meshes=[])), NONE), (packed(parts(scenes=[{"nodes": []}])), NONE), (packed(parts(meshes=[{"primitives": [{"attributes": {"POSITION": 0}, "mode": 1}]}])), NONE), (packed(parts(scene=7)), NONE),
    (packed(parts(nodes=[{"children": [0]}])), NONE), (packed(parts(accessors=[])), NONE), (packed(parts(accessors=[{"count": 0}])), NONE),
    (packed(parts(nodes=[{"mesh": 0}] * 20_001, scenes=[{"nodes": list(range(20_001))}])), PARTS), (packed(parts(accessors=[{"count": 30_000_001}])), FACES),
    (packed(parts(nodes=[{"mesh": 0}] * 7, scenes=[{"nodes": list(range(7))}], accessors=[{"count": 5_000_000}])), FACES),
    (packed(parts(nodes=[{"mesh": 0, "extensions": {"EXT_mesh_gpu_instancing": {"attributes": {"TRANSLATION": 1}}}}], accessors=[{"count": 4000}, {"count": 10_000}])), FACES)], ids=lambda x: x if isinstance(x, str) else f"{len(x)} bytes")
def test_a_file_that_cannot_be_drawn_is_refused_in_a_sentence_that_says_what_to_do(tmp_path, data, says):
    said = why(tmp_path, data)
    assert said.startswith(("crane.glb ", "The shape of crane.glb ")) and says in said and "xport it again" in said.replace("Export the 3D model again", "Export it again") and "\n" not in said


@pytest.mark.parametrize("data", [
    packed(b"{"), packed(b"[]"), packed(b"\xff\xfe\x00"), packed(b"[" * 200000), packed(b'{"asset": NaN}'), packed({}), packed(parts(), None), packed(parts(buffers=[{"byteLength": 65}])),
    *(packed(parts(**{k: v})) for k in ("asset", "scene", "scenes", "nodes", "meshes", "buffers", "accessors", "extensionsUsed", "extensionsRequired") for v in (None, "x", 3.5, [None], {"a": 1})),
    packed(parts(meshes=[{"primitives": 4}])), packed(parts(nodes=[{"children": ["x"]}])), packed(parts(buffers=[{"byteLength": "64"}])), packed(parts(buffers=[{"byteLength": -1}])),
    struct.pack("<4sIIII", b"glTF", 2, 4294967295, 4294967295, 0x4E4F534A), struct.pack("<4sIIII", b"glTF", 2, 20, 4294967295, 0x4E4F534A), struct.pack("<4sII", b"glTF", 2, 0) + b"0" * 9], ids=lambda data: f"{len(data)} bytes")
def test_a_file_that_makes_no_sense_gets_a_sentence_too(tmp_path, data):
    assert WHOLE in why(tmp_path, data)


def test_only_the_head_and_the_list_of_parts_are_read(tmp_path, monkeypatch):
    f = touch(tmp_path / "big.glb", packed(parts(), b"\0" * 5_000_000))
    read, real = [], type(f).open

    def counted(self, *a, **k):
        fh = real(self, *a, **k)
        return type("F", (), {"__enter__": lambda s: s, "__exit__": lambda s, *x: fh.close(), "tell": lambda s: fh.tell(), "read": lambda s, n: read.append(n) or fh.read(n)})()
    monkeypatch.setattr(type(f), "open", counted)
    assert glb_.why_not(f) is None and sum(read) < 2000
    monkeypatch.setattr(glb_, "LIST_MAX", 10)
    assert "too many parts" in glb_.why_not(f)


# --------------------------------------------------------------------------- the entry
def lib(d) -> list[dict]:
    return d.ledger("beta")["library"]


def upload(d, name: str, data: bytes) -> tuple[int, dict]:
    status, body, _ = d.post(UP + name, raw=data, ctype="application/octet-stream")
    return status, body


def model(d, file="crane.glb", data=None, **fields) -> str:
    """One on the shelf, as the page brings it there: its id."""
    status, body = upload(d, file, data or glb())
    assert status == 201, body
    return ok(d, {"op": "ref.add", "file": body["file"]["path"], **fields})["change"]["item"].partition(":")[2]


def test_a_model_is_uploaded_named_and_deleted_with_undo(pdesk):  # noqa: F811
    d = pdesk
    status, body = upload(d, "Crane.GLB", glb())
    assert status == 201 and (body["file"]["kind"], body["file"]["url"], body["file"]["bytes"]) == ("model", None, len(glb()))
    got = ok(d, {"op": "ref.add", "file": body["file"]["path"]})
    assert got["change"]["item"] == "library:r001" and got["names"]["library:r001"] == {"n": None, "name": "Crane", "own": False, "scene": None, "as": "model"}
    (e,) = lib(d)
    assert (e["kind"], e["path"], e["bytes"]) == ("model", "refs/Crane.GLB", len(glb())) and (d.projects / "beta/refs/Crane.GLB").is_file()
    ok(d, {"op": "ref.set", "id": "r001", "name": "The crane", "about": "a yellow crane", "tags": ["harbour"]})
    (row,) = d.get("/api/projects/beta/assets?film=f01")[1]["library"]
    assert (row["name"], row["about"], row["tags"], row["kind"], row["url"], row["file"]["kind"]) == ("The crane", "a yellow crane", ["harbour"], "model", None, "model")
    n = ok(d, {"op": "ref.remove", "id": "r001"})["change"]["n"]
    assert lib(d) == [] and (d.projects / "beta/refs/Crane.GLB").is_file()
    undo(d, n)
    assert [x["name"] for x in lib(d)] == ["The crane"]


def test_a_model_is_wanted_first_and_its_file_comes_later(pdesk):  # noqa: F811
    d = pdesk
    ok(d, {"op": "ref.want", "kind": "model", "about": "the harbour crane"})
    assert d.get("/api/projects/beta")[1]["names"]["library:r001"]["name"] == "The harbour crane"
    touch(d.projects / "beta/refs/_inbox/x.png", b"\x89PNG")
    assert "wants a 3D model file" in refused(d, {"op": "ref.fill", "id": "r001", "file": "refs/_inbox/x.png"})
    touch(d.projects / "beta/refs/_inbox/bad.glb", glb(needs=["KHR_draco_mesh_compression"]))
    assert "bad.glb is compressed" in refused(d, {"op": "ref.fill", "id": "r001", "file": "refs/_inbox/bad.glb"})
    assert (d.projects / "beta/refs/_inbox/bad.glb").is_file() and lib(d)[0].get("path") is None
    ok(d, {"op": "ref.fill", "id": "r001", "file": upload(d, "crane.glb", glb())[1]["file"]["path"]})
    assert lib(d)[0]["path"] == "refs/crane.glb"
    ok(d, {"op": "ref.want", "kind": "image", "about": "a mill"})
    assert "crane2.glb is a 3D model" in refused(d, {"op": "ref.fill", "id": "r002", "file": upload(d, "crane2.glb", glb())[1]["file"]["path"]})


@pytest.mark.parametrize("name, data, says", [("a.glb", b"not one", WHOLE), ("a.glb", glb()[:-9], WHOLE), ("a.glb", glb(outside="a.bin"), OUTSIDE), ("a.gltf", b"{}", "3D models (.glb)")])
def test_a_file_that_cannot_be_used_does_not_stay(pdesk, name, data, says):  # noqa: F811
    status, body = upload(pdesk, name, data)
    assert status == 400 and says in body["error"] and "Traceback" not in body["error"]
    inbox = pdesk.projects / "beta/refs/_inbox"
    assert not inbox.is_dir() or list(inbox.iterdir()) == []


def test_a_model_is_called_by_its_name_then_what_it_is_then_its_file(pdesk):  # noqa: F811
    model(pdesk, "crane.glb")
    model(pdesk, "crane.glb", glb((2, 2, 2)))
    model(pdesk, "tree.glb", glb((3, 2, 2)), name="Oak")
    for _ in range(2):
        ok(pdesk, {"op": "ref.want", "kind": "model", "about": "a tram"})
    names = pdesk.get("/api/projects/beta")[1]["names"]
    assert [names[f"library:r00{n}"]["name"] for n in range(1, 6)] == ["crane", "crane_2", "Oak", "A tram 1", "A tram 2"]


# --------------------------------------------------------------------------- never sent
def test_no_take_and_no_picture_is_given_a_model(desk, capsys):  # noqa: F811
    d, p = desk, str(desk.alpha)
    f = touch(d.alpha / "refs/crane.glb", glb())

    def no(*args, says="is a 3D model") -> None:
        capsys.readouterr()
        assert fp.main([args[0], p, *map(str, args[1:])]) == 1, args
        err = capsys.readouterr().err
        assert says in err and "Traceback" not in err, (args, err)
    assert fp.main(["shot", p, "s01", "add", "sh005", "--range", "0", "5"]) in (0, None) and fp.main(["ref", p, "add", str(f)]) in (0, None)
    rid = d.ledger()["library"][-1]["id"]
    before = d.ledger()
    job = before["scenes"][0]["jobs"][0]["id"]
    no("job", "s01", "ref", job, "add", rid, "--role", "prop")
    no("job", "s01", "set", job, "--video", f)
    no("job", "s01", "add", "j_new", "--shots", "sh005", "--duration", "5", "--clip", f)
    no("take", job, "add", f)
    no("art", "s01", "blockout", "add", f)
    no("cast", "add", "Nell", "--about", "x", "--sheet", f)
    no("cast", "add", "Nell", "--about", "x", "--voice", f)
    no("cast", "set", "Bronson", "--sheet", rid, says="is not a picture that is there")
    no("location", "add", "Dock", "--plate", f)
    for op in ("another", "same-look", "prepare", "check"):
        no("ref", op, rid, says=rid)
    assert {k: v for k, v in d.ledger().items() if k != "log"} == {k: v for k, v in before.items() if k != "log"}


def test_a_role_that_names_a_model_from_before_is_refused_again(desk):  # noqa: F811
    """filled_ref is asked of every reference before a take goes."""
    fp.main(["ref", str(desk.alpha), "add", str(touch(desk.alpha / "refs/crane.glb", glb()))])
    data = desk.ledger()
    with pytest.raises(fp.UserError, match="no take is sent one"):
        fp.filled_ref(data, data["library"][-1]["id"])


def test_a_model_is_not_served_and_not_read_by_gemini(pdesk):  # noqa: F811
    d = pdesk
    rid = model(d)
    assert d.get("/media/beta/refs/crane.glb")[0] == 404
    status, body, _ = d.post("/api/projects/beta/review/prepare", {"item": f"library:{rid}"}, headers={"Sec-Fetch-Site": "same-origin"})
    assert status >= 400 and "url" not in body
    assert d.get("/api/projects/beta/assets?film=f01")[1]["make_all"]["make"] == []


def test_a_wanted_model_holds_up_no_shot_and_is_not_among_the_pictures_to_make(pdesk):  # noqa: F811
    d = pdesk
    sid = d.ledger("beta")["scenes"][0]["id"]
    for kind in ("model", "video"):
        ok(d, {"op": "ref.want", "kind": kind, "about": f"a {kind}", "scenes": [sid]})
    got = d.get("/api/projects/beta/assets?film=f01")[1]
    left = [x["item"] for x in got["make_all"]["left"]]
    assert "library:r002" in left and "library:r001" not in left
    needs = json.dumps(got["readiness"])
    assert "wanted:r001" not in needs


# --------------------------------------------------------------------------- the pages
def shelf(d) -> None:
    """r001 a model with its file, r002 one that is wanted, r003 a picture."""
    model(d, name="The crane")
    ok(d, {"op": "ref.want", "kind": "model", "about": "an old tram"})
    touch(d.projects / "beta/refs/ana.png", b"\x89PNG")
    ok(d, {"op": "ref.add", "file": "refs/ana.png", "name": "Ana"})


def test_the_world_page_counts_no_model_among_the_pictures(pdesk):  # noqa: F811
    shelf(pdesk)
    has = pdesk.get("/api/projects/beta")[1]["assets"]
    assert sum(has["pictures"].values()) == 1 and sum(has["library"].values()) == 3
    assert 'count(n(a.pictures), "picture")' in (server.HERE / "static/js/views/world.js").read_text(encoding="utf-8")


@NODE
def test_the_assets_page_shows_a_model_by_its_name_and_never_as_a_picture(pdesk, page):  # noqa: F811
    d = pdesk
    shelf(d)
    got = page(SET + """
      await view.mount(el, at('pictures'));
      const rows = el.querySelectorAll('.as-row').map(text);
      const cells = el.querySelectorAll('.as-cell').map(text);
      await view.update({ ...at('library:r001'), arrival: 2 });
      await settle();
      const one = { said: text(el), marked: el.all.filter((x) => x.getAttribute('aria-current') === 'true').map(text), media: el.all.filter((x) => ['IMG', 'VIDEO', 'AUDIO'].includes(x.tagName)).length,
        labels: el.querySelectorAll('.props-l').map(text), foot: foot(), more: more(), attach: find(el, 'Attach').disabled };
      put('f:library:r001:name', 'Harbour crane');
      find(bar, 'Update 3D Model').click();
      await settle();
      const saved = sent.splice(0);
      find(bar, 'Delete 3D Model').click();
      await settle();
      const gone = sent.splice(0);
      await view.update({ ...at('library:r002'), arrival: 3 });
      await settle();
      out({ rows, cells, one, saved, gone, wanted: [text(el), find(el, 'Attach').disabled] });
    """, answers(d))
    assert "The crane" in got["rows"] and "An old tram" in got["rows"] and "All pictures (1)" in got["rows"] and got["cells"] == ["Ana"]
    one = got["one"]
    assert one["marked"] == ["The crane"] and one["media"] == 0 and one["labels"] == ["Name", "About", "Tags"] and one["attach"] is True
    assert f"3D modelcrane.glb, {len(glb())} B" in one["said"] and "It is used on the 3D Blockout page." in one["said"]
    assert [w for w, _ in one["foot"]] == ["Update 3D Model", "Cancel", "Add New 3D Model", "Delete 3D Model", "Ask AI"]
    assert not [w for w, _ in one["more"] if "Generate" in w or "Check" in w or "Describe" in w]
    assert got["saved"] == [{"op": "ref.set", "id": "r001", "name": "Harbour crane"}] and got["gone"] == [{"op": "ref.remove", "id": "r001"}]
    assert "No file yet. Drop its .glb file here." in got["wanted"][0] and got["wanted"][1] is False


@NODE
def test_a_models_file_that_is_gone_is_said_and_one_dropped_in_goes_to_the_library(pdesk, page):  # noqa: F811
    d = pdesk
    model(d)
    (d.projects / "beta/refs/crane.glb").unlink()
    assert upload(d, "tree.glb", glb())[0] == 201
    got = page(SET + """
      await view.mount(el, at('library:r001'));
      const gone = text(el);
      await view.update({ ...at('files'), arrival: 2 });
      await settle();
      const card = el.querySelector('.lib-inbox-card');
      const said = text(card);
      card.querySelector('.thumb').click();
      const toast = text(document.getElementById('toasts'));
      find(card, 'Add to Library').click();
      out({ gone, said, toast, inputs: el.all.filter((x) => x.tagName === 'INPUT').map((x) => x.accept || x.getAttribute('accept') || ''), dialog: text(dialog()) });
    """, answers(d))
    assert "Its file is not there any more." in got["gone"] and "3D model" in got["said"] and "view only" not in got["said"] and "model ·" in got["said"]
    assert "looked at on the 3D Blockout page" in got["toast"] and any(".glb" in x for x in got["inputs"]) and "Whom" not in got["dialog"]


@NODE
def test_a_model_from_this_pc_goes_to_its_own_page(pdesk, page):  # noqa: F811
    d = pdesk
    got = page(SET + """
      const input = [];
      const real = document.createElement;
      document.createElement = (tag) => { const x = real.call(document, tag); if (tag === 'input') input.push(x); return x; };
      await view.mount(el, at('pictures'));
      globalThis.XMLHttpRequest = class { constructor() { this.upload = {}; } open(m, url) { this.url = url; } setRequestHeader() {}
        send() { this.status = 201; this.response = { file: { path: 'refs/_inbox/crane.glb' } }; this.onload(); } };
      serve([['/set', (body) => { sent.push(body); return { ok: true, lines: [], names: DATA.project.names, change: { item: 'library:r007', n: 7, fields: [] }, affected: [] }; }]]);
      find(el, '3D model').click();
      const pick = input[input.length - 1];
      pick.files = [{ name: 'crane.glb', size: 3 }];
      pick.fire('change');
      await settle(); await settle();
      out({ accept: pick.accept || pick.getAttribute('accept'), sent, went });
    """, answers(d))
    assert got == {"accept": ".glb", "sent": [{"op": "ref.add", "file": "refs/_inbox/crane.glb"}], "went": ["#/p/beta/f/f01/assets/library%3Ar007"]}


@NODE
def test_the_lists_a_take_is_given_files_from_leave_models_out(desk, beta, page):  # noqa: F811
    """The two places on the pages where a hand picks what a take sends, with a model that is tagged as a picture would be."""
    got = page(SHOOT + """
      const file = (path, kind) => ({ path, exists: true, kind, url: path });
      DATA.model.library.push({ id: 'r901', kind: 'image', path: 'a.png', tags: ['character'], file: file('a.png', 'image') }, { id: 'r902', kind: 'model', path: 'crane.glb', tags: ['character'], file: file('crane.glb', 'model') });
      Object.assign(DATA.project.names, { 'library:r901': { name: 'Ana' }, 'library:r902': { name: 'The crane' } });
      job('j_b').target = 'seedance';
      Object.assign(globalThis, { innerWidth: 1200, innerHeight: 800 });
      await open('j_b');
      link(el, 'Attach').click();
      const dialogs = () => document.querySelectorAll('.modal');
      const cards = dialogs().at(-1).querySelectorAll('.sent-pick').map(text);
      const { openJobForm } = await import('./js/forms.js');
      openJobForm({ project: 'beta', data: DATA.project, refreshAll: async () => {}, setFocus() {} }, 'j_b');
      await settle();
      link(dialogs().at(-1), 'Choose a picture...').click();
      out({ cards, lines: text(document.body) });
    """, takes(desk))
    assert "Ana" in " ".join(got["cards"]) and "The crane" not in " ".join(got["cards"])
    assert "Ana" in got["lines"] and "The crane" not in got["lines"]
