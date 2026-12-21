"""build_site: the director's review site for one pre-vis or blockout version, a static folder opened in a browser.

  python scripts/film_production/review_site/build_site.py <version folder> [--out <folder>/review]
      [--kind previs|blockout] [--version N] [--project P --sid S] [--plan plan.md | previs folder | shots.json]

Writes <out>/index.html, app.js and style.css (copied from site/ beside this file) and data.json, which is also inlined
in index.html so the page works from file:// as well as from serve.py. Videos and pictures are referenced by relative
path to the version folder, never copied. Stdlib only: it runs in Blender's Python (blockout_lib.deliver and
previs_lib.deliver call build_and_report) and in the repo's Python. The output is deterministic (no timestamps), so a
rebuild from unchanged inputs writes identical files. The site is regenerated with the version and never hand-edited.

The version folder:
  blockout  one --out folder per scene holding every version: guide_vNNN.mp4 (with characters, the clock),
            guide_env_vNNN.mp4 (without characters), guide_labeled_vNNN.mp4 (burn-in + song), cutlist_vNNN.json,
            audit_vNNN.json, handoff_vNNN.md, stills_vNNN/, contact_vNNN.png. --version picks one (default: the newest
            guide); review/ holds that version's site.
  previs    one folder per version (projects/<p>/previs/<sid>/vNNN/): animatic_v001.mp4, animatic_burnin_v001.mp4,
            shots.json, audit.json, shotlist.md, BUILD_NOTES.md, stills/, thumbs/, contact_sheet_v001.png,
            floor_plan_v001.png, ab/, and match_frame.png + match_frame.json when the set was built from a location
            still. The version label is the folder's name.

Notes are the director's and no rebuild ever writes them. They live in one file per version BESIDE what the ledger
registers, never inside it (notes_path): blockout <folder>/notes_vNNN.json (the ledger hashes guide_vNNN.mp4 only);
previs <folder>/../notes_<folder name>.json (the ledger hashes the whole version folder, so a file added inside it after
registering breaks `fp verify`). Notes document (schema review_notes/v1, written by serve.py or exported by the page):
  {schema, kind, version, project, sid, notes: [{id, t, frame, shot, layer, text, thumb (JPEG data URL or null), by,
   created, updated, sent: {date, v, line} | null}], beats: {"<n>": {reads, frame, t, layer, date}}}

data.json (schema review_site/v1):
  schema, kind, version (label), title, project, sid (null when the runner did not pass them)
  base         the site folder -> the version folder, e.g. "../"; every path below is relative to the version folder
  fps, width, height, frames (count; frame f shows time (f - 1) / fps), seconds
  clips        {guide, env, audio, labeled, env_reason, audio_reason}: guide = with characters (the blockout guide or the
               pre-vis animatic; the page's clock); env = without characters, or null; audio = the clip whose sound
               plays (labeled / burn-in), or null; a *_reason says why one is null
  shots        [{id, start, end (frames, inclusive), start_s, end_s, size, lens, move, intent, cut, beats: [n]}]
  beats        [{n, text, shot, added}] from --plan (blockout) or the version's shots.json (pre-vis)
  events       [{t, frame, text}] the keyed events the blockout audit measured
  docs         [{name, title, html}] hand-off sheet / shot list / build notes, rendered; seek links carry data-t (s),
               data-frame or data-shot
  audit        {name, problems, warnings, html}
  stills       [{src, label, frame, group}]
  images       [{src, label}]
  match        {src, stamp, image} the pre-vis match frame (the location still beside the grey set from the still's
               camera; stamp = its scale-anchor and camera line, image = the still's path), or null without one
  versions     sibling versions to compare: [{label, guide, env, fps, frames, seconds, shots}]
  notes_file   the notes file, relative to the version folder
  notes_key    the browser-storage key used when the page is opened from file://
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE / "site"
FP_DIR = HERE.parent
SCHEMA = "review_site/v1"
NOTES_SCHEMA = "review_notes/v1"
SITE_FILES = ("app.js", "style.css")
GUIDE = re.compile(r"guide_(v\d{3,})\.mp4", re.I)
STILL_FRAME = re.compile(r"_f(\d{1,6})$")
SHOT_ID = re.compile(r"sh\d{3,}[a-z]?")
LINK = re.compile(r"(?P<tc>\b\d{2}:\d{2}\.\d{3}\b)|(?P<fr>\bframes? (?P<fn>\d{1,6}))|(?P<f>\bf(?P<fn2>\d{1,6})\b)"
                  r"|(?P<sh>\bsh\d{3,}[a-z]?\b)")


class SiteError(Exception):
    """The folder is not a version this site can be built from; the message names the file and the fix."""


# --------------------------------------------------------------------------- small helpers
def _json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SiteError(f"cannot read {path}: {exc}") from exc


def _rel(path: Path, folder: Path) -> str:
    return os.path.relpath(path, folder).replace("\\", "/")


def match_frame(folder: Path) -> dict | None:
    """The pre-vis match frame (blender-previs, set.json `reference`): match_frame.png, with the stamp line and the
    still's path from match_frame.json beside it. Without a stamp the line is rebuilt from its anchor and camera. A
    json that is missing, unparseable or the wrong shape never fails the site: what cannot be read is left out, down
    to the no-json stamp."""
    png, js = folder / "match_frame.png", folder / "match_frame.json"
    if not png.is_file():
        return None
    try:
        mf = json.loads(js.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        mf = {}
    mf = mf if isinstance(mf, dict) else {}
    a, c = (mf.get(k) if isinstance(mf.get(k), dict) else {} for k in ("anchor", "camera"))
    stamp = mf.get("stamp") if isinstance(mf.get("stamp"), str) else ""
    if not stamp.strip():
        parts = [f"scale: {a.get('box')} {a.get('axis', 'z')} = {a.get('metres')} m" if a else "",
                 f"camera loc {c.get('loc')} aim {c.get('aim')} {c.get('lens')} mm" if c else ""]
        stamp = " | ".join(p for p in parts if p) or f"no readable {js.name} beside the sheet"
    image = mf.get("image")
    return {"src": _rel(png, folder), "stamp": stamp, "image": image if isinstance(image, str) else None}


def norm_label(v) -> str:
    m = re.fullmatch(r"[vV]?(\d+)", str(v).strip())
    if not m or int(m.group(1)) < 1:
        raise SiteError(f"bad version '{v}': use N, vN or vNNN")
    return f"v{int(m.group(1)):03d}"


def tc(t: float) -> str:
    ms = int(round(max(t, 0.0) * 1000))
    return f"{ms // 60000:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def probe_has_audio(path: Path) -> bool | None:
    """True/False from ffprobe, None when ffprobe is not on PATH or cannot read the file."""
    exe = shutil.which("ffprobe")
    if not exe or not path.is_file():
        return None
    try:
        r = subprocess.run([exe, "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(path)],
                           capture_output=True, text=True, timeout=30, check=True)
        return any(s.get("codec_type") == "audio" for s in json.loads(r.stdout).get("streams", []))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def detect_kind(folder: Path) -> str:
    if any(GUIDE.fullmatch(p.name) for p in folder.glob("guide_v*.mp4")):
        return "blockout"
    if (folder / "shots.json").is_file():
        return "previs"
    raise SiteError(f"{folder} holds neither a blockout guide (guide_vNNN.mp4) nor a pre-vis (shots.json)")


def blockout_labels(folder: Path) -> list[str]:
    return sorted(m.group(1).lower() for p in folder.glob("guide_v*.mp4") if (m := GUIDE.fullmatch(p.name)))


def notes_path(folder: Path, kind: str, label: str) -> Path:
    """The version's notes file: beside what the ledger registers, never inside it (see the module docstring)."""
    folder = Path(folder).resolve()
    if kind == "blockout":
        return folder / f"notes_{label}.json"
    return folder.parent / f"notes_{folder.name}.json"


