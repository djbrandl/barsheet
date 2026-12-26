"""Who runs the tests does not decide what they read: a Claude Code session marks its shells, and fp takes a command from
one as Claude's (fp.actor). The tests set the marks they are about."""
import atexit
import json
import os
import shutil
import tempfile

os.environ.pop("CLAUDECODE", None)

# nor does what their own Gemini tool is set to (gemini_tool.credits_refusal reads the home folder)
_home = tempfile.mkdtemp(prefix="barsheet_tests_home_")
atexit.register(shutil.rmtree, _home, ignore_errors=True)
os.environ["USERPROFILE"] = os.environ["HOME"] = _home

# nor who answers on this PC (core/settings.py); the ComfyUI workspace alone stays the PC's own: some tests read its guides
if "BARSHEET_COMFY_HOME" not in os.environ:
    try:
        with open(os.path.join(os.path.dirname(__file__), "..", "barsheet.local.json"), encoding="utf-8-sig") as f:
            os.environ["BARSHEET_COMFY_HOME"] = json.load(f)["comfy_home"]
    except (OSError, ValueError, KeyError):
        pass
os.environ["BARSHEET_LOCAL"] = os.path.join(_home, "barsheet.local.json")

# nor is the real one ever started: a desk with no Claude turns to Gemini, whose program would be found on this PC
os.environ["FILM_REVIEW_TOOL"] = os.path.join(_home, "no Gemini here")
