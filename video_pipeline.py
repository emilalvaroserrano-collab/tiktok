"""Video-first orchestration and verified assembly. Render adapters are injected."""
import hashlib, json, math, os, subprocess, tempfile
from pathlib import Path
from router import select

def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout

def probe(path):
    data=json.loads(run("ffprobe","-v","error","-show_streams","-show_format","-of","json",str(path)))
    stream=next((s for s in data["streams"] if s["codec_type"]=="video"),None)
    if not stream:
        raise ValueError("Missing video stream")
    duration=float(data["format"]["duration"])
    if not math.isfinite(duration) or duration<=0:
        raise ValueError("Invalid duration")
    return stream,duration

def digest(path):
    with open(path,"rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def validate_plan(shots, target):
    if not 20<=target<=30 or not shots:
        raise ValueError("Invalid production duration or empty storyboard")
    ids=set(); actions=set(); elapsed=0
    for s in shots:
        sid=s["id"]; action=" ".join(s["action"].lower().split())
        d=float(s["seconds"])
        if not sid or sid in ids or not action or action in actions or not math.isfinite(d) or not 0<d<=15:
            raise ValueError("Duplicate or invalid storyboard beat")
        if not s.get("prompt","").strip():
            raise ValueError("Missing shot prompt")
        ids.add(sid); actions.add(action); elapsed+=d
    if abs(elapsed-target)>0.01:
        raise ValueError("Storyboard duration mismatch")
    return shots

def sampled_pixels(path, duration):
    """Compare decoded samples, not container metadata; heuristic only."""
    frames=[]
    for fraction in (.1,.5,.9):
        p=subprocess.run(["ffmpeg","-v","error","-ss",str(duration*fraction),"-i",str(path),"-map","0:v:0","-frames:v","1","-vf","scale=16:16","-pix_fmt","rgb24","-f","rawvideo","-"],check=True,capture_output=True,timeout=30)
        if len(p.stdout)!=768:raise ValueError("Could not sample rendered video")
        frames.append(p.stdout)
    return b"".join(frames)

def pixel_delta(a,b):
    if len(a)!=len(b) or not a:raise ValueError("Invalid pixel samples")
    return sum(abs(x-y) for x,y in zip(a,b))/len(a)

def assemble(clips, output, target):
    output=Path(output).resolve()
    if not 20<=target<=30 or not clips or abs(sum(float(s) for _,s in clips)-target)>0.01:
        raise ValueError("Assembly duration mismatch")
    if output.exists():
        raise FileExistsError("Refusing to overwrite existing export")
    output.parent.mkdir(parents=True,exist_ok=True)
    seen=set();samples=[]
    with tempfile.TemporaryDirectory(dir=output.parent) as td:
        root=Path(td); normalized=[]
        for i,(path,seconds) in enumerate(clips):
            path=Path(path).resolve()
            s,d=probe(path)
            if s["height"]<=s["width"] or abs(s["width"]/s["height"]-9/16)>.05:
                raise ValueError("Native portrait clip required")
            if d+0.04<seconds:
                raise ValueError("Rendered clip shorter than storyboard beat")
            h=digest(path)
            if h in seen:
                raise ValueError("Duplicate clip bytes")
            seen.add(h)
            pixels=sampled_pixels(path,seconds)
            if any(pixel_delta(pixels,old)<=1.5 for old in samples):
                raise ValueError("Near-identical decoded clip samples")
            samples.append(pixels)
            out=root/f"{i:03}.mp4"
            has_audio=bool(run("ffprobe","-v","error","-select_streams","a:0","-show_entries","stream=codec_type","-of","csv=p=0",str(path)).strip())
            args=["ffmpeg","-v","error","-i",str(path)]
            if not has_audio:args+=["-f","lavfi","-i","anullsrc=r=48000:cl=stereo"]
            args+=["-t",str(seconds),"-map","0:v:0","-map","0:a:0" if has_audio else "1:a:0","-af","aresample=48000,apad",
                "-vf","scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30",
                "-c:v","libx264","-preset","fast","-pix_fmt","yuv420p","-c:a","aac","-ac","2","-ar","48000","-b:a","128k","-movflags","+faststart",str(out)]
            run(*args)
            normalized.append(out)
        manifest=root/"concat.txt"
        manifest.write_text("".join(f"file '{p.name}'\n" for p in normalized))
        candidate=root/"assembled.mp4"
        run("ffmpeg","-v","error","-f","concat","-safe","1","-i",str(manifest),"-c","copy","-movflags","+faststart",str(candidate))
        s,d=probe(candidate)
        if (s["width"],s["height"],s["avg_frame_rate"],s["codec_name"])!=(1080,1920,"30/1","h264") or abs(d-target)>.15:
            raise ValueError("Final MP4 metadata validation failed")
        run("ffmpeg","-v","error","-xerror","-i",str(candidate),"-map","0:v:0","-f","null","-")
        os.link(candidate,output)
    return {"path":str(output),"duration":d,"sha256":digest(output),"playable_mp4_verified":True,"status":"visual_cut_ready","visual_qa_verified":False}

def render_visual_cut(shots, *, models, render, output, target=25, provider="auto", allow_cloud=False):
    validate_plan(shots,target)
    # Preflight entire storyboard before spending on a single shot.
    routed=[select(models,mode=s.get("mode","i2v"),aspect="9:16",seconds=s["seconds"],provider=provider,allow_cloud=allow_cloud) for s in shots]
    clips=[]; jobs=set(); hashes=set(); samples=[]
    for shot,model in zip(shots,routed):
        result=render(shot,model)
        key=(model.provider,model.endpoint,result["job_id"])
        if not result["job_id"] or key in jobs:
            raise ValueError("Missing or repeated render job ID")
        jobs.add(key)
        path=Path(result["path"])
        stream,duration=probe(path)
        if stream["height"]<=stream["width"] or abs(stream["width"]/stream["height"]-9/16)>.05 or duration+.04<shot["seconds"]:
            raise ValueError("Wrong native orientation or duration for "+shot["id"])
        h=digest(path)
        if h in hashes:raise ValueError("Duplicate clip bytes")
        hashes.add(h)
        pixels=sampled_pixels(path,shot["seconds"])
        if any(pixel_delta(pixels,old)<=1.5 for old in samples):raise ValueError("Near-identical decoded clip samples for "+shot["id"])
        samples.append(pixels)
        clips.append((result["path"],shot["seconds"]))
    return assemble(clips,output,target)