def _lens(v) -> str:
    if isinstance(v, (list, tuple)) and v:
        a, b = float(v[0]), float(v[-1])
        return f"{a:g} mm" if abs(a - b) < 1e-6 else f"{a:g}-{b:g} mm"
    return f"{float(v):g} mm" if isinstance(v, (int, float)) else (str(v) if v else "")


# --------------------------------------------------------------------------- markdown -> HTML with seek links
def linkify(escaped: str, ids: set[str], fps: float) -> str:
    """Seek links in already-escaped text: MM:SS.mmm timecodes, 'frame(s) N', 'fN', and known shot ids."""
    def sub(m):
        txt = m.group(0)
        if m.group("tc"):
            mm, ss = txt.split(":")
            return f'<a class="seek" href="#" data-t="{int(mm) * 60 + float(ss):.3f}">{txt}</a>'
        if m.group("fr") or m.group("f"):
            f = int(m.group("fn") or m.group("fn2"))
            return f'<a class="seek" href="#" data-frame="{f}">{txt}</a>' if f >= 1 else txt
        if txt in ids:
            return f'<a class="seek" href="#" data-shot="{txt}">{txt}</a>'
        return txt
    return LINK.sub(sub, escaped)


def _inline(text: str, ids: set[str], fps: float) -> str:
    out = []
    for part in re.split(r"(`[^`]+`)", text):
        if len(part) > 1 and part.startswith("`") and part.endswith("`"):
            out.append(f"<code>{html.escape(part[1:-1], quote=False)}</code>")
        else:
            esc = html.escape(part, quote=False)
            esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
            out.append(linkify(esc, ids, fps))
    return "".join(out)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def md_html(text: str, ids: set[str], fps: float) -> str:
    """The markdown the pipeline writes (headings, tables, lists, fences, paragraphs) as HTML. A table row whose first
    cell is a shot id seeks to that shot; one under a Frames/Frame column seeks to its first frame."""
    lines, out, i = text.splitlines(), [], 0
    para: list[str] = []

    def flush():
        if para:
            out.append(f"<p>{_inline(' '.join(para), ids, fps)}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```"):
            flush()
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                j += 1
            out.append("<pre>" + html.escape("\n".join(lines[i + 1:j]), quote=False) + "</pre>")
            i = j + 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            flush()
            n = min(len(m.group(1)) + 1, 6)
            out.append(f"<h{n}>{_inline(m.group(2), ids, fps)}</h{n}>")
            i += 1
            continue
        if s.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            head = rows[0]
            body = rows[1:]
            if body and all(re.fullmatch(r":?-{2,}:?", c) for c in body[0] if c):
                body = body[1:]
            first = head[0].lower() if head else ""
            t = ["<table><thead><tr>" + "".join(f"<th>{_inline(c, ids, fps)}</th>" for c in head) + "</tr></thead><tbody>"]
            for r in body:
                attr = ""
                if r and r[0] in ids:
                    attr = f' class="seekrow" data-shot="{r[0]}" tabindex="0"'
                elif r and first.startswith("frame") and (fm := re.match(r"^(\d{1,6})", r[0])):
                    attr = f' class="seekrow" data-frame="{int(fm.group(1))}" tabindex="0"'
                t.append(f"<tr{attr}>" + "".join(f"<td>{_inline(c, ids, fps)}</td>" for c in r) + "</tr>")
            out.append("".join(t) + "</tbody></table>")
            continue
        lm = re.match(r"^(\s*)([-*]|\d+[.)])\s+(.*)$", line)
        if lm:
            flush()
            ordered = lm.group(2)[0].isdigit()
            items = []
            while i < len(lines):
                lm = re.match(r"^(\s*)([-*]|\d+[.)])\s+(.*)$", lines[i])
                if lm and lm.group(2)[0].isdigit() == ordered:
                    items.append(lm.group(3))
                elif items and lines[i].strip() and lines[i].startswith(("  ", "\t")):
                    items[-1] += " " + lines[i].strip()
                else:
                    break
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(x, ids, fps)}</li>" for x in items) + f"</{tag}>")
            continue
        if not s:
            flush()
        else:
            para.append(s)
        i += 1
    flush()
    return "\n".join(out)


