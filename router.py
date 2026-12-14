"""Video-first provider discovery and deterministic routing; never infer availability."""
import os, json, urllib.request, ssl
from dataclasses import dataclass, asdict
from concurrent.futures import ThreadPoolExecutor

@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    available: bool
    modes: tuple = ()
    aspects: tuple = ()
    durations: tuple = ()
    endpoint: str = ""
    reason: str = ""
    quality: float = 0.0
    speed: float = 0.0
    cost: float = 0.0

def get_json(url, token="", timeout=3):
    headers = {"Accept":"application/json"}
    if token: headers["Authorization"] = "Bearer " + token
    context = ssl.create_default_context()
    ca = os.getenv("MODAL_CA_FILE") or ("/opt/homebrew/etc/ca-certificates/cert.pem" if os.path.isfile("/opt/homebrew/etc/ca-certificates/cert.pem") else "")
    if ca:
        context.load_verify_locations(cafile=ca)
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout, context=context) as r:
        return json.load(r)

def discover_local():
    found=[]
    for port in (8931,8932):
        base=f"http://127.0.0.1:{port}"
        try: info=get_json(base+"/agents/info")
        except Exception: continue
        for name, e in info.get("engines",{}).items():
            if name not in ("h3","ltx"): continue
            # The safe base preset only; advertised addons do not prove installation.
            preset = "draft" if name=="h3" else "quick"
            ready=bool(e.get("available")) and preset in e.get("qualities",[])
            durations=tuple(int(x[:-1]) for x in e.get("lengths",[]) if isinstance(x,str) and x.endswith("s") and x[:-1].isdigit()) if name=="h3" else ()
            found.append(Model("local",name,ready,("i2v",),("9:16","16:9"),durations,base,
                               "" if ready else "engine or base preset unavailable",0.8 if name=="h3" else 0.7,0.5,0.0))
    return found

def discover_modal():
    base=os.getenv("MODAL_VIDEO_URL","https://emilalvaroserrano--eburon-media-api.us-east.modal.run").rstrip("/")
    token=os.getenv("MODAL_VIDEO_TOKEN","")
    path=os.getenv("MODAL_VIDEO_CATALOG_PATH","/models")
    try:
        data=get_json(base+path, token)
        rows=data if isinstance(data,list) else data.get("models",[])
        if not isinstance(rows,list): raise ValueError("catalog must be a list")
        out=[]
        for x in rows:
            if not isinstance(x,dict) or not isinstance(x.get("id"),str): continue
            # Require explicit capabilities and ready state rather than guessing.
            modes=tuple(x.get("modes",[])); aspects=tuple(x.get("aspects",[]))
            durations=tuple(float(v) for v in x.get("durations",[]) if isinstance(v,(int,float)) and v>0)
            ready=x.get("available") is True and bool(modes and aspects and durations)
            out.append(Model("modal",x["id"],ready,modes,aspects,durations,base,
                "" if ready else "unverified capabilities or availability",
                float(x.get("quality_score",0)),float(x.get("speed_score",0)),float(x.get("cost_score",1))))
        if not out: raise ValueError("no compatible model descriptors")
        return out
    except Exception as e:
        return [Model("modal","catalog",False,endpoint=base,reason=f"{type(e).__name__}: {e}")]

def discover():
    with ThreadPoolExecutor(max_workers=2) as pool:
        local = pool.submit(discover_local)
        cloud = pool.submit(discover_modal)
        return [*local.result(), *cloud.result()]

def select(models, *, mode, aspect, seconds, provider="auto", model="auto", profile="balanced", allow_cloud=False):
    if not 0<seconds<=60: raise ValueError("invalid shot duration")
    if profile not in ("balanced","quality","speed"): raise ValueError("invalid profile")
    candidates=[]
    for m in models:
        if not m.available or (m.provider=="modal" and not allow_cloud): continue
        if provider!="auto" and m.provider!=provider: continue
        if model!="auto" and m.name!=model: continue
        if mode not in m.modes or aspect not in m.aspects: continue
        # Unknown duration support is intentionally ineligible until verified.
        if not m.durations or not any(d>=seconds for d in m.durations): continue
        q,s,c={"balanced":(0.5,0.35,0.15),"quality":(0.75,0.2,0.05),"speed":(0.25,0.65,0.1)}[profile]
        score=q*m.quality+s*m.speed-c*m.cost
        candidates.append((score,m))
    if not candidates: raise RuntimeError("No verified compatible model; rendering blocked")
    return sorted(candidates,key=lambda x:(-x[0],x[1].provider,x[1].name,x[1].endpoint))[0][1]

if __name__=="__main__":
    print(json.dumps([asdict(m) for m in discover()],indent=2))
