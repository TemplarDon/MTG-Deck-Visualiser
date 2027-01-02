"""Pin the unit tests to a fixed rules set.

The analysis unit tests were written against the 14-keyword placeholder rules (keyword ids such as makes_tokens
and the Korvold link counts depend on them). The live rules file (config/rules/keywords.yaml) can change at any time,
so the tests load a frozen copy: fixtures/rules/keywords-placeholder.yaml plus the real power weights and llm
settings. test_live_rules.py checks the live file on its own.
"""

import os
import shutil
import tempfile
from pathlib import Path

_LIVE = Path(os.environ.get("RULES_DIR") or Path(__file__).resolve().parents[4] / "config" / "rules")
_FIXTURE = Path("/app/fixtures/rules/keywords-placeholder.yaml")
if not _FIXTURE.exists():  # outside the container
    _FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "rules" / "keywords-placeholder.yaml"

_pinned = Path(tempfile.mkdtemp(prefix="rules-pinned-"))
shutil.copy(_FIXTURE, _pinned / "keywords.yaml")
for name in ("power-weights.yaml", "thresholds.yaml", "engine.yaml", "themes.yaml", "suggestions.yaml", "llm.yaml",
             "oracle-tags.yaml"):
    shutil.copy(_LIVE / name, _pinned / name)

os.environ["LIVE_RULES_DIR"] = str(_LIVE)
os.environ["RULES_DIR"] = str(_pinned)
