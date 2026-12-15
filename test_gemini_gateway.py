import unittest
from unittest.mock import patch
import gemini_gateway as g
class GeminiTests(unittest.TestCase):
    def test_unconfigured(self):
        with patch.object(g,"credential",return_value=""):
            with self.assertRaisesRegex(ValueError,"not configured"):g.call("/models",None)
    def test_free_tier_gate(self):
        with patch.object(g,"credential",return_value="test-only"),patch.object(g,"enabled",return_value=False):
            with self.assertRaisesRegex(ValueError,"not confirmed"):g.call("/models",None)
    def test_catalog_allowlist(self):
        with patch.object(g,"call",return_value={"models":[{"name":"models/"+m,"supportedGenerationMethods":["generateContent"]} for m in [*g.FREE_MODELS,"paid-model"]]}):
            self.assertEqual([m["id"] for m in g.models(None)],list(g.FREE_MODELS))
    def test_reject_paid(self):
        with self.assertRaisesRegex(ValueError,"allowlist"):g.generate(None,"paid-model","","",[],{})
    def test_generate(self):
        with patch.object(g,"call",return_value={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":"{\"ok\":true}"}]}}]}) as call:
            self.assertEqual(g.generate(None,g.FREE_MODELS[0],"system",{},[],{}),'{"ok":true}')
            self.assertNotIn("tools",call.call_args.args[2])
