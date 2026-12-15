import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from agent_runtime import postprocess,validate_narration
from showcase import AGENTS
from llm_engines import structured_schema
class AgentRuntimeTests(unittest.TestCase):
    def test_config(self):
        self.assertEqual(len(AGENTS),7)
        self.assertEqual(len({v["system"] for v in AGENTS.values()}),7)
        self.assertTrue(all(len(v["system"])>250 for v in AGENTS.values()))
    def test_custom_vision_schema(self):
        d={"_output_schema":{"type":"object","properties":{"observations":{"type":"array"}}}}
        self.assertEqual(structured_schema(d,[1]),d["_output_schema"])
    def test_order_and_optional_gate(self):
        for verdict in ("pass","fail"):
            with tempfile.TemporaryDirectory() as t:
                root=Path(t);calls=[]
                def ask(model,system,data,images):
                    name=data["_agent"];calls.append(name)
                    if name=="visual_timeline":return {"observations":[{"observed":"case held","uncertainty":"none"}]}
                    if name=="visual_qa":return dict(verdict=verdict,issues="none",identity="match",continuity="sampled",loop_assessment="not verified")
                    return {"cues":[]}
                with patch("agent_runtime.probe",return_value=({},20)),patch("agent_runtime.digest",return_value="x"),patch("agent_runtime.sample_frames",return_value=([0.05],[root/"frame.png"])),patch("agent_runtime.run",return_value="audio"):
                    r=postprocess(root,[],{"identity_lock":"case","supplied_claims":"none"},[],{"sha256":"x","playable_mp4_verified":True},"vision","text",ask,lambda *a:None,narration=True,natural_audio=True)
                self.assertEqual(r["qa_verdict"],verdict)
                self.assertEqual(calls,["visual_timeline","visual_qa"]+(["narration","natural_audio"] if verdict=="pass" else []))
    def test_invalid_narration(self):
        with self.assertRaises(ValueError):validate_narration([{"start":0,"end":1,"text":"one two three four five"}],20)
