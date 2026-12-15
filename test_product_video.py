import unittest,tempfile
from pathlib import Path
from product_video import plan_product
from showcase import Showcase
from video_pipeline import assemble,run,digest

class ProductFlowTests(unittest.TestCase):
    def mock_agent(self,repeat=False):
        calls=[]
        def ask(model,system,data,images=()):
            calls.append(data)
            if "schema" not in data:
                return dict(observed="black case with camera cutout",supplied_claims="protective case",unknowns="drop rating unknown",identity_lock="black case with camera cutout")
            actions=["Lift the case from the table","Rotate the case toward the light","Show the side-button openings","Tilt toward the camera cutout","Set the case down at the starting position"]
            shots=data["schema"]["shots"]
            for i,s in enumerate(shots):
                a=actions[0 if repeat else i]
                s.update(action=a,opening_state=a+" at start",ending_state=a+" at end",keyframe_prompt=a+" beginning",prompt=a+" movement",camera="Handheld close framing")
            return {"shots":shots}
        return ask,calls
    def test_plan(self):
        ask,calls=self.mock_agent()
        _,shots=plan_product("Phone case","Black protective case","Show its side buttons",[],Showcase(),vision_model="v",text_model="t",ask_fn=ask)
        self.assertEqual(len(shots),5)
        self.assertEqual(sum(s["seconds"] for s in shots),25)
        self.assertEqual(calls[1]["creative_script"],"Show its side buttons")
        self.assertEqual([c["_agent"] for c in calls],["product_analysis","visual_storyboard","shot_prompts"])
        self.assertEqual(len(calls[2]["locked_beats"]),5)
        self.assertTrue(all(s["mode"]=="i2v" for s in shots))
    def test_repeated_beats(self):
        ask,calls=self.mock_agent(True)
        with self.assertRaisesRegex(ValueError,"Repeated"):
            plan_product("Case","Black case","",[],Showcase(),vision_model="v",text_model="t",ask_fn=ask)
        self.assertEqual(len(calls),4)
    def test_reencoded_duplicate(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);a=root/"a.mp4";b=root/"b.mp4"
            run("ffmpeg","-v","error","-f","lavfi","-i","color=red:s=180x320:r=30:d=10","-c:v","libx264",str(a))
            run("ffmpeg","-v","error","-i",str(a),"-metadata","comment=different container","-c","copy",str(b))
            self.assertNotEqual(digest(a),digest(b))
            with self.assertRaisesRegex(ValueError,"Near-identical"):
                assemble([(a,10),(b,10)],root/"output.mp4",20)
            self.assertFalse((root/"output.mp4").exists())
    def test_backend_owns_timing(self):
        base,_=self.mock_agent()
        def ask(model,system,data,images=()):
            d=base(model,system,data,images)
            for s in d.get("shots",[]):s.update(id="invented",seconds=99)
            return d
        for duration in (20,25):
            _,shots=plan_product("Case","Black case","",[],Showcase(duration_seconds=duration),vision_model="v",text_model="t",ask_fn=ask)
            self.assertEqual(sum(s["seconds"] for s in shots),duration)
            self.assertEqual([s["id"] for s in shots],[f"shot_{i+1:03d}" for i in range(len(shots))])
