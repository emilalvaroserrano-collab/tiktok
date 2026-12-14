"""Independent UGC variant planning; no renderer or posting side effects."""
from dataclasses import dataclass, asdict
from showcase import Showcase

ANGLES = ("immediate_reveal", "tactile_details", "practical_demo",
          "side_profile", "packaging_to_use", "natural_rotation",
          "material_closeup", "everyday_context", "feature_focus", "alternate_view")

@dataclass(frozen=True)
class Variant:
    variant_id: str
    mode: str
    creative_angle: str
    duration_seconds: int
    storyboard_required: bool = True
    independent_render: bool = True
    loop_required: bool = True

def plan_variants(profile: Showcase, *, campaign_id: str, mode=None):
    if not campaign_id.strip():
        raise ValueError("Campaign ID required")
    mode = profile.validate_mode(mode or profile.default_mode)
    return [asdict(Variant(f"{campaign_id}-v{i+1:02d}", mode, angle,
                           profile.duration_seconds))
            for i, angle in enumerate(ANGLES[:profile.variant_count])]

def validate_unique_assets(variants):
    """Worker must supply SHA-256 of each completed export; visual QA is separate."""
    hashes = [v.get("sha256") for v in variants]
    if any(not isinstance(h, str) or len(h) != 64 or
           any(c not in "0123456789abcdef" for c in h) for h in hashes):
        raise ValueError("Verified export hashes required")
    if len(set(hashes)) != len(hashes):
        raise ValueError("Duplicate export")
    return True
