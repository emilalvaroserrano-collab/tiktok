import unittest
from unittest.mock import patch
import llm_engines as e

class LLMTests(unittest.TestCase):
    def test_free_catalog(self):
        def row(id,price,vision=True):
            return {"id":id,"pricing":{"prompt":price,"completion":"0"},"architecture":{"input_modalities":["text","image"] if vision else ["text"],"output_modalities":["text"]}}
        with patch("llm_engines.request",return_value={"data":[row("a/free:free","0"),row("b/paid:free","0.01"),row("c/paid","0"),row("d/text:free","0",False)]}):
            self.assertEqual(e.openrouter_models(),[{"id":"a/free:free","vision":True,"free":True},{"id":"d/text:free","vision":False,"free":True}])
    def test_reject_text_only_for_image(self):
        with patch("llm_engines.catalog",return_value=[{"id":"text","vision":False}]):
            with self.assertRaises(ValueError):e.checked_model("opencode","text",[object()])
    def test_ollama_json(self):
        with patch("llm_engines.checked_model"), patch("llm_engines.request",return_value={"message":{"content":"{\"ok\":true}"}}):
            self.assertEqual(e.ask("ollama","m","system",{}),{"ok":True})
    def test_vm_text(self):
        with patch("llm_engines.checked_model"),patch("llm_engines.opencode") as vm:
            vm.return_value.chunks.return_value=iter(['{"ok":','true}'])
            self.assertEqual(e.ask("opencode","p/m","system",{}),{"ok":True})
    def test_openrouter_free_and_exact_model(self):
        reply={"model":"a:free","choices":[{"finish_reason":"stop","message":{"content":"{\"ok\":true}"}}]}
        with patch("llm_engines.checked_model"),patch.dict("os.environ",{"OPENROUTER_API_KEY":"test-only"}),patch("llm_engines.request",return_value=reply) as req:
            self.assertTrue(e.ask("openrouter","a:free","system",{})["ok"])
            body=req.call_args.args[2];self.assertFalse(body["provider"]["allow_fallbacks"])
            self.assertTrue(all(v==0 for v in body["provider"]["max_price"].values()))
            reply["model"]="different:free"
            with self.assertRaises(ValueError):e.ask("openrouter","a:free","system",{})
