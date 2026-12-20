import unittest
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd

if find_spec('mlflow') and find_spec('sklearn'):
    from hazardwatch.registry import find_version, verify


@unittest.skipUnless(find_spec('mlflow') and find_spec('sklearn'), 'Requires Phase 4 extended environment')
class RegistryTest(unittest.TestCase):
    def test_version_requires_run_and_identity(self):
        client = Mock()
        first = SimpleNamespace(run_id='a',tags={'identity':'abc'})
        client.search_model_versions.return_value = [first]
        self.assertIs(find_version(client,'sample','a','abc'), first)
        self.assertIsNone(find_version(client,'sample','b','abc'))
        self.assertIsNone(find_version(client,'sample','a','def'))
        client.search_model_versions.return_value = [first, first]
        with self.assertRaises(ValueError):
            find_version(client,'sample','a','abc')

    def test_calibrated_output_must_match(self):
        model = Mock()
        expected = pd.DataFrame(dict(probability=[0.1],calibrated=[0.15]))
        model.predict.return_value = expected.copy()
        verify(model,None,expected)
        model.predict.return_value = expected.assign(calibrated=0.11)
        with self.assertRaises(AssertionError):
            verify(model,None,expected)
        model.predict.return_value = expected[['probability']]
        with self.assertRaises(ValueError):
            verify(model,None,expected)
