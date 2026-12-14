import unittest
from dataclasses import replace
from showcase import Showcase
from variants import plan_variants, validate_unique_assets
from publishing import PublishJob, direct_post_payload, publishing_state

class Tests(unittest.TestCase):
    def test_variant_defaults(self):
        p = Showcase()
        v = plan_variants(p, campaign_id="campaign")
        self.assertEqual(len(v), 3)
        self.assertEqual(len({x["creative_angle"] for x in v}), 3)
        self.assertTrue(all(x["mode"]=="hands_only" and x["loop_required"] and x["independent_render"] for x in v))
    def test_presenter(self):
        self.assertEqual(plan_variants(Showcase(), campaign_id="x", mode="presenter_demo")[0]["mode"], "presenter_demo")
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            validate_unique_assets([{"sha256":"a"*64}]*2)
        self.assertTrue(validate_unique_assets([{"sha256":"a"*64},{"sha256":"b"*64}]))
    def test_invalid_profile(self):
        for kw in ({"seamless_loop":False},{"variant_count":0},{"default_mode":"split"}):
            with self.assertRaises(ValueError): Showcase(**kw)
    def test_publish_gates(self):
        j = PublishJob("u","c","a"*64,"https://media.example.com/video.mp4",25,"Product demo","SELF_ONLY",True,True)
        args = dict(authenticated_owner_id="u",authenticated_creator_id="c",creator_info={"max_video_post_duration_sec":60,"privacy_level_options":["SELF_ONLY","PUBLIC_TO_EVERYONE"]},audited=False,verified_host="media.example.com")
        self.assertTrue(direct_post_payload(j,**args)["post_info"]["is_aigc"])
        for bad in (replace(j,consent=False),replace(j,playable_verified=False),replace(j,owner_id="other"),replace(j,privacy_level="PUBLIC_TO_EVERYONE"),replace(j,video_url="https://evil.example/video.mp4")):
            with self.assertRaises((PermissionError,ValueError)): direct_post_payload(bad,**args)
    def test_status(self):
        self.assertEqual(publishing_state("PUBLISH_COMPLETE"),"published")
        self.assertEqual(publishing_state("PROCESSING_DOWNLOAD"),"processing")
