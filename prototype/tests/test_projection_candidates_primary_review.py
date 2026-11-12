"""Independent source-profile and whole-evidence consistency checks."""
import dataclasses
import unittest
from tests import test_projection_candidates as fixtures
from imperium.projection_candidates import projection_candidates,ProjectionCandidateError

class ProjectionSourceReviewTests(unittest.TestCase):
 def test_wrong_source_profile_and_missing_evidence_are_refused(self):
    content,snapshot,preview=fixtures.ProjectionCandidateTests().build([fixtures.MASTER],[])
    for changes in [dict(revision='selected-text-v1'),dict(source_id='message:synthetic'),dict(grant_id='upload:synthetic'),dict(generation=0)]:
        with self.subTest(changes=changes):
            with self.assertRaisesRegex(ProjectionCandidateError,'profile'):
                projection_candidates(preview,content,dataclasses.replace(snapshot,**changes))
    with self.assertRaisesRegex(ProjectionCandidateError,'bound'):
        projection_candidates(dict(preview,evidence=[]),content,snapshot)
    self.assertEqual(projection_candidates(preview,content,snapshot)['candidates'],[])

 def test_utc_moved_derived_interval_must_match_exact_override(self):
    row=fixtures._row('synthetic-weekly','2026-10-26T14:00:00Z','2026-11-09T16:00:00Z','2026-11-09T17:00:00Z')
    content,snapshot,preview=fixtures.ProjectionCandidateTests().build([fixtures.MASTER,fixtures.MOVE],[row])
    self.assertEqual(len(projection_candidates(preview,content,snapshot)['candidates']),1)
    shifted=dict(row,start='2026-11-09T18:00:00Z',end='2026-11-09T19:00:00Z')
    with self.assertRaisesRegex(ProjectionCandidateError,'identity'):
        projection_candidates(dict(preview,occurrences=[shifted]),content,snapshot)
    content,snapshot,preview=fixtures.ProjectionCandidateTests().build([fixtures.MASTER],[row])
    with self.assertRaisesRegex(ProjectionCandidateError,'identity'):
        projection_candidates(preview,content,snapshot)

 def test_actual_reviewed_engine_moved_identity_and_exdate_bridge(self):
    from imperium.calendar_projection import RUNTIME,project_calendar
    if not RUNTIME.exists():self.skipTest('optional reviewed recurrence runtime unavailable')
    content=fixtures._document(fixtures.MASTER,fixtures.MOVE)
    preview=project_calendar(content,'2026-11-01T00:00:00Z','2026-11-20T00:00:00Z')
    batch=projection_candidates(preview,content,fixtures._snapshot(content))
    by_id={row['instance_id']:row for row in batch['candidates']}
    self.assertEqual(set(by_id),{'synthetic-weekly\n2026-11-09T14:00:00Z','synthetic-weekly\n2026-10-26T14:00:00Z','synthetic-weekly\n2026-11-16T14:00:00Z'})
    moved=by_id['synthetic-weekly\n2026-10-26T14:00:00Z']
    self.assertEqual(moved['derived']['start'],'2026-11-09T16:00:00Z')
    self.assertIn('RECURRENCE-ID:20261026T140000Z',moved['quote'])
    self.assertEqual(batch['admission'],'unavailable');self.assertFalse(batch['schedule_eligible'])
