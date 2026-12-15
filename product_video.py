"""Video-first UGC CLI: analyze actual references, plan, render, verify. No TTS."""
import argparse, base64, json, os, re, secrets, shutil, sys, urllib.request
from pathlib import Path
from difflib import SequenceMatcher
from router import discover
from showcase import Showcase, AGENTS
from video_pipeline import run, probe, digest, validate_plan, render_visual_cut

OLLAMA = "http://127.0.0.1:11434/api/chat"
STYLE = ("Native portrait 9:16 raw smartphone UGC, natural room light, subtle handheld motion, "
         "realistic product geometry, finger contact, weight, grip and focus. No speech, text, CGI look, "
         "fake product features, split screens or dramatic effects. Only current shot action.")

def save(path, value):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,indent=2,ensure_ascii=False))
    tmp.replace(path)

def ask(model, system, data, images=()):
    msg={"role":"user","content":json.dumps(data,ensure_ascii=False)}
    if images:msg["images"]=[base64.b64encode(p.read_bytes()).decode("ascii") for p in images]
    body={"model":model,"messages":[{"role":"system","content":system},msg],
          "format":"json","stream":False,"think":False,"options":{"temperature":0.2,"num_predict":3500}}
    req=urllib.request.Request(OLLAMA,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=600) as r:result=json.load(r)
    if result.get("done_reason")=="length":raise ValueError("Planner output truncated")
    return json.loads(result["message"]["content"])

def references(paths, root):
    if not 1<=len(paths)<=4:raise ValueError("Supply one to four product images")
    out=[]
    for i,p in enumerate(paths):
        p=Path(p).resolve()
        if not p.is_file() or p.suffix.lower() not in (".png",".jpg",".jpeg",".webp") or p.stat().st_size>20*1024*1024:
            raise ValueError("Invalid product reference image")
        dest=root/f"reference_{i+1}.png"
        run("ffmpeg","-v","error","-i",str(p),"-frames:v","1","-vf","scale=1024:1024:force_original_aspect_ratio=decrease:force_divisible_by=2",str(dest))
        out.append(dest)
    return out

def plan_product(topic,description,script,refs,profile,*,vision_model,text_model,angle="immediate_reveal",ask_fn=ask):
    if not topic.strip() or not description.strip():raise ValueError("Topic and product description required")
    if len(topic)>4000 or len(description)>12000 or len(script)>12000:raise ValueError("Input too long")
    facts=ask_fn(vision_model, AGENTS["product_analysis"]["system"]+
        ' Return JSON with observed, supplied_claims, unknowns, identity_lock (each a nonempty string).',
        {"_agent":"product_analysis","topic":topic,"description":description,"script":script},refs)
    for k in ("observed","supplied_claims","unknowns","identity_lock"):
        if not isinstance(facts.get(k),str) or not facts[k].strip():raise ValueError("Incomplete product analysis: "+k)
    # Exact frame counts: five-second beats; distribute remainder over the final two beats.
    target=profile.duration_seconds
    n=round(target/5)
    edges=[round(i*target/n) for i in range(n+1)]
    times=[b-a for a,b in zip(edges,edges[1:])]
    mode=profile.default_mode
    from agent_runtime import object_schema, array_schema, strings, require_text
    beat_fields=("action","opening_state","ending_state")
    prompt_fields=("keyframe_prompt","prompt","camera")
    schema={"shots":[{"id":f"shot_{i+1:03d}","seconds":t,**{k:"distinct visible "+k for k in beat_fields}} for i,t in enumerate(times)]}
    feedback=""
    for attempt in range(3):
        doc=ask_fn(text_model,AGENTS["visual_storyboard"]["system"],
            {"_agent":"visual_storyboard","_output_schema":object_schema({"shots":array_schema(object_schema(strings(beat_fields)),len(times))}),"product":facts,"topic":topic,"creative_script":script,"mode":mode,"creative_angle":angle,"schema":schema,"feedback":feedback})
        try:
            beats=doc["shots"]
            if not isinstance(beats,list) or len(beats)!=len(times):raise ValueError("Shot count mismatch")
            shots=[]
            for i,(beat,secs) in enumerate(zip(beats,times)):
                require_text(beat,beat_fields,min_length=8)
                if any(SequenceMatcher(None,beat["action"].casefold(),prev["action"].casefold(),autojunk=False).ratio()>.87 for prev in shots):raise ValueError("Repeated action across shots")
                shots.append({"id":f"shot_{i+1:03d}","seconds":secs,**{k:beat[k] for k in beat_fields}})
            prompts=ask_fn(text_model,AGENTS["shot_prompts"]["system"]+" "+STYLE,
                {"_agent":"shot_prompts","_output_schema":object_schema({"shots":array_schema(object_schema(strings(prompt_fields)),len(shots))}),"product":facts,"locked_beats":shots,"schema":{"shots":[{k:"unique "+k for k in prompt_fields} for _ in shots]},"feedback":feedback})
            rows=prompts["shots"]
            if not isinstance(rows,list) or len(rows)!=len(shots):raise ValueError("Prompt count mismatch")
            for i,(shot,prompt) in enumerate(zip(shots,rows)):
                require_text(prompt,prompt_fields,min_length=8)
                for prev in shots[:i]:
                    for k in ("keyframe_prompt","prompt"):
                        if SequenceMatcher(None,prompt[k].casefold(),prev[k].casefold(),autojunk=False).ratio()>.87:raise ValueError("Repeated "+k+" across shots")
                shot.update({k:prompt[k] for k in prompt_fields},mode="i2v",seed=secrets.randbelow(2147483646)+1)
            validate_plan(shots,target)
            return facts,shots
        except (KeyError,TypeError,ValueError) as e:
            feedback=str(e)
    raise ValueError("Invalid storyboard after three attempts: "+feedback)

