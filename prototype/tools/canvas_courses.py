"""Compatibility import for the reviewed supplied Canvas course-list decoder.

Canonical parsing lives beside instructor claims in the application payload.
No fetching, persistence, selection, authenticated enrollment or action authority.
"""
from imperium.canvas_instructors import (COURSE_PROFILE as PROFILE,
                                         canvas_course_claims)
