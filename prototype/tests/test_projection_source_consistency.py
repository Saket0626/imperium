"""Raw source contradictions must not acquire a candidate handle; synthetic only."""
import copy
import unittest
from tests import test_projection_candidates as f
from imperium.projection_candidates import projection_candidates,ProjectionCandidateError

class ProjectionConsistencyTests(unittest.TestCase):
 def row(self):return f._row('synthetic-weekly','2026-11-09T14:00:00Z','2026-11-09T14:00:00Z','2026-11-09T15:00:00Z')
 def test_cancelled_source_and_status_duplicates_cannot_be_positive(self):
    for line in ['STATUS:CANCELLED','STATUS:CONFIRMED\r\nSTATUS:CANCELLED']:
        master=f.MASTER.replace('SUMMARY:Synthetic class',line+'\r\nSUMMARY:Synthetic class')
        content,snapshot,p=f.ProjectionCandidateTests().build([master],[self.row()])
        with self.subTest(line=line),self.assertRaises(ProjectionCandidateError):projection_candidates(p,content,snapshot)
 def test_missing_override_evidence_refuses_even_if_remaining_quote_is_real(self):
    move=f.MOVE.replace('RECURRENCE-ID:20261026T140000Z','RECURRENCE-ID:20261109T140000Z').replace('SUMMARY:Synthetic moved class','STATUS:CANCELLED\r\nSUMMARY:Synthetic moved class')
    content,snapshot,p=f.ProjectionCandidateTests().build([f.MASTER,move],[self.row()])
    p['evidence']=p['evidence'][:1]
    with self.assertRaises(ProjectionCandidateError):projection_candidates(p,content,snapshot)
 def test_uninterpreted_exdate_cannot_silently_disable_exclusion(self):
    for value in ['EXDATE:invalid','EXDATE;TZID=America/Chicago:20261109T080000','EXDATE;VALUE=DATE:20261109']:
        master=f.MASTER.replace('EXDATE:20261102T140000Z',value)
        content,snapshot,p=f.ProjectionCandidateTests().build([master],[self.row()])
        with self.subTest(value=value),self.assertRaises(ProjectionCandidateError):projection_candidates(p,content,snapshot)

 def test_override_local_exclusions_are_explicitly_outside_admission_profile(self):
    move=f.MOVE.replace('SUMMARY:Synthetic moved class','EXDATE:20261116T140000Z\r\nSUMMARY:Synthetic moved class')
    row=f._row('synthetic-weekly','2026-10-26T14:00:00Z','2026-11-09T16:00:00Z','2026-11-09T17:00:00Z')
    content,snapshot,p=f.ProjectionCandidateTests().build([f.MASTER,move],[row])
    with self.assertRaises(ProjectionCandidateError) as caught:projection_candidates(p,content,snapshot)
    self.assertEqual(caught.exception.reason,'profile')
