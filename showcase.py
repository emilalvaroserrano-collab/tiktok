"""Video-first TikTok showcase policy and stage prompts."""
from dataclasses import dataclass, asdict
import json
from pathlib import Path

@dataclass(frozen=True)
class Showcase:
    duration_seconds: int = 25
    aspect: str = "9:16"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    auto_render: bool = True
    narration_enabled: bool = False
    music_enabled: bool = False
    style: str = "photorealistic raw smartphone UGC"
    default_mode: str = "hands_only"
    seamless_loop: bool = True
    variant_count: int = 3
    def validate_mode(self, mode):
        if mode not in ("hands_only", "presenter_demo"):
            raise ValueError("Unsupported showcase mode")
        return mode
    def __post_init__(self):
        self.validate_mode(self.default_mode)
        if not self.seamless_loop or not 1 <= self.variant_count <= 10:
            raise ValueError("Loop required and variant count must be 1–10")
        if not 20 <= self.duration_seconds <= 30:
            raise ValueError("Product showcase requires 20–30 seconds; prefer 20–25")
        if (self.aspect,self.width,self.height,self.fps)!=("9:16",1080,1920,30):
            raise ValueError("TikTok delivery must be portrait 1080x1920 at 30 fps")

PIPELINE=("product_analysis","visual_storyboard","shot_prompts","video_generation","clip_validation","mp4_assembly","playback_validation","visual_timeline","visual_qa","optional_narration","natural_audio_mix","final_validation")

AGENTS=json.loads((Path(__file__).resolve().parent/"agent_config.json").read_text())

def postproduction_allowed(stage, *, playable_mp4_verified):
    return stage not in ("visual_timeline","visual_qa","optional_narration","natural_audio_mix") or playable_mp4_verified is True

def validate_cues(cues, duration):
    for c in cues:
        if not 0 <= c["start"] < c["end"] <= duration:
            raise ValueError("Audio cue outside measured video timeline")
        if c.get("source") not in ("foley","ambience","native"):
            raise ValueError("Unsupported default UGC audio source")
        if not -60 <= c.get("gain_db",-18) <= 0:
            raise ValueError("Invalid gain")
    return cues

if __name__=="__main__":
    print(json.dumps({"profile":asdict(Showcase()),"pipeline":PIPELINE,"agents":AGENTS},indent=2))
