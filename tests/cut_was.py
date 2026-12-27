"""How a scene's cut played before a film held its cuts, to compare with (test_cuts.py): the order and what is left out in the scene (cut_order,
cut_off), the pick in a take's verdict, the trim on the take, a sound at its time on the scene's clock. It reads a scene of then; what a file holds and
whether a take shows a shot did not change, and are core/cut.py's."""
from film_production.core import base, rehearsals
from film_production.core.cut import filmed, holds, range_of, short_id, shows, to_film

num = lambda x, n=6: base.num(round(x, n))  # noqa: E731


def pick(jb):
    return max((t for t in jb["takes"] if t.get("verdict") == "approved"), key=lambda t: t["n"], default=None)


def on_the_cut(sc, sid):
    return next(((jb, t) for jb in reversed(rehearsals.runs(sc)) if holds(sc, jb, sid) and shows(sc, t := pick(jb), sid)), None)


def order_of(sc, shots):
    plan = [sid for _, sid in sorted((range_of(s), s["id"]) for s in shots if range_of(s))]
    by = {short_id(sc, sid): sid for sid in plan} if sc.get("cut_order") else {}
    out = [by[x] for x in dict.fromkeys(sc.get("cut_order") or []) if x in by]
    for i, sid in enumerate(plan) if out else ():
        if sid not in out:
            out.insert(out.index(plan[i - 1]) + 1 if i else 0, sid)
    return out or plan


def off_of(sc, shots):
    return {s["id"] for s in shots if short_id(sc, s["id"]) in (sc.get("cut_off") or [])}


def trim_of(sc, t, sid):
    return ((t or {}).get("trim") or {}).get(short_id(sc, sid)) or {}


def set_trim(sc, t, sid, new):
    t["trim"] = {**{k: v for k, v in (t.get("trim") or {}).items() if k != short_id(sc, sid)}, **({short_id(sc, sid): new} if new else {})}


def played_s(sc, sid, planned):
    on = on_the_cut(sc, sid)
    if on and (tr := trim_of(sc, on[1], sid)):
        return num(tr["out_s"] - tr["in_s"])
    return min(planned, dict(filmed(on[1]).short(sc)).get(short_id(sc, sid)) or planned) if on else planned


def source_of(sc, shots, sid):
    if not (on := on_the_cut(sc, sid)):
        return None
    if tr := trim_of(sc, on[1], sid):
        return tr["in_s"], tr["out_s"]
    row = next((r for s in shots if s["id"] == sid and (r := range_of(s))), None)
    at = (filmed(on[1]) or to_film(sc, on[0], shots)).starts(sc).get(short_id(sc, sid))
    return (at, num(at + played_s(sc, sid, row[1] - row[0]))) if row and at is not None else None


def arranged(sc, shots):
    order, off = order_of(sc, shots), off_of(sc, shots)
    timed = {s["id"]: range_of(s) for s in shots if range_of(s)}
    long = {sid: played_s(sc, sid, b - a) for sid, (a, b) in timed.items()}
    as_planned = not off & set(timed) and order == order_of({}, shots)
    if as_planned and all(abs(long[sid] - (b - a)) < 1e-6 for sid, (a, b) in timed.items()):
        return shots
    by, out, at, planned = {s["id"]: s for s in shots}, [], min(r[0] for r in timed.values()), None
    for sid in (x for x in order if x not in off):
        a, b = timed[sid]
        if as_planned:
            at += a - (a if planned is None else planned)
        out.append({**by[sid], "range_s": [num(at), num(at + long[sid])]})
        at, planned = at + long[sid], b
    return out


def moments(sc, shots):
    return [(s["id"], *r, (source_of(sc, shots, s["id"]) or (0.0,))[0]) for s in arranged(sc, shots) if (r := range_of(s))]


def follow(sc, before, after):
    now = {x[0]: x for x in after}
    for thing in (x for x in sc.get("audio") or [] if x["kind"] != "song"):
        t, held_ = thing["at_s"], thing.pop("under", None)
        if held_ and held_["t"] == t:
            shot, src = held_["shot"], held_["src_s"]
        elif x := next((x for x in before if x[1] - 1e-6 <= t < x[2] - 1e-6), None):
            shot, src = x[0], x[3] + t - x[1]
        else:
            continue
        y = now.get(shot)
        if y:
            thing["at_s"] = num(max(0.0, y[1] + src - y[3]), 3)
        if not y or not y[1] - 1e-3 <= y[1] + src - y[3] < y[2] - 1e-3:
            thing["under"] = {"shot": shot, "src_s": num(src), "t": thing["at_s"]}


def arrange(sc, shots, step, sid):
    order, off = order_of(sc, shots), off_of(sc, shots)
    if step == "planned":
        order, off = order_of({}, shots), set()
        for s in shots:
            if (on := on_the_cut(sc, s["id"])) and trim_of(sc, on[1], s["id"]):
                set_trim(sc, on[1], s["id"], None)
    elif step in ("off", "on"):
        (off.add if step == "off" else off.discard)(sid)
    else:
        shown = [x for x in order if x not in off]
        i = shown.index(sid) + (1 if step == "later" else -1) if sid in shown else -1
        if 0 <= i < len(shown):
            a, b = order.index(sid), order.index(shown[i])
            order[a], order[b] = order[b], order[a]
    for key, value in (("cut_order", order if order != order_of({}, shots) else None), ("cut_off", [x for x in order if x in off])):
        sc.pop(key, None)
        if value:
            sc[key] = [short_id(sc, x) for x in value]


def lay(sc, shots):
    """[(run, take, start, end, start in the file, its shots, sound before, sound after)]"""
    laid = []
    for (a, b), sid in sorted((r, s["id"]) for s in arranged(sc, shots) if (r := range_of(s))):
        if not (got := on_the_cut(sc, sid)):
            continue
        tr = trim_of(sc, got[1], sid)
        begins = tr["in_s"] if tr else (filmed(got[1]) or to_film(sc, got[0], shots)).starts(sc).get(short_id(sc, sid))
        free = [(a, b)] if begins is not None else []
        for x in laid:
            free = [(s, e) for lo, hi in free for s, e in ((lo, min(hi, x[2])), (max(lo, x[3]), hi)) if e - s > 1e-6]
        laid += [[got[0]["id"], got[1]["n"], s, e, begins + s - a, [sid], tr.get("lead_s") or 0 if s == a else 0, tr.get("tail_s") or 0 if e == b else 0] for s, e in free]
    out = []
    for x in sorted(laid, key=lambda x: x[2]):
        last = out[-1] if out else None
        if last and last[:2] == x[:2] and abs(last[3] - x[2]) < 1e-3 and abs(last[4] + x[2] - last[2] - x[4]) < 1e-3 and not last[7] and not x[6]:
            last[3], last[7], last[5] = x[3], x[7], last[5] + [s for s in x[5] if s not in last[5]]
        else:
            out.append(x)
    return [(*x[:2], *(num(v) for v in x[2:5]), x[5], x[6], x[7]) for x in out]
