"""Baseline regression tests carried over from the 2026-11-30 audit of the core scripts.

Covers:
- film_production/prompt_lint.py (visual colour/action words vs blockout leaks)
- film_production/fp.py (strict run_gate fail-closed checks)
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "film_production"))


# --- 4. film_production/prompt_lint.py ---

def test_prompt_lint_allows_legitimate_visual_language():
    import prompt_lint as pl
    text = (
        "The hero stands on grey stone beneath a two-story tavern, grey eyes wide, "
        "grey armor catching the lantern glow, arms raised and knees bent as he leaps."
    )
    assert pl.GREY_RE.search(text) is None
    for pat, _ in pl.NARRATION:
        assert not pl.re.search(pat, text, pl.re.I), f"False narration hit: {pat}"
    for pat, _ in pl.POSE:
        assert not pl.re.search(pat, text, pl.re.I), f"False pose hit: {pat}"


def test_prompt_lint_still_catches_blockout_leaks():
    import prompt_lint as pl
    assert pl.GREY_RE.search("replace the grey figure in the foreground") is not None
    assert pl.GREY_RE.search("the gray blockout moves left") is not None
    assert any(pl.re.search(pat, "his arms tucked tight", pl.re.I) for pat, _ in pl.POSE)




# --- 6. film_production/fp.py strict gate ---

def test_fp_run_gate_strict_fails_closed(tmp_path):
    import fp
    # No ledger above path: default passes, strict refuses
    assert fp.run_gate(tmp_path)[0] is True
    ok_strict, msg = fp.run_gate(tmp_path, strict=True)
    assert ok_strict is False and "strict gate refused" in msg
