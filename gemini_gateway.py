"""Gemini Developer API adapter. Fail closed until owner verifies free-tier project."""
import base64,json,os,stat,urllib.request,urllib.error
from pathlib import Path
BASE="https://generativelanguage.googleapis.com/v1beta"
FREE_MODELS=("gemini-3.8-flash","gemini-3.5-flash-lite")
def credential():
    key=os.getenv("GEMINI_API_KEY","").strip()
    if key:return key
    p=Path.home()/".config/framecraft/gemini.key"
    if p.is_file() and not p.is_symlink() and p.stat().st_uid==os.getuid() and stat.S_IMODE(p.stat().st_mode)&0o077==0:return p.read_text().strip()
    return ""
def enabled():
    p=Path.home()/".config/framecraft/gemini-free-tier"
    return os.getenv("GEMINI_FREE_TIER_CONFIRMED","").lower()=="true" or (p.is_file() and not p.is_symlink() and p.stat().st_uid==os.getuid() and stat.S_IMODE(p.stat().st_mode)&0o077==0 and p.read_text().strip()=="true")
def call(path,opener,body=None):
    key=credential()
    if not key:raise ValueError("Gemini API key not configured")
    if not enabled():raise ValueError("Gemini free-tier project not confirmed; inference disabled")
    req=urllib.request.Request(BASE+path,data=None if body is None else json.dumps(body).encode(),headers={"x-goog-api-key":key,"Content-Type":"application/json","Accept":"application/json"})
    try:
        with opener.open(req,timeout=20 if body is None else 180) as r:
            raw=r.read(16*1024*1024+1)
            if len(raw)>16*1024*1024:raise ValueError("Oversized Gemini response")
            return json.loads(raw)
    except urllib.error.HTTPError as e:raise ValueError("Gemini HTTP "+str(e.code)) from None
    except urllib.error.URLError:raise ValueError("Gemini unavailable") from None
def models(opener):
    from urllib.parse import urlencode
    found=set();token=""
    for _ in range(10):
        d=call("/models?"+urlencode({"pageSize":100,**({"pageToken":token} if token else {})}),opener)
        for row in d.get("models",[]):
            mid=row.get("name","").removeprefix("models/")
            if mid in FREE_MODELS and "generateContent" in row.get("supportedGenerationMethods",[]):found.add(mid)
        token=d.get("nextPageToken","")
        if not token:break
    return [{"id":m,"vision":True,"free":True} for m in FREE_MODELS if m in found]
def generate(opener,model,system,data,images,schema):
    if model not in FREE_MODELS:raise ValueError("Gemini model not in free-tier allowlist")
    parts=[{"text":json.dumps(data,ensure_ascii=False)}]
    for p in images:parts.append({"inlineData":{"mimeType":"image/png","data":base64.b64encode(p.read_bytes()).decode("ascii")}})
    config={"responseMimeType":"application/json","maxOutputTokens":8192}
    if isinstance(schema,dict):config["responseJsonSchema"]=schema
    result=call("/models/"+model+":generateContent",opener,{"systemInstruction":{"parts":[{"text":system}]},"contents":[{"role":"user","parts":parts}],"generationConfig":config})
    choices=result.get("candidates",[])
    if not choices or choices[0].get("finishReason")!="STOP":raise ValueError("Gemini response incomplete or blocked")
    return "".join(p.get("text","") for p in choices[0].get("content",{}).get("parts",[]) if not p.get("thought"))
