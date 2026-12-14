import unittest
from llm_engines import StageRouter
class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.models=lambda p:[{"id":"gemma4:26b-mlx","vision":True},{"id":"qwen3.5:4b","vision":True}]
    def test_429_circuit_and_local(self):
        calls=[];events=[]
        def ask(p,m,*args):
            calls.append((p,m))
            if p=="openrouter":raise ValueError("LLM provider HTTP 429")
            return {"shots":[]}
        r=StageRouter(ask,self.models,events.append)
        for model in ("a:free","b:free"):
            self.assertEqual(r.generate("openrouter",model,"",{"schema":{}},()),{"shots":[]})
        self.assertEqual(sum(p=="openrouter" for p,m in calls),1)
        self.assertTrue(any(e["fallback"] and e["status"]=="succeeded" for e in events))
    def test_opencode_error_and_fallback(self):
        def ask(p,m,*args):
            if p=="opencode":raise ValueError("OpenCode generation failed")
            return {"ok":True}
        self.assertTrue(StageRouter(ask,self.models).generate("opencode","free","",{})["ok"])
    def test_local_never_falls_back_to_cloud(self):
        calls=[]
        def ask(p,m,*args):
            calls.append(p);raise ValueError("unavailable")
        with self.assertRaises(RuntimeError):StageRouter(ask,self.models).generate("ollama","gemma4:26b-mlx","",{})
        self.assertEqual(set(calls),{"ollama"})
    def test_invalid_vision_uses_fallback(self):
        def ask(p,m,*args):
            return {} if p=="openrouter" else {k:"verified value" for k in ("observed","supplied_claims","unknowns","identity_lock")}
        self.assertIn("identity_lock",StageRouter(ask,self.models).generate("openrouter","a:free","",{},["image"]))
    def test_zen_limit_routes_to_vm_openrouter(self):
        calls=[]
        def catalog(p):
            return [{"id":"openrouter/nvidia/nemotron-3.5-lightning:free","vision":False}] if p=="opencode" else self.models(p)
        def ask(p,m,*args):
            calls.append((p,m))
            if m.startswith("opencode/"):raise ValueError("OpenCode upstream opencode HTTP 429: free model quota exhausted")
            return {"ok":True}
        r=StageRouter(ask,catalog)
        self.assertTrue(r.generate("opencode","opencode/big-pickle","",{})["ok"])
        self.assertEqual(calls[-1],("opencode","openrouter/nvidia/nemotron-3.5-lightning:free"))