class LocalRenderer:
    def __init__(self,root,refs,facts):
        self.root,self.refs,self.facts=root,refs,facts
        self.seen_images=set();self.seen_video_jobs=set()
        self.client_dir=Path.home()/"Library/Application Support/Phosphene/app/current/agents"
        if not (self.client_dir/"phosphene_client.py").is_file():raise RuntimeError("Local Phosphene client missing")
        sys.path.insert(0,str(self.client_dir))

    def __call__(self,shot,model):
        if model.provider not in ("local","modal"):raise RuntimeError("Unknown video provider")
        from phosphene_client import Phosphene
        if model.provider=="modal":
            from router import discover_local
            local=next((m for m in discover_local() if m.available),None)
            if not local:raise RuntimeError("Local reference-conditioned keyframe engine required")
            ph=Phosphene(local.endpoint)
        else:ph=Phosphene(model.endpoint)
        current=ph.info().get("engines",{})
        if (model.provider=="local" and not current.get(model.name,{}).get("available")) or not current.get("image",{}).get("available"):
            raise RuntimeError("Selected video or image engine no longer ready")
        dest=self.root/shot["id"];dest.mkdir(exist_ok=False)
        def submit(kind,doc,exts):
            jid=doc.get("id")
            if not isinstance(jid,str) or not re.fullmatch(r"[a-zA-Z0-9_-]+",jid):raise RuntimeError("Missing job ID")
            save(dest/(kind+"_submitted.json"),{"job_id":jid,"server":model.endpoint,"model":model.name})
            print(shot["id"],kind,jid,flush=True)
            row=ph.wait(jid,timeout=1800,every=5)
            if row.get("status")!="done":raise RuntimeError(f"{kind} job {jid} failed: {row.get('error','')}")
            fetched=[Path(f) for f in ph.fetch(jid,str(dest/kind)) if Path(f).suffix.lower() in exts]
            if len(fetched)!=1 or not fetched[0].is_file():raise RuntimeError("Expected exactly one fetched "+kind+" asset")
            return jid,fetched[0],row
        still=STYLE+"\nProduct identity: "+self.facts["identity_lock"]+"\nOpening frame only: "+shot["keyframe_prompt"]+"\nPose: "+shot["opening_state"]+"\nCamera: "+shot["camera"]
        iid,image,_=submit("image",ph.image(still,n=1,aspect="9:16",refs=[str(p) for p in self.refs],seed=shot["seed"],label=self.root.name+" "+shot["id"]+" keyframe"),{".png",".jpg",".jpeg",".webp"})
        ih=digest(image)
        if ih in self.seen_images:raise ValueError("Repeated keyframe bytes")
        self.seen_images.add(ih)
        prompt=STYLE+"\nProduct identity: "+self.facts["identity_lock"]+"\nAction: "+shot["action"]+"\nMotion: "+shot["prompt"]+"\nCamera: "+shot["camera"]+"\nEnd pose: "+shot["ending_state"]+"\nComplete the visible action in "+str(shot["seconds"])+" seconds; hold naturally if generation is longer."
        if model.provider=="modal":
            from modal_video import Gateway
            g=Gateway(model.endpoint)
            doc=g.submit(model=model.name,prompt=prompt,seconds=5,seed=shot["seed"],image=image)
            jid=doc["job_id"]
            save(dest/"video_submitted.json",doc)
            path=g.fetch(jid,dest/"native.mp4")
            stream,seconds=probe(path)
            result={"job_id":jid,"path":str(path),"sha256":digest(path),"keyframe_sha256":ih,"image_job_id":iid,"native_width":stream["width"],"native_height":stream["height"],"native_duration":seconds}
            save(dest/"receipt.json",result)
            return result
        quality="standard" if "standard" in current[model.name].get("qualities",[]) else ("draft" if model.name=="h3" else "quick")
        opts={"quality":quality}
        if model.name=="h3":
            duration=min(d for d in model.durations if d>=shot["seconds"])
            opts.update(length=f"{int(duration)}s",extra={"h3_orientation":"portrait","enhance":"false"})
        elif model.name=="ltx":
            opts.update(seconds=min(d for d in model.durations if d>=shot["seconds"]),extra={"width":576,"height":1024,"frames":int(min(d for d in model.durations if d>=shot["seconds"])*24)+1,"frame_rate":24,"enhance":"false"})
        else:raise ValueError("Unsupported local engine")
        if quality not in current[model.name].get("qualities",[]):raise RuntimeError("Requested quality unavailable")
        jid,path,row=submit("video",ph.video(prompt,engine=model.name,mode="i2v",image=str(image),seed=shot["seed"],label=self.root.name+" "+shot["id"],**opts),{".mp4"})
        if jid in self.seen_video_jobs:raise RuntimeError("Duplicate video job")
        self.seen_video_jobs.add(jid)
        if model.name=="h3" and row.get("params",{}).get("h3_orientation")!="portrait":raise RuntimeError("Provider returned nonportrait job")
        stream,seconds=probe(path)
        if stream["height"]<=stream["width"] or seconds+.04<shot["seconds"]:raise RuntimeError("Invalid native rendered clip")
        run("ffmpeg","-v","error","-xerror","-i",str(path),"-map","0:v:0","-f","null","-")
        result={"job_id":jid,"path":str(path),"sha256":digest(path),"keyframe_sha256":ih,"image_job_id":iid,
                "native_width":stream["width"],"native_height":stream["height"],"native_duration":seconds}
        save(dest/"receipt.json",result)
        return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--topic",required=True);p.add_argument("--description",required=True)
    p.add_argument("--script-file",type=Path);p.add_argument("--image",action="append",required=True)
    p.add_argument("--seconds",type=int,default=25);p.add_argument("--mode",choices=("hands_only","presenter_demo"),default="hands_only")
    p.add_argument("--provider",choices=("auto","local","modal"),default="auto")
    p.add_argument("--vision-provider",choices=("ollama","openrouter","gemini"),default="ollama")
    p.add_argument("--llm-provider",choices=("ollama","openrouter","opencode","gemini"),default="ollama")
    p.add_argument("--vision-model",default="gemma4:26b-mlx");p.add_argument("--text-model",default="gemma4:26b-mlx")
    p.add_argument("--output-dir",type=Path);p.add_argument("--allow-cloud",action="store_true")
    p.add_argument("--narration",action="store_true");p.add_argument("--natural-audio",action="store_true");p.add_argument("--angle",default="immediate_reveal");p.add_argument("--plan-only",action="store_true")
    a=p.parse_args();profile=Showcase(duration_seconds=a.seconds,default_mode=a.mode)
    root=a.output_dir.resolve() if a.output_dir else Path(__file__).resolve().parent/"productions"/secrets.token_hex(12);root.mkdir(parents=True,exist_ok=True)
    if (root/"status.json").exists():raise ValueError("Production output directory already used")
    try:
        refs=references(a.image,root)
        print("Production",root,flush=True)
        from llm_engines import StageRouter
        history=[]
        def emit(event):
            history.append(event)
            save(root/"llm_routes.json",{"attempts":history})
            print("LLM",event["stage"],event["provider"],event["model"],event["status"],"fallback" if event["fallback"] else "",flush=True)
            save(root/"status.json",{"status":"postproduction" if event["stage"] in ("visual_timeline","visual_qa","narration","natural_audio") else "planning","llm":event})
        engines=StageRouter(emit=emit)
        def routed_ask(model,system,data,images=()):
            provider=a.vision_provider if images else a.llm_provider
            return engines.generate(provider,model,system,data,images)
        facts,shots=plan_product(a.topic,a.description,a.script_file.read_text() if a.script_file else "",refs,profile,vision_model=a.vision_model,text_model=a.text_model,angle=a.angle,ask_fn=routed_ask)
        save(root/"product_analysis.json",facts);save(root/"storyboard.json",shots)
        if a.plan_only:
            save(root/"status.json",{"status":"planned"});return
        models=[m for m in discover() if m.available and m.durations]
        if not models:raise RuntimeError("No compatible video model available")
        save(root/"status.json",{"status":"rendering"})
        result=render_visual_cut(shots,models=models,render=LocalRenderer(root,refs,facts),output=root/"visual_cut.mp4",target=profile.duration_seconds,provider=a.provider,allow_cloud=a.allow_cloud or a.provider=="modal")
        result.update(loop_verified=False,narration_ready_to_add=True)
        from agent_runtime import postprocess
        report=postprocess(root,refs,facts,shots,result,a.vision_model,a.text_model,routed_ask,save,narration=a.narration,natural_audio=a.natural_audio)
        result.update(visual_qa_verified=report.get("qa_verdict")=="pass",visual_qa_scope="sampled_frames_only",postproduction=report)
        save(root/"status.json",result);print(json.dumps(result,indent=2))
    except Exception as e:
        save(root/"status.json",{"status":"failed","error":str(e)[:1000]})
        raise
if __name__=="__main__":main()
