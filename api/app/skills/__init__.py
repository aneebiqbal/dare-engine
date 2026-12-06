"""Executable skills (round 4, contract #7).

    from app import skills
    out = skills.run("title-validation", {"titles": [...]}, {"user_id": uid})

A skill is a versioned, schema-checked, budgeted, recorded unit of pipeline
work: a manifest under ``skills/<name>/skill.json`` plus a Python function.
Other modules register their own with ``skills.register(name, fn)`` — see
docs/skills-authoring.md.
"""
from .registry import (  # noqa: F401
    ManifestError, Skill, all_skills, get, register, unregister,
    unregistered_manifests, skills_dir,
)
from .runtime import (  # noqa: F401
    SkillBudgetExceeded, SkillContext, SkillError, SkillInputError,
    SkillInsufficientEvidence, SkillOutputError, SkillPermissionError,
    SkillUnavailable, invalidate_active, params_within_bounds, run, run_or,
)
from . import recorder  # noqa: F401