# --------------------------------------------------------------------------- audit -> HTML
def _tree(obj, ids: set[str], fps: float, key: str | None = None, depth: int = 0) -> str:
    """A measurement subtree as nested lists; frame / first_on_screen values seek to that frame, t to that second,
    shot-id keys and values to that shot."""
    if isinstance(obj, dict):
        if not obj:
            return "<span class='muted'>(none)</span>"
        items = []
        for k, v in obj.items():
            kk = html.escape(str(k), quote=False)
            if str(k) in ids:
                kk = f'<a class="seek" href="#" data-shot="{k}">{kk}</a>'
            items.append(f"<li><span class='k'>{kk}</span> {_tree(v, ids, fps, str(k), depth + 1)}</li>")
        return "<ul class='tree'>" + "".join(items) + "</ul>"
    if isinstance(obj, list):
        if not obj:
            return "<span class='muted'>[]</span>"
        if all(not isinstance(x, (dict, list)) for x in obj):
            return html.escape(", ".join(str(x) for x in obj), quote=False)
        return "<ol class='tree'>" + "".join(f"<li>{_tree(x, ids, fps, key, depth + 1)}</li>" for x in obj) + "</ol>"
    if isinstance(obj, bool) or obj is None:
        return html.escape(str(obj), quote=False)
    if isinstance(obj, (int, float)) and key in ("frame", "first_on_screen") and obj >= 1:
        return f'<a class="seek" href="#" data-frame="{int(obj)}">{obj}</a>'
    if isinstance(obj, (int, float)) and key == "t":
        return f'<a class="seek" href="#" data-t="{float(obj):.3f}">{tc(float(obj))}</a>'
    if isinstance(obj, str) and obj in ids:
        return f'<a class="seek" href="#" data-shot="{obj}">{obj}</a>'
    return linkify(html.escape(str(obj), quote=False), ids, fps)


