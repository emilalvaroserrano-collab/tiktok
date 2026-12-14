"""Video-first TikTok showcase policy and stage prompts."""
from dataclasses import dataclass, asdict
import json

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

PIPELINE=("product_analysis","visual_storyboard","shot_prompts","video_generation","clip_validation","mp4_assembly","playback_validation","visual_timeline","optional_narration","natural_audio_mix","final_validation")

AGENTS={
 "product_analysis":{"model":"gemma4:26b-mlx","system":"Study the supplied product images, description and optional script. Separate observed features from supplied claims and unknowns. Lock visible shape, color, branding and materials. Never invent specifications or benefits.","example":{"observed":"black plastic bottle with white cap","unknown":"capacity and performance"}},
 "visual_storyboard":{"model":"gemma4:26b-mlx","system":"Create distinct product showcase beats for a 20–25 second portrait smartphone UGC video, never over 30 seconds. Hook with a real product action; show actual supported features and end mid-action at a position and motion compatible with the opening. Use natural cuts only when useful; prioritize coherent motion and near one-take presenter demos. Do not write narration or spoken dialogue yet.","example":{"start":0,"end":3,"action":"hand lifts the actual product from a tabletop","cut":"hard_cut"}},
 "shot_prompts":{"model":"gemma4:26b-mlx","system":"Write only one shot at a time, using the product reference. Specify actual action, camera distance, angle, handheld micro-movement, autofocus, practical lighting, realistic contact, textures and duration. Native portrait 9:16. No CGI look, floating graphics, invented labels, narration or future scene actions.","example":{"action":"turn the product slightly toward window light","camera":"handheld smartphone close-up","sound":"quiet finger contact and room tone"}},
 "visual_timeline":{"model":"qwen3.5:4b","system":"Inspect frames from the assembled playable MP4 with their measured timestamps. Report visible actions only, with uncertainty for unclear details. Never infer an intended storyboard action happened.","example":{"start":0,"end":3,"observed":"hand lifts the product"}},
 "narration":{"model":"gemma4:26b-mlx","system":"Optional post-production only. Use verified rendered timeline and supplied factual claims. Fit the actual clip duration, preserve pauses, and do not describe events absent from the footage.","example":{"start":0,"end":3,"text":"Take a closer look."}},
 "natural_audio":{"model":"qwen3.5:4b","system":"Create an optional Foley and ambience cue sheet only after playable MP4 validation, using observed actions and actual timestamps. Preserve good native audio; supplement only missing sounds. Use quiet room tone, packaging rustle, contact taps, device clicks or ordinary movement only when supported by the footage. Respect distance and acoustics. No background music by default, cinematic impacts, artificial whooshes, exaggerated bass, fake speech or fabricated product operation. Keep silence when appropriate. Output timed cues, not claims that sound was generated.","example":{"start":1.2,"end":1.5,"sound":"soft plastic contact on wooden table","gain_db":-18,"source":"foley"}}
}


# Derived from the two user-supplied TikTok reference videos (sampled frames).
REFERENCE_PATTERNS = {
    "hands_only": {"source_seconds": 19.596, "beats": ["closed package and immediate reveal", "lift and turn the product in hand", "close-up of visible surface and precise details", "show side and bottom geometry", "final natural hand-held product view"]},
    "presenter_demo": {"source_seconds": 63.2, "beats": ["present product at chest height", "show supported fastening or strap", "open visible compartment", "demonstrate supported use", "show product worn or used in context"]}
}
AGENTS["visual_storyboard"]["system"] += " Default to hands-only; use a presenter only when wearing or demonstrating the product genuinely benefits from it. Presenter-led mode uses natural continuous movement, no split screens, no unrelated cutaways. Use the reference patterns as pacing guidance, not mandatory actions. Compress to 20–25 seconds, default 25; maximum 30. Each beat must reveal a new observable feature or use. Use fresh compositions for distinct beats; continuous shots are permitted for intentional motion, never repeat an action to fill time. Start abruptly mid-action and close on matching motion, framing and ambience for an invisible loop. Never claim untested product performance."
AGENTS["shot_prompts"]["system"] += " Match ordinary phone-camera product footage: accessible domestic tabletop or room, natural exposure and focus changes, restrained handheld movement, believable hand scale, grip, contact and object weight. Use natural continuous movement or purposeful cuts between details, never split screens. Match the last and first frames in camera position, product pose, direction of motion and lighting. Keep visible geometry, openings, controls, seams, logo and color consistent with supplied images; do not invent hidden features. Avoid glossy studio-ad effects, slow-motion spectacle and excessive camera motion. Describe only the current shot."

def postproduction_allowed(stage, *, playable_mp4_verified):
    return stage not in ("visual_timeline","optional_narration","natural_audio_mix") or playable_mp4_verified is True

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
