"""Stage contracts and evidence-grounded postproduction agents."""
import math
from pathlib import Path
from showcase import AGENTS, validate_cues
from video_pipeline import run, probe, digest

def object_schema(properties):
    return {"type":"object","properties":properties,"required":list(properties),"additionalProperties":False}
def strings(fields):
    return {k:{"type":"string"} for k in fields}
def array_schema(item,n=None):
    return {"type":"array","items":item,**({"minItems":n,"maxItems":n} if n is not None else {"maxItems":30})}
def require_text(row,fields,min_length=1):
    if not isinstance(row,dict):raise ValueError("Invalid object")
    for k in fields:
        if not isinstance(row.get(k),str) or not min_length<=len(row[k].strip())<=6000:raise ValueError("Invalid "+k)
def sample_frames(root,video,shots,duration):
    folder=root/"qa_frames";folder.mkdir(exist_ok=True)
    t=0;times=[0.05]
    for shot in shots:
        times.append(t+float(shot["seconds"])/2);t+=float(shot["seconds"])
    times.append(max(0,duration-.12))
    paths=[]
    for i,ts in enumerate(times):
        p=folder/f"{i:02d}.png"
        run("ffmpeg","-y","-v","error","-ss",str(ts),"-i",str(video),"-frames:v","1","-vf","scale=480:854:force_original_aspect_ratio=decrease",str(p))
        if not p.is_file():raise ValueError("Missing sample")
        paths.append(p)
    return times,paths
def validate_narration(cues,duration):
    last=0
    if not isinstance(cues,list):raise ValueError("Invalid narration cues")
    for c in cues:
        require_text(c,("text",))
        a,b=c["start"],c["end"]
        if not 0<=last<=a<b<=duration or len(c["text"].split())>max(1,math.floor((b-a)*2.7)):raise ValueError("Narration timing invalid")
        last=b
    return cues
def postprocess(root,refs,facts,shots,result,vision_model,text_model,ask,save,*,narration=False,natural_audio=False):
    report={"qa_verdict":"review","stages":{}}
    def stage(name,model,data,images,schema,validate):
        report["stages"][name]="running";save(root/"agent_report.json",report)
        try:
            d=ask(model,AGENTS[name]["system"],{"_agent":name,"_output_schema":schema,**data},images)
            validate(d);save(root/(name+".json"),d);report["stages"][name]="succeeded";return d
        except Exception as e:
            report["stages"][name]="failed";report.setdefault("errors",{})[name]=str(e)[:400];return None
        finally:save(root/"agent_report.json",report)
    try:
        video=root/"visual_cut.mp4";_,duration=probe(video)
        if not result.get("playable_mp4_verified") or digest(video)!=result["sha256"]:raise ValueError("Postproduction requires verified MP4")
        times,frames=sample_frames(root,video,shots,duration)
    except Exception as e:
        report["errors"]={"sampling":str(e)[:400]};save(root/"agent_report.json",report);return report
    def timeline_validate(d):
        rows=d.get("observations")
        if not isinstance(rows,list) or len(rows)!=len(times):raise ValueError("Observation count mismatch")
        for t,row in zip(times,rows):
            require_text(row,("observed","uncertainty"));row["timestamp"]=round(t,3)
    timeline=stage("visual_timeline",vision_model,{"timestamps":times,"duration":duration},frames,object_schema({"observations":array_schema(object_schema(strings(("observed","uncertainty"))),len(times))}),timeline_validate)
    def qa_validate(d):
        require_text(d,("verdict","issues","identity","continuity","loop_assessment"))
        if d["verdict"] not in ("pass","review","fail"):raise ValueError("Invalid QA verdict")
    qa=stage("visual_qa",vision_model,{"identity_lock":facts["identity_lock"],"reference_count":len(refs),"timestamps":times,"timeline":timeline},[*refs,*frames],object_schema({**strings(("issues","identity","continuity","loop_assessment")),"verdict":{"type":"string","enum":["pass","review","fail"]}}),qa_validate)
    if qa:report["qa_verdict"]=qa["verdict"];report["qa"]=qa
    if not timeline or not qa or qa["verdict"]!="pass":
        report["stages"].update(narration="blocked" if narration else "skipped",natural_audio="blocked" if natural_audio else "skipped")
    else:
        timing={"start":{"type":"number"},"end":{"type":"number"}}
        data={"timeline":timeline,"duration":duration,"supplied_claims":facts["supplied_claims"]}
        if narration:stage("narration",text_model,data,[],object_schema({"cues":array_schema(object_schema({**timing,"text":{"type":"string"}}))}),lambda d:validate_narration(d["cues"],duration))
        else:report["stages"]["narration"]="skipped"
        if natural_audio:stage("natural_audio",text_model,{**data,"native_audio_stream_present":bool(run("ffprobe","-v","error","-select_streams","a:0","-show_entries","stream=codec_type","-of","csv=p=0",str(video)).strip())},[],object_schema({"cues":array_schema(object_schema({**timing,**strings(("sound","source")),"gain_db":{"type":"number"}}))}),lambda d:validate_cues(d["cues"],duration))
        else:report["stages"]["natural_audio"]="skipped"
    save(root/"agent_report.json",report);return report
