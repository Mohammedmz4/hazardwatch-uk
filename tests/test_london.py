import unittest
from importlib.util import find_spec
from types import SimpleNamespace

import pandas as pd

if find_spec('sklearn'):
    from hazardwatch.london import BOROUGHS, TASKS, monitor, readiness


@unittest.skipUnless(find_spec('sklearn'), 'Requires phase 4 dependencies')
class LondonTests(unittest.TestCase):
    def setUp(self):
        self.days = pd.MultiIndex.from_product(
            [pd.date_range('2026-06-01','2026-07-01'),sorted(BOROUGHS)],
            names=['day','borough']).to_frame(index=False).assign(fires=1,flooding=3,hazmat=0)

    def test_issue_window(self):
        now = pd.Timestamp('2026-07-01 16:59Z')
        self.assertIsNone(readiness(self.days,now))
        self.assertIn('closed',readiness(self.days,now+pd.Timedelta(minutes=1)))
        self.assertIn('Waiting',readiness(self.days.iloc[:-33],now))
        self.days.loc[0,'fires'] = None
        self.assertIn('Waiting',readiness(self.days,now))

    def test_missing_issue_and_pending_outcomes(self):
        models,archives = {},[]
        for task,(_,binary) in TASKS.items():
            models[task] = SimpleNamespace(name=task,version=1,creation_timestamp=0,
                tags=dict(cutoff='2026-01-01',task=task,horizon='next_day'))
            for day in ['2026-06-28','2026-07-01']:
                archives.append(pd.DataFrame(dict(day=day,borough=sorted(BOROUGHS),task=task,
                    model_uri=f'models:/{task}/1',prediction=1,lower=0,upper=4,
                    recorded_utc='2026-06-27T12:00:00Z')))
        scores = monitor(self.days,archives,models)
        self.assertEqual(len(scores),8)
        self.assertEqual(sum(r['pending_days'] for r in scores),4)
        self.assertEqual(scores[4]['brier'],0)
        archives[0]['recorded_utc']='2026-06-27T17:01:00Z'
        with self.assertRaises(ValueError):
            monitor(self.days,archives,models)

    def test_server_refresh_cache(self):
        from io import BytesIO
        from unittest.mock import patch, Mock
        from hazardwatch.london import serve
        import json
        with patch('http.server.HTTPServer') as server, patch('hazardwatch.london.threading') as threads, \
                patch('hazardwatch.london.snapshot',return_value={'updated':'new'}) as snapshot:
            threads.Event.return_value.wait.side_effect = [False,True]
            serve(None,{'updated':'old'},True)
            handler = server.call_args.args[1]
            def read():
                request = Mock(path='/feeds.json',wfile=BytesIO())
                handler.do_GET(request)
                return json.loads(request.wfile.getvalue())['updated']
            self.assertEqual(read(),'old')
            threads.Thread.call_args.kwargs['target']()
            self.assertEqual(read(),'new')
            self.assertEqual(read(),'new')
            snapshot.assert_called_once()
            threads.Event.return_value.wait.assert_called_with(300)
