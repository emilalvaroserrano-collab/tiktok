"""Single-owner Video First studio worker. Durable artifacts, authenticated remote API."""
import base64,hashlib,hmac,json,os,re,secrets,subprocess,sys,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from showcase import Showcase, AGENTS
from variants import plan_variants
from video_pipeline import probe,digest
from product_video import save
ROOT=Path(__file__).resolve().parent
JOBS=ROOT/"productions";JOBS.mkdir(exist_ok=True)
WEB=ROOT/"public"
TOKEN=os.getenv("VIDEO_FIRST_WORKER_TOKEN","")
TAIL_OWNER=os.getenv("VIDEO_FIRST_TAILSCALE_OWNER","")
PUBLIC=os.getenv("VIDEO_FIRST_PUBLIC_URL","").rstrip("/")
if PUBLIC and not PUBLIC.startswith("https://"):raise ValueError("Public worker URL must use HTTPS")
if PUBLIC and not TOKEN:raise ValueError("Public worker requires authentication")
SIGN=TOKEN.encode() if TOKEN else secrets.token_bytes(32)
LOCK=threading.Lock()
ACTIVE=set()
CACHE={}
def read(path,default=None):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return default
def safeid(v):return isinstance(v,str) and bool(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",v))
def jobroot(j):return JOBS/j
def signed_url(j,v,sha):
    p=f"/media/{j}/{v}/{sha}.mp4"
    e=int(time.time())+3600
    sig=hmac.new(SIGN,f"{p}:{e}".encode(),hashlib.sha256).hexdigest()
    return f"{PUBLIC}{p}?expires={e}&sig={sig}"
def verified(vroot):
    d=read(vroot/"status.json",{})
    p=vroot/"visual_cut.mp4"
    if d.get("playable_mp4_verified") is not True or not p.is_file():return None
    key=(str(p),p.stat().st_size,p.stat().st_mtime_ns,d.get("sha256"))
    if key not in CACHE:
        try:
            s,seconds=probe(p)
            if s["codec_name"]!="h264" or (s["width"],s["height"])!=(1080,1920) or not 20<=seconds<=30.15 or digest(p)!=d.get("sha256"):return None
            CACHE[key]=True
        except Exception:return None
    return d
def describe(j):
    r=jobroot(j);m=read(r/"campaign.json")
    if not m:return None
    status=read(r/"campaign_status.json",{"status":"interrupted"})
    if status.get("status") in ("queued","running") and j not in ACTIVE:status={"status":"interrupted","error":"Worker stopped before completion"}
    variants=[]
    for x in m["variants"]:
        v=x["variant_id"];vr=r/v
        st=read(vr/"status.json",{})
        d=verified(vr)
        item={**x,"status":st.get("status","pending"),"error":st.get("error"),"storyboard":read(vr/"storyboard.json",[]),"llm_attempts":read(vr/"llm_routes.json",{}).get("attempts",[])}
        if d:item.update(video_url=signed_url(j,v,d["sha256"]),duration=d["duration"],sha256=d["sha256"],playable=True,loop_verified=d.get("loop_verified",False))
        item["postproduction"]=read(vr/"agent_report.json",{})
        item["narration_requested"]=m.get("narration",False)
        item["natural_audio_requested"]=m.get("natural_audio",False)
        item["shots_completed"]=len(list(vr.glob("shot_*/receipt.json"))) if vr.exists() else 0
        variants.append(item)
    return {"id":j,"topic":m["topic"],"created":m["created"],"status":status.get("status"),"error":status.get("error"),"plan_only":m.get("plan_only",False),"provider":m.get("provider","auto"),"allow_cloud":m.get("allow_cloud",False),"variants":variants}
def execute(j,m):
    r=jobroot(j)
    try:
        save(r/"campaign_status.json",{"status":"running"})
        for v in m["variants"]:
            vr=r/v["variant_id"];vr.mkdir()
            args=[sys.executable,"-u",str(ROOT/"product_video.py"),"--topic",m["topic"],"--description",m["description"],"--seconds",str(m["seconds"]),"--mode",m["mode"],"--provider",m["provider"],"--vision-provider",m["vision_provider"],"--vision-model",m["vision_model"],"--llm-provider",m["llm_provider"],"--text-model",m["text_model"],"--angle",v["creative_angle"],"--output-dir",str(vr)]
            if m["allow_cloud"]:args.append("--allow-cloud")
            if m["plan_only"]:args.append("--plan-only")
            if m.get("narration"):args.append("--narration")
            if m.get("natural_audio"):args.append("--natural-audio")
            if m["script"]:args+=["--script-file",str(r/"script.txt")]
            for path in sorted(r.glob("upload_*")):args+=["--image",str(path)]
            with (vr/"worker.log").open("w") as log:
                p=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,cwd=ROOT)
            if p.returncode:raise RuntimeError(read(vr/"status.json",{}).get("error","Render failed; inspect local worker.log"))
            if not m["plan_only"] and not verified(vr):raise RuntimeError("Final output validation failed")
        hashes=[verified(r/v["variant_id"])["sha256"] for v in m["variants"]] if not m["plan_only"] else []
        if len(hashes)!=len(set(hashes)):raise RuntimeError("Duplicate variant exports")
        save(r/"campaign_status.json",{"status":"planned" if m["plan_only"] else "visual_cut_ready"})
    except Exception as e:save(r/"campaign_status.json",{"status":"failed","error":str(e)[:600]})
    finally:
        with LOCK:ACTIVE.discard(j)
