"""Video-first provider discovery and deterministic routing; never infer availability."""
import os, json, urllib.request, ssl, re
from pathlib import Path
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
    # Phosphene selects a new port after app updates. Reject broken old workers.
    registry=Path.home()/".phosphene/servers"
    ports=[]
    for f in sorted(registry.glob("*.json"),key=lambda x:x.stat().st_mtime,reverse=True):
        try:
            d=json.loads(f.read_text());port=int(d["port"])
            if d.get("app")=="phosphene" and 8930<=port<=8999:ports.append(port)
        except (OSError,ValueError,KeyError,TypeError):continue
    ports=list(dict.fromkeys(ports+[8930,8931,8932]))
    found=[]
    for port in ports:
        base=f"http://127.0.0.1:{port}"
        try:
            info=get_json(base+"/agents/info")
            if info.get("app")!="phosphene":continue
            status=get_json(base+"/status")
            options=get_json(base+"/oneshot/options").get("engines",{})
        except Exception:continue
        if not isinstance(status,dict):continue
        for name,e in info.get("engines",{}).items():
            if name not in ("h3","ltx"):continue
            preset="draft" if name=="h3" else "quick"
            ready=e.get("available") is True and preset in e.get("qualities",[]) and options.get(name,{}).get("available") is True
            if name=="h3":
                durations=tuple(int(x[:-1]) for x in e.get("lengths",[]) if isinstance(x,str) and re.fullmatch(r"\d+s",x))
            else:
                limit=options.get(name,{}).get("part_seconds",0)
                durations=tuple(n for n in (3,5,7,10) if isinstance(limit,(int,float)) and n<=limit)
            found.append(Model("local",name,ready,("i2v",),("9:16","16:9"),durations,base,
                "" if ready else "engine or base preset unavailable",.8 if name=="h3" else .7,.5,0.0))
        if any(m.available for m in found):break
    return found

def discover_modal():
    from modal_video import Gateway,BASE
    try:
        g=Gateway();doc=g.health()
        rows=doc.get("models",[])
        # The live gateway lists deployed models, not warmed GPUs. Durations
        # use the gateway's documented five-second default, not guessed ranges.
        return [Model("modal",m["id"],True,tuple(m["modes"]),("9:16",),(5,),g.base,
                      "Gateway online; GPU verified only after job completion",.8 if m["id"]=="h3" else .75,.7,.6)
                for m in rows if m.get("id") in ("h3","wan") and "i2v" in m.get("modes",[])]
    except Exception as e:
        return [Model("modal","catalog",False,endpoint=BASE,reason=f"{type(e).__name__}: {e}")]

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
