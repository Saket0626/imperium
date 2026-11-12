"""Synthetic regression: preview labels must not become derived evidence."""
import copy,unittest
from tests import test_projection_candidates as f
from imperium.projection_candidates import projection_candidates
from imperium.projection_review import current
from imperium.reviewed_obligations import ReviewedObligations
from imperium.broker import database

POISON='SYNTHETIC_UNBOUND_PREVIEW_SUMMARY'

class ProjectionSummaryBoundaryTests(unittest.TestCase):
    def test_candidate_does_not_promote_unverified_summary(self):
        content,snapshot,preview=f.ProjectionCandidateTests().build([f.MASTER],[f._row('synthetic-weekly','2026-11-09T14:00:00Z','2026-11-09T14:00:00Z','2026-11-09T15:00:00Z')])
        clean=projection_candidates(preview,content,snapshot)
        changed=copy.deepcopy(preview);changed['occurrences'][0]['summary']=POISON
        result=projection_candidates(changed,content,snapshot)
        self.assertNotIn(POISON,repr(result));self.assertNotIn('summary',result['candidates'][0]['derived'])
        self.assertEqual(result,clean)
    def test_admission_and_stored_context_read_do_not_promote_summary(self):
        from tests.test_projection_review_store import ProjectionStoreTests
        fixture=ProjectionStoreTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        _,rows,human,ctx=fixture.inputs();store=ReviewedObligations(fixture.broker)
        poisoned=copy.deepcopy(ctx);poisoned['preview']['occurrences'][0]['summary']=POISON
        saved=fixture.admit(store,rows[0],human,poisoned)
        loaded=store.read([saved['id']])['rows'][0]
        self.assertNotIn(POISON,repr(loaded));self.assertNotIn('summary',loaded['projection']['derived'])
        # Retention is explicit: original host preview bytes remain stored.
        with database(fixture.broker.task_path) as db:
            self.assertIn(POISON,db.execute('SELECT context FROM reviewed_projection_context').fetchone()[0])
        self.assertEqual(loaded['human']['title'],human['title'])

if __name__=='__main__':unittest.main()