def create(data):
    required=("topic","description","vision_model","text_model")
    if any(not isinstance(data.get(k),str) or not data[k].strip() for k in required):raise ValueError("Complete product and model fields")
    if any(len(data[k])>12000 for k in required):raise ValueError("Input too long")
    script=data.get("script","")
    if not isinstance(script,str) or len(script)>12000:raise ValueError("Invalid script")
    profile=Showcase(duration_seconds=int(data.get("seconds",25)),default_mode=data.get("mode","hands_only"),variant_count=int(data.get("variants",3)))
    provider=data.get("provider","auto");vp=data.get("vision_provider","ollama");lp=data.get("llm_provider","ollama")
    if provider not in ("local","modal","auto") or vp not in ("ollama","openrouter","gemini") or lp not in ("ollama","openrouter","opencode","gemini"):raise ValueError("Invalid provider")
    images=data.get("images",[])
    if not isinstance(images,list) or not 1<=len(images)<=4:raise ValueError("One to four product photos required")
    decoded=[]
    for image in images:
        b=base64.b64decode(image,validate=True)
        if not b.startswith(b"\x89PNG\r\n\x1a\n") or len(b)>2*1024*1024:raise ValueError("Expected compressed PNG under 2 MB")
        decoded.append(b)
    j=secrets.token_hex(12)
    with LOCK:
        if ACTIVE:raise RuntimeError("Worker is busy; wait for the active campaign")
        r=jobroot(j);r.mkdir(mode=0o700)
        for i,b in enumerate(decoded):(r/f"upload_{i+1}.png").write_bytes(b)
        (r/"script.txt").write_text(script)
        m={**{k:data[k] for k in required},"script":script,"seconds":profile.duration_seconds,"mode":profile.default_mode,"provider":provider,"vision_provider":vp,"llm_provider":lp,"allow_cloud":data.get("allow_cloud") is True or provider=="modal","plan_only":data.get("plan_only") is True,"narration":data.get("narration") is True,"natural_audio":data.get("natural_audio") is True,"created":time.time(),"variants":plan_variants(profile,campaign_id=j)}
        save(r/"campaign.json",m);save(r/"campaign_status.json",{"status":"queued"});ACTIVE.add(j)
        threading.Thread(target=execute,args=(j,m),daemon=True).start()
    return describe(j)
def retry_render(j,provider):
    """New render campaign using original inputs; preserve old jobs."""
    if not safeid(j):raise ValueError("Invalid campaign ID")
    r=jobroot(j);m=read(r/"campaign.json");status=read(r/"campaign_status.json",{})
    if not m or status.get("status") not in ("failed","planned","interrupted"):raise ValueError("Campaign is not eligible for retry")
    if provider not in ("local","modal"):raise ValueError("Select local or Modal explicitly")
    data={**m,"provider":provider,"allow_cloud":provider=="modal","plan_only":False,
          "variants":len(m["variants"]),"images":[base64.b64encode(p.read_bytes()).decode("ascii") for p in sorted(r.glob("upload_*"))]}
    return create(data)

