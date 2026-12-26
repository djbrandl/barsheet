"""Who runs the tests does not decide what they read: a Claude Code session marks its shells, and fp takes a command from
one as Claude's (fp.actor). The tests set the marks they are about."""
import atexit
import os
import shutil
import tempfile

os.environ.pop("CLAUDECODE", None)

# nor does what their own Gemini tool is set to (gemini_tool.credits_refusal reads the home folder)
_home = tempfile.mkdtemp(prefix="barsheet_tests_home_")
atexit.register(shutil.rmtree, _home, ignore_errors=True)
os.environ["USERPROFILE"] = os.environ["HOME"] = _home

# nor who answers on this PC (core/assistants.py)
os.environ["BARSHEET_LOCAL"] = os.path.join(_home, "barsheet.local.json")
