# Video First

Independent video-first, mobile-first product showcase studio. Framecraft-V4 is
unchanged. The local worker accepts a topic, product description, one to four
reference images, and an optional script. It generates product analysis and
distinct shot prompts, renders independent keyframes and video clips, rejects
duplicate jobs and near-identical frames, and validates the final portrait MP4.
Narration is an optional post-production extension, not a rendering gate.

## Local run

    python3 -m unittest -q
    npm run build
    python3 studio_server.py --port 8770

The local UI uses a loopback worker, port 8770. It is also accessible through
the private Tailscale Serve address on the owner's Mac. Proxy requests must
match the configured VIDEO_FIRST_TAILSCALE_OWNER identity, or use an explicitly
configured worker bearer token. No public Funnel is configured. This is
currently a single-owner workspace, not a multi-tenant SaaS.

## Production defaults

Hands-only raw photorealistic UGC, optional natural presenter movement,
9:16 / 1080x1920 / 30 FPS, 25 seconds (20-30 allowed), three independent
variants. Storyboards target seamless loops, but semantic/loop QA remains
unverified. Native provider audio is retained, missing audio is filled with
silence. No fabricated Foley or narration is added by the worker.

Local Ollama is the default; OpenRouter and OpenCode are selectable for
text generation, OpenRouter and Ollama for vision. The existing protected
local OpenRouter key and OpenCode credentials are used when present.
OpenRouter inference passed; OpenCode catalog access and session creation
work, but the tested free inference returned a provider error.

Phosphene discovery uses the server registry and checks status plus engine
capability endpoints. Current healthy local endpoint: 8930 (H3 and LTX).
The old 8931 worker is ignored without modifying it. Modal proxy credentials
are read from the environment or the existing protected HostedVidgen token
file. Eburon Media uses its authenticated /health, /v1/generations,
/v1/jobs/{id} and /v1/results/{id} contract. A real Wan T2V smoke render
succeeded: 480x832, 121 frames, 24 FPS, 5.041667 seconds, H.264.
The sample is stored in smoke/modal-native.mp4, excluded from Git, and
displayed separately in Productions. Real full product I2V generation and
end-to-end loop/identity verification are not yet validated. Modal currently
uses local reference-conditioned keyframes and documented five-second
generation duration. Auto cloud use must be explicitly enabled.

## Vercel configuration

Static responsive frontend in public/, serverless bridge in api/worker.js.
Build command: npm run build. Output directory: public. Vercel must be able
to reach a separately authenticated HTTPS worker; a private Tailnet URL alone
does not establish public Vercel-to-worker connectivity.

Required Vercel server-only variables:
VIDEO_FIRST_ACCESS_TOKEN, VIDEO_FIRST_WORKER_TOKEN, VIDEO_FIRST_WORKER_URL.
Set VIDEO_FIRST_PUBLIC_URL on the worker for usable signed media URLs in
remote browser sessions. Video renders run in persistent Mac/Modal workers,
not Vercel functions. See .env.example. Do not commit secrets.

TikTok username and account status are in Settings. The Vercel OAuth start
and callback endpoints use state verification and server-side encrypted
token storage. Set TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET,
TIKTOK_REDIRECT_URI (registered HTTPS /api/tiktok/callback), and a separate
TIKTOK_TOKEN_ENCRYPTION_KEY of at least 32 characters. Live OAuth credentials
and scopes have not been validated. TikTok posting/scheduling remains
unimplemented beyond publishing validation; each actual post needs creator
consent, valid privacy/disclosure settings and TikTok-approved permissions.
No public release, GitHub push, or Vercel deployment has been performed.

## Verification

30 automated tests passed, including synthetic MP4 assembly and duplicate
decoded-frame detection. Chromium mobile (390x844) and desktop (1440x900)
loaded the actual Modal sample and Settings with no JS errors or horizontal
overflow. Local and private Tailnet sample playback returned HTTP 206.

## Gemini Developer API
Gemini is selectable for vision and text after configuration. The adapter only
allows documented free-tier candidates gemini-3.8-flash and gemini-3.5-flash-lite
and intersects them with the authenticated model catalog. Use a project with
no billing attached and verify its Free tier in Google AI Studio. Store the
key in ~/.config/framecraft/gemini.key (mode 0600) or GEMINI_API_KEY. Set
GEMINI_FREE_TIER_CONFIRMED=true or create ~/.config/framecraft/gemini-free-tier
(mode 0600, content true) only after confirming that project. The flag is an
owner assertion, not an independent billing check; never attach billing to
that key/project while using this setting. No grounding, paid tools or paid
model fallback are enabled. Without a key or confirmation, Gemini is disabled.
