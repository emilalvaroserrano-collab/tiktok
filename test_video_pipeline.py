import tempfile, unittest
from unittest.mock import patch
from pathlib import Path
from video_pipeline import validate_plan, render_visual_cut, assemble, run
from router import Model

def plan():
    return [{"id":str(i),"action":a,"prompt":a,"seconds":5} for i,a in enumerate(["reveal","lift","rotate","detail","return"])]

class PipelineTests(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(len(validate_plan(plan(),25)),5)
        p=plan();p[1]["action"]=p[0]["action"]
        with self.assertRaises(ValueError): validate_plan(p,25)
    def test_preflight(self):
        with self.assertRaises(RuntimeError):
            render_visual_cut(plan(),models=[],render=lambda *_:self.fail("Must not render"),output="never.mp4")
    def test_duplicate_job(self):
        m=Model("local","h3",True,("i2v",),("9:16",),(5,))
        with patch("video_pipeline.probe",return_value=({"height":320,"width":180},5)), patch("video_pipeline.digest",return_value="a"*64), patch("video_pipeline.sampled_pixels",return_value=b"x"*2304), self.assertRaisesRegex(ValueError,"job ID"):
            render_visual_cut(plan(),models=[m],render=lambda *_:{"job_id":"same","path":"unused"},output="never.mp4")
    def test_real_ffmpeg_assembly(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);clips=[]
            for i,c in enumerate(("red","green","blue","yellow","purple")):
                p=root/f"{i}.mp4"
                run("ffmpeg","-v","error","-f","lavfi","-i",f"color=c={c}:s=180x320:r=30:d=5","-c:v","libx264","-pix_fmt","yuv420p",str(p))
                clips.append((p,5))
            with self.assertRaisesRegex(ValueError,"Duplicate clip"):
                assemble([clips[0]]*5,root/"duplicate.mp4",25)
            result=assemble(clips,root/"output.mp4",25)
            self.assertTrue(result["playable_mp4_verified"])
            self.assertFalse(result["visual_qa_verified"])
            self.assertAlmostEqual(result["duration"],25,places=1)
