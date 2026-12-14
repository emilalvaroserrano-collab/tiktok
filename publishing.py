"""TikTok Direct Post request contract; no automatic network calls."""
from dataclasses import dataclass
from urllib.parse import urlsplit

CREATOR_INFO = "https://open.tiktokapis.com/v2/post/publish/creator_info/query/"
DIRECT_POST = "https://open.tiktokapis.com/v2/post/publish/video/init/"
POST_STATUS = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"

@dataclass(frozen=True)
class PublishJob:
    owner_id: str
    creator_id: str
    asset_sha256: str
    video_url: str
    duration_seconds: float
    caption: str
    privacy_level: str
    consent: bool = False
    playable_verified: bool = False
    synthetic_content: bool = True
    disable_comment: bool = True
    disable_duet: bool = True
    disable_stitch: bool = True
    own_brand: bool = False
    third_party_brand: bool = False

def direct_post_payload(job, *, authenticated_owner_id, authenticated_creator_id,
                        creator_info, audited, verified_host):
    if not job.owner_id or not job.creator_id or (job.owner_id, job.creator_id) != (
            authenticated_owner_id, authenticated_creator_id):
        raise PermissionError("Account ownership mismatch")
    if not job.consent or not job.playable_verified:
        raise PermissionError("Exact asset must be previewed, authorized and verified")
    if len(job.asset_sha256) != 64 or any(c not in "0123456789abcdef" for c in job.asset_sha256):
        raise ValueError("Verified asset digest required")
    if not 20 <= job.duration_seconds <= min(30, creator_info["max_video_post_duration_sec"]):
        raise ValueError("Unsupported duration")
    if job.privacy_level not in creator_info["privacy_level_options"]:
        raise ValueError("Creator privacy selection unavailable")
    if not audited and job.privacy_level != "SELF_ONLY":
        raise PermissionError("Unaudited clients are private only")
    url = urlsplit(job.video_url)
    if not verified_host or url.scheme != "https" or url.netloc != verified_host or url.username:
        raise ValueError("Use a verified HTTPS storage domain")
    return {"post_info": {"title": job.caption, "privacy_level": job.privacy_level,
                          "disable_comment": job.disable_comment or creator_info.get("comment_disabled", False),
                          "disable_duet": job.disable_duet or creator_info.get("duet_disabled", False),
                          "disable_stitch": job.disable_stitch or creator_info.get("stitch_disabled", False),
                          "is_aigc": job.synthetic_content,
                          "brand_organic_toggle": job.own_brand,
                          "brand_content_toggle": job.third_party_brand},
            "source_info": {"source": "PULL_FROM_URL", "video_url": job.video_url}}

def publishing_state(status):
    return {"PUBLISH_COMPLETE":"published", "FAILED":"failed",
            "SEND_TO_USER_INBOX":"draft_delivered"}.get(status, "processing")