def _table(head: list[str], rows: list[tuple[str, list[str]]]) -> str:
    t = ["<table><thead><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>"]
    for attr, cells in rows:
        t.append(f"<tr{attr}>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    return "".join(t) + "</tbody></table>"


def audit_html(audit: dict, kind: str, ids: set[str], fps: float) -> tuple[list[str], list[str], str]:
    problems = [str(p) for p in audit.get("problems") or []]
    warnings = [str(w) for w in audit.get("warnings") or []]
    if audit.get("engine_warning"):
        warnings.append(f"engine: {audit['engine_warning']}")
    if audit.get("forced"):
        warnings.insert(0, "rendered with --force past the problems listed")
    esc = lambda s: linkify(html.escape(s, quote=False), ids, fps)  # noqa: E731
    h = ["<h3>Problems</h3>"]
    h.append("<ul class='problems'>" + "".join(f"<li>{esc(p)}</li>" for p in problems) + "</ul>" if problems
             else "<p class='ok'>None. The audit passed.</p>")
    h.append("<h3>Warnings</h3>")
    h.append("<ul class='warnings'>" + "".join(f"<li>{esc(w)}</li>" for w in warnings) + "</ul>" if warnings
             else "<p class='muted'>None.</p>")
    if kind == "previs":
        rows = []
        for r in audit.get("rows") or []:
            sid = str(r.get("id"))
            subj = "; ".join(f"{html.escape(n)}: {'in' if s.get('eye_in') else 'OUT'}, {'seen' if s.get('eye_visible') else 'HIDDEN'}"
                             + (f", blocked by {html.escape('/'.join(s['blockers']))}" if s.get("blockers") else "")
                             for n, s in (r.get("subjects") or {}).items())
            rows.append((f' class="seekrow" data-shot="{html.escape(sid)}" tabindex="0"',
                         [html.escape(sid), _lens(r.get("lens")), f"{html.escape(str(r.get('height')))} {float(r.get('cam_z', 0)):.2f} m",
                          f"{float(r.get('pitch', 0)):+.1f} deg",
                          f"{html.escape(str(r.get('size_intended')))}/{html.escape(str(r.get('size_measured')))}", subj]))
        if rows:
            h.append("<h3>Per shot</h3>" + _table(["Shot", "Lens", "Camera", "Pitch", "Size planned/measured", "Subjects"], rows))
    else:
        checks = audit.get("checks") or {}
        cuts = (checks.get("cuts") or {}).get("shots") or []
        rows = []
        for c in cuts:
            sid = str(c.get("camera", "")).replace("CAM_", "")
            fr = c.get("frames") or [None, None]
            rows.append((f' class="seekrow" data-shot="{html.escape(sid)}" tabindex="0"' if sid in ids else "",
                         [html.escape(sid), f"{fr[0]}-{fr[1]}", f"{tc(c.get('start_s', 0))}-{tc(c.get('end_s', 0))}",
                          _lens(c.get("lens_mm")), f"{c.get('max_step_m', '')}"]))
        if rows:
            h.append("<h3>Cuts</h3>" + _table(["Shot", "Frames", "Time", "Lens", "Max camera step (m)"], rows))
        measure = checks.get("measure") or {}
        ev = []
        for e in measure.get("events") or []:
            t = float(e.get("t", 0))
            seen = e.get("on_screen_frames")
            ev.append((f' class="seekrow" data-t="{t:.3f}" tabindex="0"',
                       [tc(t), f"f{int(round(t * fps)) + 1}", esc(str(e.get("text", ""))), html.escape(str(seen)) if seen else ""]))
        if ev:
            h.append("<h3>Events measured</h3>" + _table(["Time", "Frame", "Event", "On screen"], ev))
        rest = {k: v for k, v in measure.items() if k != "events"}
        if rest:
            h.append("<h3>Measurements</h3>")
            for k, v in rest.items():
                h.append(f"<details><summary>{html.escape(k)}</summary>{_tree(v, ids, fps)}</details>")
        other = {k: v for k, v in checks.items() if k not in ("measure", "cuts") and v not in ([], {}, None)}
        if other:
            h.append("<h3>Other checks</h3>")
            for k, v in other.items():
                h.append(f"<details><summary>{html.escape(k)}</summary>{_tree(v, ids, fps)}</details>")
    return problems, warnings, "\n".join(h)


# --------------------------------------------------------------------------- the plan's beats
def plan_beats(plan) -> tuple[list[dict], dict[str, dict]]:
    """(beats, per-shot plan cells) from a plan .md (cinematic-director contract, parsed by beats_check), a pre-vis
    version folder or its shots.json. ([], {}) when plan is None."""
    if not plan:
        return [], {}
    p = Path(plan)
    if p.is_dir():
        p = p / "shots.json"
    if not p.is_file():
        raise SiteError(f"plan not found: {p}")
    beats, meta = [], {}
    if p.suffix.lower() == ".json":
        for s in _json(p).get("shots", []):
            nums = [int(b) for b in s.get("beats") or []]
            texts = list(s.get("beat_text") or [])
            for n, txt in zip(nums, texts + [""] * (len(nums) - len(texts))):
                beats.append({"n": n, "text": txt, "shot": s.get("id")})
            meta[s.get("id")] = {"size": s.get("size_measured") or s.get("size"), "lens": _lens(s.get("lens")),
                                 "move": s.get("move"), "intent": s.get("intent"), "cut": s.get("cut"), "beats": nums}
    else:
        if str(FP_DIR) not in sys.path:
            sys.path.insert(0, str(FP_DIR))
        import beats_check  # the plan contract's own parser (stdlib only)

        parsed = beats_check.load_plan(p.read_text(encoding="utf-8-sig"))
        shot_of = {}
        for row in parsed.shots:
            nums = beats_check.parse_beat_spec(row.get("beats", "")) or []
            for n in nums:
                shot_of.setdefault(n, row["id"])
            meta[row["id"]] = {"size": row.get("size"), "lens": _lens(row.get("lens")) if re.fullmatch(r"\d+(\.\d+)?", row.get("lens", "")) else row.get("lens"),
                               "move": row.get("move"), "intent": row.get("intent"), "cut": row.get("cut"), "beats": nums}
        beats = [{"n": n, "text": t, "shot": shot_of.get(n)} for n, t in parsed.beats]
    for b in beats:
        b["added"] = "[added]" in b["text"].lower()
        b["text"] = re.sub(r"\s*\[added\]\s*", " ", b["text"], flags=re.I).strip()
        # the scene's conceit tag (beats_check: `[<key>: the move]`), shown beside the beat with its own tick
        tags = [(k, t.strip()) for k, t in re.findall(r"\[\s*([A-Za-z][\w-]*)\s*:\s*([^\]]*)\]", b["text"]) if k.lower() != "added"]
        b["conceit"] = "; ".join(t for _, t in tags) if tags else None
        b["conceit_key"] = tags[0][0] if tags else None
        if tags:
            b["text"] = re.sub(r"\s*\[\s*(?!added)[A-Za-z][\w-]*\s*:[^\]]*\]", "", b["text"]).strip()
    return beats, meta


# --------------------------------------------------------------------------- per kind
def _blockout_shots(cut: dict) -> list[dict]:
    return [{"id": s["id"], "start": int(s["frames"][0]), "end": int(s["frames"][1]), "start_s": float(s["start_s"]),
             "end_s": float(s["end_s"]), "lens": _lens(s.get("lens_mm"))} for s in cut.get("shots", [])]


def _previs_shots(shots_json: dict) -> list[dict]:
    return [{"id": s["id"], "start": int(s["edit_in"]), "end": int(s["edit_out"]), "start_s": float(s["start_s"]),
             "end_s": float(s["end_s"]), "size": s.get("size_measured") or s.get("size"), "lens": _lens(s.get("lens")),
             "move": s.get("move"), "intent": s.get("intent"), "cut": s.get("cut"),
             "beats": [int(b) for b in s.get("beats") or []]} for s in shots_json.get("shots", [])]


def _animatic(folder: Path) -> tuple[Path | None, Path | None]:
    clean = sorted(p for p in folder.glob("animatic_v*.mp4") if not p.name.startswith("animatic_burnin"))
    burn = sorted(folder.glob("animatic_burnin_v*.mp4"))
    return (clean[-1] if clean else None), (burn[-1] if burn else None)


def _animatic_env(folder: Path) -> Path | None:
    """The pre-vis characters-off animatic (previs_lib env pass: the same stills with the figures hidden), or None for
    a version rendered before the pass existed."""
    env = sorted(folder.glob("animatic_env_v*.mp4"))
    return env[-1] if env else None


def siblings(folder: Path, kind: str, label: str) -> list[dict]:
    """The other versions to compare against: other guides in a blockout folder, other version folders beside a
    pre-vis folder. Paths are relative to this version folder."""
    folder = Path(folder).resolve()
    out = []
    if kind == "blockout":
        for lab in blockout_labels(folder):
            cut_p = folder / f"cutlist_{lab}.json"
            if lab == label or not cut_p.is_file():
                continue
            cut = _json(cut_p)
            fps = float(cut.get("fps", 24))
            frames = int(cut["frames"][1]) - int(cut["frames"][0]) + 1
            env = folder / f"guide_env_{lab}.mp4"
            out.append({"label": lab, "guide": f"guide_{lab}.mp4", "env": env.name if env.is_file() else None, "fps": fps,
                        "frames": frames, "seconds": frames / fps, "shots": _blockout_shots(cut)})
    else:
        for d in sorted(p for p in folder.parent.iterdir() if p.is_dir() and p != folder):
            clean, _ = _animatic(d)
            if not (d / "shots.json").is_file() or clean is None:
                continue
            sj = _json(d / "shots.json")
            fps = float(sj.get("fps", 24))
            shots = _previs_shots(sj)
            frames = shots[-1]["end"] if shots else int(round(float(sj.get("total_s", 0)) * fps))
            env = _animatic_env(d)
            out.append({"label": d.name, "guide": _rel(clean, folder), "env": _rel(env, folder) if env else None,
                        "fps": fps, "frames": frames,
                        "seconds": frames / fps, "shots": shots})
    return out


def docs(folder: Path, kind: str, label: str, ids: set[str], fps: float) -> list[dict]:
    names = ([(f"handoff_{label}.md", "Hand-off sheet")] if kind == "blockout"
             else [("shotlist.md", "Shot list"), ("BUILD_NOTES.md", "Build notes")])
    return [{"name": n, "title": t, "html": md_html((folder / n).read_text(encoding="utf-8-sig"), ids, fps)}
            for n, t in names if (folder / n).is_file()]


def collect(folder: Path, kind: str, label: str | None, plan=None) -> dict:
    folder = Path(folder).resolve()
    if kind == "blockout":
        labels = blockout_labels(folder)
        if not labels:
            raise SiteError(f"{folder}: no guide_vNNN.mp4 (a refused run delivers no guide)")
        label = norm_label(label) if label else labels[-1]
        guide = folder / f"guide_{label}.mp4"
        if not guide.is_file():
            raise SiteError(f"{folder}: no guide_{label}.mp4 (versions here: {', '.join(labels)})")
        cut_p = folder / f"cutlist_{label}.json"
        if not cut_p.is_file():
            raise SiteError(f"{folder}: no cutlist_{label}.json beside the guide")
        cut = _json(cut_p)
        fps = float(cut.get("fps", 24))
        width, height = (int(x) for x in cut.get("resolution", (1280, 720)))
        frames = int(cut["frames"][1]) - int(cut["frames"][0]) + 1
        shots = _blockout_shots(cut)
        env = folder / f"guide_env_{label}.mp4"
        labeled = folder / f"guide_labeled_{label}.mp4"
        has_audio = probe_has_audio(labeled) if labeled.is_file() else False
        clips = {"guide": guide.name, "labeled": labeled.name if labeled.is_file() else None,
                 "env": env.name if env.is_file() else None,
                 "env_reason": None if env.is_file() else "this version has no characters-off clip (it was rendered with --no-env-pass)",
                 "audio": labeled.name if labeled.is_file() and has_audio is not False else None,
                 "audio_reason": None if labeled.is_file() and has_audio is not False else "this version has no song (rendered without --song)"}
        audit_p = folder / f"audit_{label}.json"
        stills_dir = folder / f"stills_{label}"
        stills = []
        for p in sorted(stills_dir.glob("*.png")) if stills_dir.is_dir() else []:
            m = STILL_FRAME.search(p.stem)
            if not m:
                continue
            f = int(m.group(1))
            name = p.stem[: m.start()]
            group = "events" if name.startswith("event") else "shots"
            stills.append({"src": _rel(p, folder), "label": f"{name.replace('_', ' ')} · f{f} · {tc((f - 1) / fps)}",
                           "frame": f, "group": group})
        stills.sort(key=lambda s: (s["group"] != "shots", s["frame"]))
        images = [{"src": f"contact_{label}.png", "label": "Contact sheet"}] if (folder / f"contact_{label}.png").is_file() else []
        match = None
        beats, meta = plan_beats(plan)
        for s in shots:
            for k, v in (meta.get(s["id"]) or {}).items():
                if v not in (None, "", []) and not (k == "lens" and s.get("lens")):
                    s[k] = v
    else:
        sj_p = folder / "shots.json"
        if not sj_p.is_file():
            raise SiteError(f"{folder}: no shots.json (not a pre-vis version folder)")
        sj = _json(sj_p)
        fps = float(sj.get("fps", 24))
        width, height = (int(x) for x in sj.get("res", (1280, 720)))
        shots = _previs_shots(sj)
        frames = shots[-1]["end"] if shots else int(round(float(sj.get("total_s", 0)) * fps))
        clean, burn = _animatic(folder)
        if clean is None:
            raise SiteError(f"{folder}: no animatic_vNNN.mp4 (the audit refused the animatic; nothing to review yet)")
        label = folder.name if re.fullmatch(r"v\d+", folder.name, re.I) else (norm_label(label) if label else folder.name)
        has_audio = probe_has_audio(burn) if burn else False
        env = _animatic_env(folder)
        clips = {"guide": clean.name, "labeled": burn.name if burn else None, "env": env.name if env else None,
                 "env_reason": None if env else "this pre-vis version predates the characters-off pass (no animatic_env)",
                 "audio": burn.name if burn and has_audio is not False else None,
                 "audio_reason": None if burn and has_audio is not False else "this pre-vis has no song (run without --song)"}
        audit_p = folder / "audit.json"
        stills = []
        by_id = {s["id"]: s for s in shots}
        for p in sorted((folder / "thumbs").glob("*.png")) if (folder / "thumbs").is_dir() else []:
            sid = re.sub(r"_v\d+$", "", p.stem)
            if sid in by_id:
                s = by_id[sid]
                stills.append({"src": _rel(p, folder), "label": f"{sid} · f{s['start']}-{s['end']} · {tc(s['start_s'])}",
                               "frame": s["start"], "group": "shots"})
        images = []
        for pat, lab in (("contact_sheet_v*.png", "Contact sheet"), ("floor_plan_v*.png", "Floor plan")):
            images += [{"src": _rel(p, folder), "label": lab} for p in sorted(folder.glob(pat))]
        # a scene in several places: one floor plan and one match frame per location beside the main pair
        # (previs/<sid>/previs_vNNN.py writes floor_plan_<location>_vNNN.png and match_frame_<location>.png)
        for p in sorted(folder.glob("floor_plan_*_v*.png")):
            images.append({"src": _rel(p, folder), "label": f"Floor plan {p.stem[len('floor_plan_'):].rsplit('_v', 1)[0]}"})
        for p in sorted(folder.glob("match_frame_*.png")):
            images.append({"src": _rel(p, folder), "label": f"Match frame {p.stem[len('match_frame_'):]}"})
        for p in sorted((folder / "ab").glob("*_ab_v*.png")) if (folder / "ab").is_dir() else []:
            images.append({"src": _rel(p, folder), "label": f"Lens A/B {p.stem.split('_ab_')[0]}"})
        match = match_frame(folder)
        beats, _ = plan_beats(sj_p)
    ids = {s["id"] for s in shots}
    audit = _json(audit_p) if audit_p.is_file() else {"problems": [f"no {audit_p.name} in the version folder"]}
    problems, warnings, ahtml = audit_html(audit, kind, ids, fps)
    events = []
    for e in ((audit.get("checks") or {}).get("measure") or {}).get("events") or []:
        t = float(e.get("t", 0))
        events.append({"t": t, "frame": int(round(t * fps)) + 1, "text": str(e.get("text", ""))})
    return {"kind": kind, "version": label, "fps": fps, "width": width, "height": height, "frames": frames,
            "seconds": frames / fps, "clips": clips, "shots": shots, "beats": beats, "events": events,
            "docs": docs(folder, kind, label, ids, fps),
            "audit": {"name": audit_p.name, "problems": problems, "warnings": warnings, "html": ahtml},
            "stills": stills, "images": images, "match": match, "versions": siblings(folder, kind, label)}


# --------------------------------------------------------------------------- build
def build(folder, out=None, kind=None, version=None, project=None, sid=None, plan=None) -> Path:
    """Write the site for one version; returns the site folder. Never touches the notes file or anything else in out."""
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise SiteError(f"not a folder: {folder}")
    kind = kind or detect_kind(folder)
    if kind not in ("previs", "blockout"):
        raise SiteError(f"--kind must be previs or blockout, not {kind}")
    out = Path(out).resolve() if out else folder / "review"
    data = collect(folder, kind, version, plan)
    try:
        base = os.path.relpath(folder, out).replace("\\", "/")
    except ValueError as exc:  # another drive on Windows
        raise SiteError(f"--out {out} must be on the same drive as {folder}") from exc
    label = data["version"]
    scope = " ".join(x for x in (project, sid) if x)
    data = {"schema": SCHEMA, "kind": kind, "version": label,
            "title": f"{scope + ' ' if scope else ''}{'pre-vis' if kind == 'previs' else 'blockout'} {label}",
            "project": project or None, "sid": sid or None, "base": base.rstrip("/") + "/", **{k: v for k, v in data.items() if k not in ("kind", "version")},
            "notes_file": _rel(notes_path(folder, kind, label), folder),
            "notes_key": f"review-notes:{kind}:{project or '-'}:{sid or '-'}:{label}:{folder.name}"}
    out.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(data, indent=1, ensure_ascii=False)
    (out / "data.json").write_text(blob + "\n", encoding="utf-8")
    inline = blob.replace("</", "<\\/").replace("<!--", "<\\!--")
    page = (SITE / "index.html").read_text(encoding="utf-8")
    page = page.replace("{{TITLE}}", html.escape(f"Review: {data['title']}")).replace("{{DATA}}", inline)
    (out / "index.html").write_text(page, encoding="utf-8")
    for name in SITE_FILES:
        shutil.copyfile(SITE / name, out / name)
    return out


def build_and_report(folder, **kw) -> Path:
    """For the stage runners: build, then print where the site is and the command that serves it."""
    site = build(folder, **kw)
    print(f"REVIEW SITE {site / 'index.html'}")
    print(f'REVIEW SERVE python "{HERE / "serve.py"}" "{Path(folder).resolve()}"')
    return site


def deliver_hook(folder, **kw) -> str | None:
    """The stage runners' call at the end of a delivery: build and report, never raise. A site that fails to build is
    printed loudly (with the traceback) and returns None; the render stays delivered."""
    try:
        return str(build_and_report(folder, **kw))
    except SiteError as exc:
        print(f"REVIEW SITE ERROR: {exc}")
    except Exception:  # noqa: BLE001 - a site bug must not turn a delivered render into a crash exit
        import traceback

        traceback.print_exc()
        print("REVIEW SITE ERROR: unexpected failure above; rebuild with build_site.py once fixed")
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="build_site.py", description="Build the review site for a pre-vis or blockout version.")
    ap.add_argument("folder", help="the version folder (blockout --out folder, or a pre-vis vNNN folder)")
    ap.add_argument("--out", help="site folder (default <folder>/review)")
    ap.add_argument("--kind", choices=["previs", "blockout"], help="default: detected from the folder")
    ap.add_argument("--version", help="blockout: which vNNN in the folder (default the newest)")
    ap.add_argument("--project", help="ledger project (enables 'send to ledger' when served)")
    ap.add_argument("--sid", help="ledger scene id")
    ap.add_argument("--plan", help="beats source: plan .md, pre-vis version folder or shots.json (blockout)")
    a = ap.parse_args(argv)
    try:
        build_and_report(a.folder, out=a.out, kind=a.kind, version=a.version, project=a.project, sid=a.sid, plan=a.plan)
    except SiteError as exc:
        print(f"REVIEW SITE ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
