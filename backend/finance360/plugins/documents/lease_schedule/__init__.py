"""The novated lease schedule and quote Document profile (ADR-0037 section 1, ADR-0024 section 7).

One profile serves both forms (the Lease and the Lease quote read the same ``projection.lease``
Fill target): a lessor's schedule and its quote print the same figures under near-identical labels,
so a label lists the variants seen. The profile is data: ``profile.json`` beside this file,
validated by ``load_profile`` when this package is imported, so a bad edit fails the start-up
loudly. ``main.py`` registers ``PROFILE``. A real lessor's layout is a new Document profile,
authored in the app or over MCP, never a change here.
"""

from __future__ import annotations

import json
from pathlib import Path

from finance360.capabilities.documents.profile import Profile, load_profile

PROFILE: Profile = load_profile(
    json.loads((Path(__file__).with_name("profile.json")).read_text(encoding="utf-8"))
)
