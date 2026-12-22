"""Who runs the tests does not decide what they read: a Claude Code session marks its shells, and fp takes a command from
one as Claude's (fp.actor). The tests set the marks they are about."""
import os

os.environ.pop("CLAUDECODE", None)
