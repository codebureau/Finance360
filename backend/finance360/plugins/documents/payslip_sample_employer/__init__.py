"""The sample payslip Document profile (ADR-0024 section 7, issue #173).

One layout, for the invented "Sample Employer" payslip in the synthetic household: it fills the
Salary form (``projection.salary``). A real payroll layout is authored as another profile (over MCP,
or as JSON beside this one), never as code. The profile is data: ``profile.json`` beside this file,
validated by ``load_profile`` when this package is imported. ``main.py`` registers ``PROFILE``.
"""

from __future__ import annotations

import json
from pathlib import Path

from finance360.capabilities.documents.profile import Profile, load_profile

PROFILE: Profile = load_profile(
    json.loads((Path(__file__).with_name("profile.json")).read_text(encoding="utf-8"))
)