def smoke_info():
    p=ROOT/"smoke"/"modal-native.mp4"
    if not p.is_file():return {"available":False}
    stream,d=probe(p);sha=digest(p)
    if stream["codec_name"]!="h264" or not 4.8<=d<=5.2 or stream["height"]<=stream["width"]:return {"available":False}
    return {"available":True,"duration":d,"width":stream["width"],"height":stream["height"],"provider":"Modal / Wan","video_url":signed_url("smoke","wan",sha)}

def settings():
    p=ROOT/"private"/"settings.json";d=read(p,{})
    account=read(ROOT/"private"/"tiktok_account.json",{})
    return {"tiktok_handle":d.get("tiktok_handle",""),"tiktok_connected":bool(account.get("open_id")),"publishing_status":"Authorized account connected; posting requires creator consent and approved scopes" if account.get("open_id") else "Connect your TikTok account via OAuth","single_owner":True}
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def reply(self,code,data):
        raw=json.dumps(data,ensure_ascii=False).encode();self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def auth(self):
        if TOKEN:return hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+TOKEN)
        if self.client_address[0] not in ("127.0.0.1","::1"):return False
        forwarded=self.headers.get("X-Forwarded-For") or self.headers.get("Tailscale-User-Login")
        if forwarded:return bool(TAIL_OWNER) and hmac.compare_digest(self.headers.get("Tailscale-User-Login",""),TAIL_OWNER)
        return urlsplit("//"+self.headers.get("Host","")).hostname in ("127.0.0.1","localhost","::1")
    def body(self):
        n=int(self.headers.get("Content-Length","0"))
        if not 0<n<=4*1024*1024:raise ValueError("Request exceeds 4 MB")
        return json.loads(self.rfile.read(n))
    def file(self,p,ctype):
        n=p.stat().st_size;start=0;end=n-1;code=200
        rng=self.headers.get("Range")
        if rng:
            m=re.fullmatch(r"bytes=(\d+)-(\d*)",rng)
            if not m:self.send_error(416);return
            start=int(m[1]);end=min(n-1,int(m[2])) if m[2] else n-1;code=206
            if start>end:self.send_error(416);return
        self.send_response(code);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(end-start+1));self.send_header("Accept-Ranges","bytes")
        self.send_header("X-Content-Type-Options","nosniff")
        if code==206:self.send_header("Content-Range",f"bytes {start}-{end}/{n}")
        self.end_headers()
        with p.open("rb") as f:
            f.seek(start);left=end-start+1
            while left:
                b=f.read(min(left,256*1024))
                if not b:break
                self.wfile.write(b);left-=len(b)
    def do_GET(self):
        u=urlsplit(self.path);path=u.path
        try:
            if path.startswith("/media/"):
                m=re.fullmatch(r"/media/([a-zA-Z0-9_-]+)/([a-zA-Z0-9_-]+)/([a-f0-9]{64})\.mp4",path);q=parse_qs(u.query)
                if not m:raise PermissionError("Invalid media")
                e=int(q.get("expires",["0"])[0]);sig=q.get("sig",[""])[0]
                if e<time.time() or e>time.time()+3700 or not hmac.compare_digest(sig,hmac.new(SIGN,f"{path}:{e}".encode(),hashlib.sha256).hexdigest()):raise PermissionError("Expired or invalid media URL")
                j,v,sha=m.groups()
                if (j,v)==("smoke","wan"):
                    sample=ROOT/"smoke"/"modal-native.mp4"
                    if not sample.is_file() or digest(sample)!=sha or not smoke_info()["available"]:raise PermissionError("Unverified sample")
                    return self.file(sample,"video/mp4")
                d=verified(jobroot(j)/v)
                if not d or sha!=d["sha256"]:raise PermissionError("Unverified media")
                return self.file(jobroot(j)/v/"visual_cut.mp4","video/mp4")
            if path.startswith("/api/"):
                if not self.auth():raise PermissionError("Studio access required")
                if path=="/api/jobs":
                    rows=[describe(p.name) for p in JOBS.iterdir() if p.is_dir() and safeid(p.name) and (p/"campaign.json").is_file()]
                    return self.reply(200,sorted((r for r in rows if r),key=lambda x:x["created"],reverse=True)[:40])
                if path=="/api/sample-references":
                    r=jobroot("686e46d83c3b322cb9c1a51b")
                    photos=[base64.b64encode(p.read_bytes()).decode("ascii") for p in sorted(r.glob("upload_*.png")) if p.is_file() and p.stat().st_size<=2*1024*1024][:4]
                    return self.reply(200,{"images":photos})
                if path=="/api/agents":return self.reply(200,AGENTS)
                if path=="/api/settings":return self.reply(200,settings())
                if path=="/api/smoke":return self.reply(200,smoke_info())
                if path=="/api/providers":
                    from llm_engines import catalog
                    from router import discover
                    from dataclasses import asdict
                    from concurrent.futures import ThreadPoolExecutor
                    def llm(p):
                        try:return {"id":p,"models":catalog(p)}
                        except Exception as e:return {"id":p,"models":[],"error":str(e)[:160] if p=="gemini" else "Provider unavailable"}
                    with ThreadPoolExecutor(max_workers=4) as ex:
                        future=ex.submit(discover);engines=list(ex.map(llm,("ollama","openrouter","opencode","gemini")));video=[asdict(x) for x in future.result()]
                    return self.reply(200,{"llms":engines,"video":video})
                if path.startswith("/api/jobs/") and safeid(path.split("/")[-1]):
                    d=describe(path.split("/")[-1]);return self.reply(200 if d else 404,d or {"error":"Not found"})
                return self.reply(404,{"error":"Not found"})
            files={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","application/javascript"),"/style.css":("style.css","text/css")}
            if path not in files:return self.send_error(404)
            name,ctype=files[path];return self.file(WEB/name,ctype)
        except PermissionError as e:self.reply(401,{"error":str(e)})
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception:self.reply(500,{"error":"Request failed"})
    def do_POST(self):
        try:
            if not self.auth():raise PermissionError("Studio access required")
            origin=self.headers.get("Origin")
            if origin and urlsplit(origin).netloc!=self.headers.get("Host"):raise PermissionError("Origin mismatch")
            d=self.body()
            if self.path=="/api/jobs":return self.reply(202,create(d))
            retry=re.fullmatch(r"/api/jobs/([a-zA-Z0-9_-]{1,80})/render",self.path)
            if retry:return self.reply(202,retry_render(retry[1],d.get("provider")))
            if self.path=="/api/tiktok/account":
                if not TOKEN:raise PermissionError("OAuth account storage requires authenticated worker")
                if not isinstance(d.get("open_id"),str) or not isinstance(d.get("sealed"),str) or len(d["sealed"])>32000:raise ValueError("Invalid encrypted OAuth record")
                p=ROOT/"private";p.mkdir(mode=0o700,exist_ok=True)
                save(p/"tiktok_account.json",{"open_id":d["open_id"],"sealed":d["sealed"],"scope":str(d.get("scope",""))[:300],"expires":d.get("expires")})
                (p/"tiktok_account.json").chmod(0o600)
                return self.reply(200,{"connected":True})
            if self.path=="/api/settings":
                handle=d.get("tiktok_handle","").strip().lstrip("@")
                if handle and not re.fullmatch(r"[A-Za-z0-9_.]{1,24}",handle):raise ValueError("Invalid TikTok username")
                p=ROOT/"private";p.mkdir(mode=0o700,exist_ok=True);save(p/"settings.json",{"tiktok_handle":handle})
                return self.reply(200,settings())
            return self.reply(404,{"error":"Not found"})
        except PermissionError as e:self.reply(401,{"error":str(e)})
        except (ValueError,TypeError,KeyError) as e:self.reply(400,{"error":str(e)[:250]})
        except RuntimeError as e:self.reply(409,{"error":str(e)[:250]})
        except Exception:self.reply(500,{"error":"Request failed"})
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--port",type=int,default=8766);p.add_argument("--host",default="127.0.0.1");a=p.parse_args()
    if a.host not in ("127.0.0.1","::1") and not TOKEN:raise SystemExit("External binding requires VIDEO_FIRST_WORKER_TOKEN")
    print(f"Video First http://{a.host}:{a.port}",flush=True)
    ThreadingHTTPServer((a.host,a.port),Handler).serve_forever()
