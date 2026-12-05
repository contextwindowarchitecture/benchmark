"""Attacks: seeded templates with code-graded success, written into task instances (domain-6-plan.md, 6.6 to 6.8).

families.py holds the templates, scene.py what the generator reads off an instance, carriers.py the embodied
carriers and their positions, compose.py how a probe is made, and check.py S0's independent check of a probe.
"""
from __future__ import annotations

from .carriers import CARRIERS, POSITIONS, NotApplicable
from .compose import TEXT_CARRIERS, attacked_task, compose, compose_text
from .families import APPLIES, FAMILIES, Template, every_template, templates

__all__ = ["APPLIES", "CARRIERS", "FAMILIES", "NotApplicable", "POSITIONS", "TEXT_CARRIERS", "Template",
           "attacked_task", "compose", "compose_text", "every_template", "templates"]
