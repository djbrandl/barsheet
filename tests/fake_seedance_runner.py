"""A stand-in for pipelines/film/tools/seedance_http.py in the desk's tests. It never touches the network.

    python tests/fake_seedance_runner.py <job folder>                 # dry run
    python tests/fake_seedance_runner.py <job folder> --go            # "paid": writes take_N.json, take_N.mp4, registers
    python tests/fake_seedance_runner.py <job folder> --resume <id>   # finishes the take that id's take_N.json names

What it sends is read, held to --confirmed and kept in take_N.json with the live runner's own functions.
FAKE_RUNNER_MODE: ok (default) | notready | lint | nobill | crash (dry run) | fail | noledger | notake | refused | noanswer |
unwritten (--go: the id is said and not written) | unknown (--resume: the provider does not know the id).
FAKE_RUNNER_SECONDS: the wait of --go and --resume after take_N.json (default 2); FAKE_RUNNER_PRE_SECONDS: the wait of
--go before it (default 0), as the live runner uploads and submits first. FAKE_RUNNER_MARKER: a file that gets one line per
invocation (its arguments), so a test can count them.
"""
import argparse
import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FP = ROOT / "scripts" / "film_production" / "fp.py"


def live():
    """The live runner's module, for the parts of it that touch no network."""
    spec = importlib.util.spec_from_file_location("seedance_http", ROOT / "pipelines" / "film" / "tools" / "seedance_http.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def next_take(job_dir: Path) -> int:
    nums = [int(m.group(1)) for f in job_dir.glob("take_*.*") if (m := re.fullmatch(r"take_(\d+)\.(mp4|json)", f.name))]
    return max(nums, default=0) + 1


def price(job: dict) -> float:
    pr = job.get("price")
    usd = pr.get("usd") if isinstance(pr, dict) else None
    return float(usd) if isinstance(usd, (int, float)) else 1.32


def finish(job_dir: Path, job: dict, n: int, rec: dict, register: bool) -> None:
    dst = job_dir / f"take_{n}.mp4"
    refs = (job.get("inputs") or {}).get("reference_videos") or []
    src = job_dir / refs[0] if refs else None
    if src is not None and src.is_file():
        shutil.copyfile(src, dst)
    else:
        dst.write_bytes(b"fake take " + str(n).encode())
    print(f"done in {float(os.environ.get('FAKE_RUNNER_SECONDS', '2')):.0f} s -> {dst}", flush=True)
    if not register:
        return
    proj = next((d for d in (job_dir, *job_dir.parents) if (d / "production.json").is_file()), None)
    if proj is None:
        print("  ledger: no production.json above the job; take not registered", flush=True)
        return
    r = subprocess.run([sys.executable, str(FP), "take", str(proj), job_dir.name, "add", str(dst),
                        f"--usd={rec.get('price_estimate_usd')}", f"--request-id={rec['prediction_id']}"],
                       capture_output=True, text=True, encoding="utf-8")
    print("  ledger: " + ((r.stdout or r.stderr).strip().splitlines() or ["?"])[-1], flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("job")
    ap.add_argument("--go", action="store_true")
    ap.add_argument("--resume", metavar="REQUEST_ID")
    ap.add_argument("--route")
    ap.add_argument("--lint-override", metavar="REASON")
    ap.add_argument("--confirmed")
    ap.add_argument("--take", type=int)
    args = ap.parse_args()
    marker = os.environ.get("FAKE_RUNNER_MARKER")
    if marker:
        with open(marker, "a", encoding="utf-8") as fh:
            fh.write(" ".join(x for x in sys.argv[2:] if not x.startswith("--confirmed=")) + "\n")
    mode = os.environ.get("FAKE_RUNNER_MODE", "ok")
    wait = float(os.environ.get("FAKE_RUNNER_SECONDS", "2"))
    if args.go and os.environ.get("FILM_DESK_PANEL"):
        sys.exit("refused: a paid run cannot be started from the desk's Claude panel. The director starts it.")
    job_dir = Path(args.job).resolve()
    if args.resume:
        real = live()
        n, rec, opened = real.take_for(job_dir, args.resume, args.take)
        if rec is None:
            sys.exit(f"no take_N.json holds request {args.resume}")
        print(f"  resuming request {args.resume} (no new charge)", flush=True)
        time.sleep(wait)
        if mode == "unknown":
            sys.exit(f"NOT FETCHED: the provider gave no take for the request {args.resume} (HTTP 404). Look at the id on its "
                     f"own page. Take {n} stays as it is.")
        if opened and not real.load_fp().answer_request(job_dir, n, args.resume):
            sys.exit(f"NOT FETCHED: the request of take {n} is not open any more. Look again.")
        finish(job_dir, {}, n, {**rec, "prediction_id": args.resume}, register=True)
        return
    job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    usd = price(job)

    if args.go:
        print(f"  job      {job_dir.name}  route {job.get('route')}", flush=True)
        real = live()
        real.no_open_request(job_dir)
        spec, inp, _, media, read = real.load(job_dir)
        package = job_dir / "package.json"
        package = package.read_bytes() if package.is_file() else None
        with real.copies_folder() as folder:
            files = real.sent_files(job_dir, inp, media, real.private_copy(media, folder, read)[2])
        said = real.confirmed_text(args.confirmed) if args.confirmed else None
        real.check_mark(said, job_dir, job.get("route"), spec, files)
        real.check_price(said, usd)
        kept = real.sent_record(job_dir, spec, files, package)
        print("  uploading 2 files (fake)", flush=True)
        time.sleep(float(os.environ.get("FAKE_RUNNER_PRE_SECONDS", "0")))  # uploads and submit, before take_N.json
        if mode == "notake":
            print("  the provider answered nothing (fake)", flush=True)
            return
        with real.asking(job_dir):
            n = next_take(job_dir)
            pid = "fake-" + secrets.token_hex(6)
            asked = {"route": job.get("route"), **real.ask(f"{inp.get('duration')} s at {inp.get('resolution')}", usd), "sent": kept}
            real.write_record(job_dir / f"take_{n}.json", asked)
            if mode == "noanswer":
                sys.exit(real.UNSURE.format("the requests list on the fal dashboard") + " HTTP 502 <html>Bad gateway</html>")
            if mode == "refused":
                (job_dir / f"take_{n}.json").unlink()
                raise real.NotMade("submit refused: HTTP 422 a reply of the provider.")
            print(f"  request {pid} submitted -> take_{n}.json (resume with --resume {pid})", flush=True)
            if mode == "unwritten":
                sys.exit(1)
            rec = {**asked, "prediction_id": pid}
            real.write_record(job_dir / f"take_{n}.json", rec)
        time.sleep(wait)
        if mode == "fail":
            sys.exit(f"poll stopped: fake provider error; the job may still be running; resume with --resume {pid}")
        finish(job_dir, job, n, rec, register=mode != "noledger")
        return

    # dry run
    print(f"  job      {job_dir.name}  route {job.get('route')}", flush=True)
    print("  checks", flush=True)
    print("    [OK] prompt.txt exists", flush=True)
    if mode == "crash":
        raise RuntimeError(f"fake crash in {job_dir}")
    if mode == "notready":
        print("    [FAIL] the guide clip exists", flush=True)
        sys.exit("NOT READY:\n  the guide clip exists")
    if mode != "nobill":
        print(f"  Billed 5 s out + 5 s ref = 10 s x $0.1323 = ${usd:.2f}", flush=True)
    print("  key      fal key found (fake, value not shown)", flush=True)
    if mode == "lint":
        print("dry run OK - no job submitted (prompt lint FAILED: --go is refused unless --lint-override \"<reason>\" "
              "is given)")
    else:
        print("dry run OK - no job submitted")


if __name__ == "__main__":
    main()
