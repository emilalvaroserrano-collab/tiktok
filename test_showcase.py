import unittest
from showcase import Showcase,postproduction_allowed,validate_cues,AGENTS,PIPELINE
class ShowcaseTests(unittest.TestCase):
    def test_defaults(self):
        p=Showcase()
        self.assertEqual((p.duration_seconds,p.aspect,p.width,p.height,p.fps),(25,"9:16",1080,1920,30))
        self.assertTrue(p.auto_render)
        self.assertFalse(p.narration_enabled or p.music_enabled)
    def test_duration(self):
        for n in (20,25,30): Showcase(duration_seconds=n)
        for n in (19,31):
            with self.assertRaises(ValueError): Showcase(duration_seconds=n)
    def test_audio_gate(self):
        for stage in ("visual_timeline","optional_narration","natural_audio_mix"):
            self.assertFalse(postproduction_allowed(stage,playable_mp4_verified=False))
            self.assertTrue(postproduction_allowed(stage,playable_mp4_verified=True))
            self.assertGreater(PIPELINE.index(stage),PIPELINE.index("playback_validation"))
    def test_cues(self):
        c={"start":1,"end":2,"source":"foley","gain_db":-18}
        self.assertEqual(validate_cues([c],25),[c])
        for bad in (dict(c,end=26),dict(c,source="music")):
            with self.assertRaises(ValueError): validate_cues([bad],25)
    def test_separate_agent_prompts(self):
        self.assertEqual(len({a["system"] for a in AGENTS.values()}),len(AGENTS))
        self.assertTrue(all(a["example"] for a in AGENTS.values()))
