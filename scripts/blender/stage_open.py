"""Open a pre-vis version on the live stage (scripts/blender/stage_lib.py).

  python scripts/blender/stage_open.py <pre-vis version folder> [--set <set.json>] [--layer <stage_vNNN.json>]
      [--blender <blender.exe>] [--no-launch]

Run with any Python: copies the version's previs_vNNN.blend to a scratch folder under the system temp directory (the
version folder is only read; the ledger hashes it), writes session.json there and starts Blender windowed on the copy,
with this same file as its --python script. Inside Blender it attaches stage_lib and looks through the first shot.

--set: the set file the version was built from. Default: the "- set:" line of the version's BUILD_NOTES.md. The stage
reads it to know which cameras the run places by rule and which figures simply hold their place.
--layer: where the stage saves. Default: stage_<version>.json beside the version folder (never inside it). A layer
already there is applied on opening, so a stage can be closed and picked up again.
--no-launch: prepare the scratch copy and session.json and print the Blender command, start nothing.
Exit codes: 0 opened (or prepared), 2 usage or missing input.
"""
import json
import sys
from pathlib import Path

BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"


def _inside_blender():
    try:
        import bpy  # noqa: F401
    except ImportError:
        return False
    return "--session" in sys.argv


def _boot():
    """Inside Blender: attach once the window exists (a --python script runs before the UI is ready)."""
    import bpy
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    session = sys.argv[sys.argv.index("--session") + 1]

    def attach():
        try:
            import stage_lib as S
            st = S.attach(session)
            S.goto(S.S["order"][0])
            print(f"STAGE READY {json.dumps(st)}")
        except Exception as e:                      # shown in Blender's console; the MCP call that follows repeats it
            import traceback
            traceback.print_exc()
            bpy.app.driver_namespace["stage_error"] = str(e)
        return None

    if bpy.app.background:
        attach()
    else:
        # persistent: a file load after this script (start-up or an addon) clears ordinary timers
        bpy.app.timers.register(attach, first_interval=1.0, persistent=True)


def _set_from_notes(version):
    notes = version / "BUILD_NOTES.md"
    if not notes.is_file():
        return None
    for line in notes.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("- set:"):
            p = Path(line[len("- set:"):].split(" + ")[0].strip())
            return p if p.suffix.lower() == ".json" and p.is_file() else None
    return None


def main(argv):
    import argparse
    import shutil
    import subprocess
    import tempfile
    import time
    ap = argparse.ArgumentParser(prog="stage_open.py")
    ap.add_argument("version", help="a pre-vis version folder (holds previs_vNNN.blend and shots.json)")
    ap.add_argument("--set")
    ap.add_argument("--layer")
    ap.add_argument("--blender", default=BLENDER)
    ap.add_argument("--no-launch", action="store_true")
    a = ap.parse_args(argv)
    version = Path(a.version).resolve()
    blends = sorted(version.glob("previs_v*.blend"))
    shots = version / "shots.json"
    if not blends or not shots.is_file():
        print(f"STAGE ERROR: {version} is not a pre-vis version folder (needs previs_vNNN.blend and shots.json)")
        return 2
    set_json = Path(a.set).resolve() if a.set else _set_from_notes(version)
    if a.set and not set_json.is_file():
        print(f"STAGE ERROR: set file not found: {set_json}")
        return 2
    layer = Path(a.layer).resolve() if a.layer else version.parent / f"stage_{version.name}.json"
    if version == layer.parent or version in layer.parents:
        print(f"STAGE ERROR: the layer may not sit inside the version folder ({layer}); the ledger hashes that folder")
        return 2
    scratch = Path(tempfile.gettempdir()) / "previs_stage" / "_".join(version.parts[-4:]).replace(":", "")
    scratch.mkdir(parents=True, exist_ok=True)
    blend = scratch / "stage.blend"
    shutil.copy2(blends[-1], blend)
    session = scratch / "session.json"
    session.write_text(json.dumps({"version": version.as_posix(), "source_blend": blends[-1].as_posix(),
                                   "shots_json": shots.as_posix(), "set": set_json.as_posix() if set_json else None,
                                   "layer": layer.as_posix(), "dir": scratch.as_posix(),
                                   "opened": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=1), encoding="utf-8")
    cmd = [a.blender, str(blend), "--python", str(Path(__file__).resolve()), "--", "--session", str(session)]
    print(f"STAGE version {version}")
    print(f"STAGE set     {set_json or 'not found (pass --set): rule-placed cameras will not follow a re-blocked figure live'}")
    print(f"STAGE layer   {layer}{' (applied on opening)' if layer.is_file() else ''}")
    print(f"STAGE scratch {scratch}")
    if a.no_launch:
        print("STAGE command " + subprocess.list2cmdline(cmd))
        return 0
    if not Path(a.blender).is_file():
        print(f"STAGE ERROR: Blender not found at {a.blender} (pass --blender)")
        return 2
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(cmd, creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=open(scratch / "blender.log", "w"), stderr=subprocess.STDOUT)
    print("STAGE opening Blender; the stage answers once the window is up (blender.log in the scratch folder)")
    return 0


if __name__ == "__main__":
    if _inside_blender():
        _boot()
    else:
        sys.exit(main(sys.argv[1:]))
