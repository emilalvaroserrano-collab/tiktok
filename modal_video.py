"""Eburon Media Modal gateway, authenticated server-side. No credential logging."""
import json, os, re, secrets, time, urllib.request, urllib.error, ssl
from pathlib import Path
from urllib.parse import urlsplit

BASE = "https://emilalvaroserrano--eburon-media-api.us-east.modal.run"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None

def credentials():
    k,s=os.getenv("MODAL_PROXY_KEY",""),os.getenv("MODAL_PROXY_SECRET","")
    if k and s:return k,s
    p=Path.home()/".config/hostedvidgen/proxy-token"
    if p.is_file() and not p.is_symlink() and p.stat().st_uid==os.getuid() and p.stat().st_mode&0o077==0:
        m=re.fullmatch(r'(wk-[A-Za-z0-9_-]+?)[\s:.,/]*(ws-[A-Za-z0-9_-]+)',p.read_text().strip())
        if m:return m[1],m[2]
    raise ValueError("Configure Modal proxy credentials on the worker")

class Gateway:
    def __init__(self,base=None):
        self.base=(base or os.getenv("MODAL_VIDEO_URL",BASE)).rstrip("/")
        u=urlsplit(self.base)
        if u.scheme!="https" or not u.hostname or not u.hostname.endswith(".modal.run") or u.username or u.password or u.query or u.fragment or u.path:
            raise ValueError("Expected an authorized Modal HTTPS endpoint")
        k,s=credentials()
        self.headers={"Modal-Key":k,"Modal-Secret":s}
        ctx=ssl.create_default_context()
        ca=Path("/opt/homebrew/etc/ca-certificates/cert.pem")
        if ca.is_file():ctx.load_verify_locations(cafile=str(ca))
        self.opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    def call(self,path,body=None,extra=None,limit=100*1024*1024):
        try:
            with self.opener.open(urllib.request.Request(self.base+path,data=body,headers={**self.headers,**(extra or {})}),timeout=90) as r:
                data=r.read(limit+1)
                if len(data)>limit:raise ValueError("Modal response too large")
                return data,r.headers.get("Content-Type","")
        except urllib.error.HTTPError as e:raise ValueError("Modal HTTP "+str(e.code)) from None
    def json(self,path):
        return json.loads(self.call(path,limit=1024*1024)[0])
    def health(self):
        return self.json("/health")
    def submit(self,*,model,prompt,seconds,seed,image=None):
        if model not in ("h3","wan") or not 3<=seconds<=15:raise ValueError("Unsupported Modal shot")
        fields={"model":model,"mode":"i2v" if image else "t2v","prompt":prompt,"aspect_ratio":"9:16","duration":str(seconds),"resolution":"480p","steps":"20","seed":str(seed)}
        boundary="vf-"+secrets.token_hex(16)
        body=b"".join((f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n').encode() for k,v in fields.items())
        if image:
            data=Path(image).read_bytes()
            if len(data)>20*1024*1024:raise ValueError("Keyframe too large")
            body+=(f'--{boundary}\r\nContent-Disposition: form-data; name="image_bytes"; filename="keyframe.png"\r\nContent-Type: image/png\r\n\r\n').encode()+data+b"\r\n"
        body+=f"--{boundary}--\r\n".encode()
        doc=json.loads(self.call("/v1/generations",body,{"Content-Type":"multipart/form-data; boundary="+boundary},1024*1024)[0])
        jid=doc.get("job_id")
        if not isinstance(jid,str) or not re.fullmatch(r"[A-Za-z0-9_-]+",jid):raise ValueError("Missing Modal job ID")
        return doc
    def fetch(self,jid,dest,timeout=1800):
        if not re.fullmatch(r"[A-Za-z0-9_-]+",jid):raise ValueError("Invalid job ID")
        end=time.monotonic()+timeout;last=""
        while time.monotonic()<end:
            d=self.json("/v1/jobs/"+jid)
            status=str(d.get("status","")).lower()
            if status!=last:print("Modal",jid,status,flush=True);last=status
            if status in ("failed","error","cancelled","canceled"):raise RuntimeError("Modal generation failed: "+jid)
            if status in ("done","completed","succeeded","success","finished","ready"):
                data,ctype=self.call("/v1/results/"+jid)
                if data[4:8]!=b"ftyp":raise ValueError("Modal result is not a verified MP4")
                dest=Path(dest);dest.write_bytes(data);return dest
            time.sleep(5)
        raise TimeoutError("Modal job remains pending: "+jid)
