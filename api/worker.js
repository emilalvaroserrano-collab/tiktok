const crypto=require("node:crypto");
function eq(a,b){const x=Buffer.from(a||""),y=Buffer.from(b||"");return x.length===y.length&&x.length>0&&crypto.timingSafeEqual(x,y)}
function config(){const e=process.env;return {access:e.VIDEO_FIRST_ACCESS_TOKEN,token:e.VIDEO_FIRST_WORKER_TOKEN,base:e.VIDEO_FIRST_WORKER_URL,key:e.TIKTOK_CLIENT_KEY,secret:e.TIKTOK_CLIENT_SECRET,redirect:e.TIKTOK_REDIRECT_URI,encryption:e.TIKTOK_TOKEN_ENCRYPTION_KEY}}
function oauthReady(c){try{return Boolean(c.key&&c.secret&&c.encryption&&c.encryption.length>=32&&new URL(c.redirect).protocol==="https:")}catch{return false}}
function seal(c,data){const key=crypto.createHash("sha256").update(c.encryption).digest(),iv=crypto.randomBytes(12),cipher=crypto.createCipheriv("aes-256-gcm",key,iv),ciphertext=Buffer.concat([cipher.update(JSON.stringify(data),"utf8"),cipher.final()]);return [iv,cipher.getAuthTag(),ciphertext].map(b=>b.toString("base64url")).join(".")}
async function worker(c,route,method="GET",body){const url=new URL(c.base);if(url.protocol!=="https:"||url.username||url.password||url.search||url.hash)throw Error("Invalid worker URL");const upstream=await fetch(c.base.replace(/\/+$/,"")+"/api/"+route,{method,headers:{Authorization:"Bearer "+c.token,"Content-Type":"application/json","Accept":"application/json"},...(method==="POST"?{body:JSON.stringify(body)}:{}),redirect:"error",signal:AbortSignal.timeout(55000)});return {status:upstream.status,data:await upstream.json()}}
function signedState(c){const nonce=crypto.randomBytes(24).toString("hex"),state=nonce+"."+String(Date.now()+600000),sig=crypto.createHmac("sha256",c.encryption).update(state).digest("hex");return state+"."+sig}
function verifyState(c,state,cookie){if(typeof state!=="string"||!eq(state,cookie))return false;const [n,t,sig,...rest]=state.split(".");return !rest.length&&/^[a-f0-9]{48}$/.test(n)&&Number(t)>Date.now()&&Number(t)<Date.now()+610000&&eq(sig,crypto.createHmac("sha256",c.encryption).update(n+"."+t).digest("hex"))}
const cookie=(state,age)=>"vf_oauth="+state+"; Path=/api; HttpOnly; Secure; SameSite=Lax; Max-Age="+age;
module.exports=async(req,res)=>{
  res.setHeader("Cache-Control","no-store");const c=config(),route=String(req.query.route||"");
  if(!c.access||!c.token||!c.base)return res.status(503).json({error:"Vercel worker connection is not configured"});
  try{
    if(route==="tiktok/callback"&&req.method==="GET"){
      const value=(req.headers.cookie||"").split(";").map(s=>s.trim()).find(s=>s.startsWith("vf_oauth="))?.slice(9)||"";
      res.setHeader("Set-Cookie",cookie("",0));
      if(!oauthReady(c)||!verifyState(c,req.query.state,value)||typeof req.query.code!=="string"||req.query.error)return res.redirect(302,"/?oauth=failed");
      const r=await fetch("https://open.tiktokapis.com/v2/oauth/token/",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:new URLSearchParams({client_key:c.key,client_secret:c.secret,code:req.query.code,grant_type:"authorization_code",redirect_uri:c.redirect}),redirect:"error",signal:AbortSignal.timeout(15000)});
      const data=await r.json();if(!r.ok||data.error||!data.access_token||!data.open_id)return res.redirect(302,"/?oauth=failed");
      const result=await worker(c,"tiktok/account","POST",{open_id:data.open_id,scope:data.scope,expires:Date.now()+Number(data.expires_in)*1000,sealed:seal(c,data)});
      return res.redirect(302,result.status===200?"/?oauth=connected":"/?oauth=failed");
    }
    if(!eq(req.headers.authorization,"Bearer "+c.access))return res.status(401).json({error:"Workspace access token required"});
    if(route==="tiktok/connect"&&req.method==="POST"){
      if(!oauthReady(c))return res.status(503).json({error:"TikTok developer OAuth environment is not configured"});
      const state=signedState(c);
      res.setHeader("Set-Cookie",cookie(state,600));
      const u=new URL("https://www.tiktok.com/v2/auth/authorize/");
      u.search=new URLSearchParams({client_key:c.key,scope:"user.info.basic,video.publish",response_type:"code",redirect_uri:c.redirect,state}).toString();
      return res.status(200).json({url:u.href});
    }
    const allowed=req.method==="GET"?/^(jobs(?:\/[a-zA-Z0-9_-]{1,80})?|providers|settings|smoke|agents|sample-references)$/:req.method==="POST"?/^(jobs(?:\/[a-zA-Z0-9_-]{1,80}\/render)?|settings)$/:null;
    if(!allowed||!allowed.test(route))return res.status(404).json({error:"Unsupported route"});
    const result=await worker(c,route,req.method,req.body);
    if(route==="settings"&&result.status===200)result.data.oauth_ready=oauthReady(c);
    return res.status(result.status).json(result.data);
  }catch(e){return res.status(502).json({error:"Worker or OAuth service unavailable. Verify secure server configuration."})}
};
