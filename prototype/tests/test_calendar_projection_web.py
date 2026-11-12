"""Actual local HTTP route with selected synthetic calendar data only."""
import json
import unittest
from unittest.mock import patch
from tests import test_upload_web as helpers
from tests.test_calendar_projection import calendar,EVENT,EXCEPTIONS,START,END
from tests.test_calendar_projection_session import preview
from imperium.reviewed_obligations import ReviewedObligations


class ProjectionHTTPTests(unittest.TestCase):
    setUp=helpers.UploadHTTPTests.setUp
    tearDown=helpers.UploadHTTPTests.tearDown
    post=helpers.UploadHTTPTests.post
    raw=helpers.UploadHTTPTests.raw

    def attach(self):
        item=self.post({'cmd':'calendar-prepare','basename':'synthetic-projection.ics'})[1]
        content=calendar(EVENT+EXCEPTIONS).decode()
        body=dict(id=item['id'],basename='synthetic-projection.ics',human_selected=True,acknowledged=True,
                  chunks=[content[i:i+1024] for i in range(0,len(content),1024)])
        self.assertEqual(self.raw(json.dumps(body),path='/api/selected-calendar')[1]['status'],'attachment-stored')
        return item['id']

    def test_exact_schema_headers_scope_and_source_binding_without_model_or_effect(self):
        identity=self.attach();request=dict(cmd='calendar-project',id=identity,start=START,end=END)
        with patch('imperium.calendar_projection.project_calendar',side_effect=preview) as project:
            self.assertEqual(self.post(dict(request,grant=True))[0],400)
            self.assertEqual(self.raw(json.dumps(request),path='/api',headers={'X-Imperium-Session':'wrong'})[0],403)
            project.assert_not_called()
            response=self.post(request)[1]
            self.assertEqual(response['authority'],'read-only-derived-calendar')
            self.assertEqual(response['source']['source_id'],'calendar:'+identity)
            self.assertNotIn('batch_id',response)
            self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])
            self.post({'cmd':'calendar-forget','id':identity})
            self.assertEqual(self.post(request)[1]['reason'],'attachment-excluded')
            self.assertEqual(project.call_count,1)
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])
