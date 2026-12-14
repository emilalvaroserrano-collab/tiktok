# Framecraft VideoFirst

Independent repo; Framecraft-V4 remains untouched.

Target pipeline: topic -> visual story -> distinct storyboard beats -> per-shot keyframes and model-specific prompts -> automatic local/Modal routing -> generate and validate each clip -> assemble and lock silent cut -> vision analysis with actual timestamps -> write narration to fit cut -> TTS, captions and SFX -> final MP4 verification. No narration gate before visual assembly.

Current scope: provider discovery and routing foundation only; render adapters, visual QA, assembly, narration and UI remain to implement. Local Phosphene discovery checks engine availability and a base preset. Modal uses an authenticated, explicitly described capability catalog (contract must be mapped to the deployed gateway). No cloud render or API mutation happens during discovery. Cloud execution must be enabled in settings; no silent paid fallback.

Each AI stage will have its own editable model, system prompt, output schema and few-shot examples, with local Ollama default and optional OpenRouter. Provider choice is deterministic, not an LLM claim. Planned UI modes: Auto / Local only / Modal only; model Auto / explicit; speed / balanced / quality. Production model scoring requires measured benchmarks; current scores are illustrative.

Run: python3 -m unittest -v; python3 router.py

### Visual reference calibration
The supplied 19.596-second hands-only phone-case demonstration and 63.2-second presenter-led sling-bag demonstration establish two raw UGC visual patterns. Use their product handling and framing, not the longer reference duration. Both references have portrait 576x1024, 30 fps video and AAC audio. Audio content was not independently assessed; the existing natural-Foley policy remains the target. The reference files themselves are not committed.

### Locked UGC and variant contract
Hands-only is the default. Presenter is an optional natural-motion product demo
(e.g. wearing clothing), without split screen or unrelated cutaways. Abrupt
mid-action openings and matched closing motion create a loop target. Default
three variants (configurable 1–10): each has independent visual planning and
rendering; preserve product identity and raw smartphone style. Export hash
checks reject identical files; perceptual duplicate and loop-seam QA still
need implementation. Narration remains optional and strictly post-assembly.

### TikTok publishing integration foundation
Use OAuth per user, server-side token storage, creator info, per-video preview
and explicit consent, selected privacy and required commercial/AI disclosures,
verified media domain, persistent scheduled queue, idempotency and status polling.
No upload on generation alone. Unaudited clients are private-only; public
posting requires TikTok audit and eligibility. The payload validator is local
only; OAuth, verified consent records, storage, queue, API transport, polling,
Vercel UI and deployment are not implemented yet.
Docs: https://developers.tiktok.com/docs/en/content-sharing-guidelines
