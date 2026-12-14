"""OpenCode server text-only adapter, restricted to zero-cost connected models."""
import base64, json, os, re, time, urllib.request, urllib.error, urllib.parse
from decimal import Decimal, InvalidOperation

PROVIDER_IDS={"openrouter","opencode","opencode-zen","opencode_zen"}

def zero_cost(model):
    cost=model.get("cost")
    tiers=cost if isinstance(cost,list) else [cost]
    if not tiers or any(not isinstance(t,dict) or not all(k in t and t[k] is not None for k in ("input","output")) for t in tiers):
        return False
    # Check all numeric price fields, including nested cache/tier pricing.
    def prices(obj):
        for v in obj.values():
            if isinstance(v,dict):
                yield from prices(v)
            elif v is not None:
                yield Decimal(str(v))
    try:
        values=[v for tier in tiers for v in prices(tier)]
        return bool(values) and all(x.is_finite() and x==0 for x in values)
    except (InvalidOperation,ValueError,TypeError):
        return False

class OpenCodeGateway:
    def __init__(self,base,password,opener):
        u=urllib.parse.urlsplit(base)
        if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError("OpenCode requires a configured HTTPS endpoint")
        self.base=base.rstrip("/")
        if not self.base.endswith("/api"):
            self.base+="/api"
        self.opener=opener
        username=os.environ.get("OPENCODE_USERNAME","opencode")
        self.auth="Basic "+base64.b64encode((username+":"+password).encode()).decode()
        self.allowed=set()
        self.api_version=1
        self.location=None

    def call(self,path,body=None,method=None):
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request(self.base+path,data=data,method=method,headers={
            "Authorization":self.auth,"Content-Type":"application/json","Accept":"application/json"})
        try:
            with self.opener.open(req,timeout=30) as r:
                raw=r.read(16*1024*1024+1)
                if len(raw)>16*1024*1024:
                    raise ValueError("OpenCode response too large")
                if not raw.strip():
                    return None
                try:
                    return json.loads(raw)
                except ValueError:
                    raise ValueError("OpenCode returned non-JSON; check API prefix") from None
        except urllib.error.HTTPError as e:
            raise ValueError(f"OpenCode HTTP {e.code}; verify server credentials and endpoint") from None
        except (urllib.error.URLError,TimeoutError):
            raise ValueError("OpenCode connection failed") from None

    def models(self):
        data=self.call("/provider")
        if not isinstance(data,dict):raise ValueError("Unexpected OpenCode provider catalog")
        if isinstance(data.get("data"),list):
            return self.models_v2(data)
        if not isinstance(data.get("all"),list) or not isinstance(data.get("connected"),list):
            raise ValueError("Unexpected OpenCode provider catalog")
        self.api_version=1
        connected=set(data["connected"])
        items=[]
        for p in data["all"]:
            pid=p.get("id")
            if pid not in PROVIDER_IDS or pid not in connected:
                continue
            for mid,m in p.get("models",{}).items():
                if not isinstance(m,dict) or m.get("status") in ("deprecated","disabled") or not zero_cost(m):
                    continue
                modalities=m.get("modalities",{})
                output=modalities.get("output",[]) if isinstance(modalities,dict) else []
                if output and "text" not in output:
                    continue
                mid=m.get("id") or mid
                if not isinstance(mid,str) or not mid or len(mid)>250:
                    continue
                items.append({"id":pid+"/"+mid,"label":("OpenRouter" if pid=="openrouter" else "OpenCode Zen")+" · "+str(m.get("name") or mid),"tier":"free"})
        items=sorted({m["id"]:m for m in items}.values(),key=lambda m:m["id"].casefold())
        self.allowed={m["id"] for m in items}
        if not items:
            raise ValueError("No confirmed zero-cost connected OpenRouter/Zen models; paid and unknown prices excluded")
        return items

    def models_v2(self,data):
        self.api_version=2
        self.location=data.get("location")
        connected={p.get("id") for p in data["data"] if isinstance(p,dict) and p.get("activation")=="enabled" and p.get("id") in PROVIDER_IDS}
        catalog=self.call("/model")
        if not isinstance(catalog,dict) or not isinstance(catalog.get("data"),list):
            raise ValueError("Unexpected OpenCode model catalog")
        if self.location and catalog.get("location")!=self.location:
            raise ValueError("OpenCode provider/model location mismatch")
        items=[]
        for m in catalog["data"]:
            if not isinstance(m,dict):continue
            pid=m.get("providerID");mid=m.get("modelID")
            if pid not in connected or m.get("enabled") is not True or m.get("status") not in ("active","beta") or m.get("type")!="chat" or not zero_cost(m):continue
            cap=m.get("capabilities",{})
            if not isinstance(cap,dict) or "text" not in cap.get("input",[]) or "text" not in cap.get("output",[]):continue
            if not isinstance(mid,str) or not mid or len(mid)>250:continue
            items.append({"id":pid+"/"+mid,"label":("OpenRouter" if pid=="openrouter" else "OpenCode Zen")+" · "+str(m.get("name") or mid),"tier":"free"})
        items=sorted({m["id"]:m for m in items}.values(),key=lambda m:m["id"].casefold())
        self.allowed={m["id"] for m in items}
        if not items:raise ValueError("No confirmed zero-cost enabled OpenRouter/Zen text models")
        return items

    def chunks_v2(self,model,system,prompt,structured):
        pid,mid=model.split("/",1)
        selected={"providerID":pid,"id":mid}
        deny=[{"action":"*","resource":"*","effect":"deny"}]
        body={"title":"Framecraft text generation","model":selected,"permissions":deny}
        if self.location:body["location"]=self.location
        envelope=self.call("/session",body)
        session=envelope.get("data",{}) if isinstance(envelope,dict) else {}
        sid=session.get("id","") if isinstance(session,dict) else ""
        if not re.fullmatch(r"[A-Za-z0-9_-]+",sid):raise ValueError("OpenCode v2 session creation failed")
        route="/session/"+urllib.parse.quote(sid,safe="")
        finished=False;submitted=False
        try:
            envelope=self.call(route)
            current=envelope.get("data",{}) if isinstance(envelope,dict) else {}
            # Do not send prompts unless the server confirms both permissions and exact model.
            if current.get("permissions")!=deny:
                raise ValueError("OpenCode v2 did not confirm deny-all permissions; generation stopped")
            chosen=current.get("model")
            if not isinstance(chosen,dict) or (chosen.get("providerID")!=pid or (chosen.get("id") or chosen.get("modelID"))!=mid):
                raise ValueError("OpenCode v2 did not confirm selected free model; generation stopped")
            instruction="Text generation only. Do not invoke tools, read or modify files, run commands, or delegate tasks."
            if structured:instruction+=" Return only the requested valid JSON object."
            text=instruction+"\n\nWRITER INSTRUCTIONS:\n"+system+"\n\nCREATIVE INPUT:\n"+prompt
            submitted=True
            self.call(route+"/prompt",{"text":text,"files":[],"agents":[],"skills":[]})
            end=time.monotonic()+600;emitted=""
            while time.monotonic()<end:
                response=self.call(route+"/message?limit=20&order=desc")
                msgs=response.get("data") if isinstance(response,dict) else None
                if not isinstance(msgs,list):raise ValueError("Unexpected OpenCode v2 message response")
                assistants=[m for m in msgs if isinstance(m,dict) and m.get("type")=="assistant"]
                if assistants:
                    msg=assistants[0];parts=msg.get("content",[])
                    chosen=msg.get("model")
                    if not isinstance(chosen,dict) or (chosen.get("providerID")!=pid or (chosen.get("id") or chosen.get("modelID"))!=mid):
                        raise ValueError("OpenCode v2 response model does not match the selected free model")
                    if msg.get("error"):
                        error=msg["error"]
                        if isinstance(error,dict) and (error.get("status")==429 or error.get("type")=="provider.free-limit"):
                            raise ValueError("OpenCode upstream "+pid+" HTTP 429: free model quota exhausted")
                        raise ValueError("OpenCode upstream "+pid+" generation failed")
                    if not isinstance(parts,list) or any(not isinstance(x,dict) or x.get("type")=="tool" for x in parts):
                        raise ValueError("OpenCode v2 attempted a tool invocation or returned invalid content")
                    current="".join(x.get("text","") for x in parts if x.get("type")=="text" and isinstance(x.get("text"),str))
                    if len(current)>8_000_000 or not current.startswith(emitted):raise ValueError("Invalid or revised OpenCode v2 stream")
                    if len(current)>len(emitted):
                        delta=current[len(emitted):];emitted=current;yield delta
                    if msg.get("time",{}).get("completed"):
                        if not emitted.strip():raise ValueError("OpenCode v2 returned no text")
                        finished=True;return
                time.sleep(.6)
            raise ValueError("OpenCode v2 generation timed out")
        finally:
            if submitted and not finished:
                try:self.call(route+"/interrupt",{})
                except (ValueError,OSError):pass

    def chunks(self,model,system,prompt,structured=False):
        # Revalidate pricing before each inference; never fall back to a paid model.
        self.models()
        if model not in self.allowed:
            raise ValueError("OpenCode free-only policy rejected the selected model")
        if self.api_version==2:
            yield from self.chunks_v2(model,system,prompt,structured)
            return
        pid,mid=model.split("/",1)
        deny=[{"permission":"*","pattern":"*","action":"deny"}]
        session=self.call("/session",{"title":"Framecraft text generation","permission":deny})
        sid=session.get("id","") if isinstance(session,dict) else ""
        if not re.fullmatch(r"[A-Za-z0-9_-]+",sid):
            raise ValueError("OpenCode session creation failed")
        route="/session/"+urllib.parse.quote(sid,safe="")
        finished=False
        try:
            # Require the server to acknowledge the deny-all session policy before prompting.
            rules=session.get("permission") or (self.call(route) or {}).get("permission")
            if not isinstance(rules,list) or not any(isinstance(x,dict) and all(x.get(k)==v for k,v in deny[0].items()) for x in rules):
                raise ValueError("OpenCode did not confirm tool restrictions; generation stopped")
            guard="\nText generation only. Do not invoke tools, read or modify files, run commands, or delegate tasks."
            if structured:
                guard+=" Return only the requested valid JSON object."
            self.call(route+"/prompt_async",{"model":{"providerID":pid,"modelID":mid},
                "system":system+guard,"parts":[{"type":"text","text":prompt}]})
            end=time.monotonic()+600
            emitted=""
            while time.monotonic()<end:
                msgs=self.call(route+"/message")
                if not isinstance(msgs,list):
                    raise ValueError("Unexpected OpenCode message response")
                assistants=[m for m in msgs if isinstance(m,dict) and m.get("info",{}).get("role")=="assistant"]
                if assistants:
                    msg=assistants[-1]; info=msg["info"]; parts=msg.get("parts",[])
                    if info.get("error"):
                        raise ValueError("OpenCode generation failed; check free quota and model availability")
                    if (info.get("providerID") not in (None,pid) or info.get("modelID") not in (None,mid)):
                        raise ValueError("OpenCode switched models; generation stopped")
                    if any(p.get("type")=="tool" for p in parts):
                        raise ValueError("OpenCode attempted a tool invocation; generation stopped")
                    current="".join(p.get("text","") for p in parts if p.get("type")=="text" and not p.get("synthetic"))
                    if len(current)>8_000_000 or not current.startswith(emitted):
                        raise ValueError("Invalid or revised OpenCode stream")
                    if len(current)>len(emitted):
                        delta=current[len(emitted):]; emitted=current; yield delta
                    if info.get("time",{}).get("completed"):
                        if not emitted.strip():
                            raise ValueError("OpenCode returned no text")
                        finished=True
                        return
                time.sleep(0.6)
            raise ValueError("OpenCode generation timed out")
        finally:
            if not finished:
                try: self.call(route+"/abort",{})
                except (ValueError,OSError): pass
