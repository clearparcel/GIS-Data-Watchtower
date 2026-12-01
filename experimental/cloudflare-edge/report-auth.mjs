// Dedicated report authentication; never accepts gateway/origin tokens.
export const AUDIENCE="urn:clearparcel:watchtower:edge-report:staging:v1";
const KEYS="https://www.googleapis.com/oauth2/v3/certs";
let cached;
function bytes(s){
 if(typeof s!=="string"||!s||!/^[A-Za-z0-9_-]+$/.test(s)||s.length%4===1)throw Error("invalid encoding");
 return Uint8Array.from(atob(s.replace(/-/g,"+").replace(/_/g,"/").padEnd(Math.ceil(s.length/4)*4,"=")),c=>c.charCodeAt(0));
}
function decode(s){return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes(s)));}
export async function boundedJson(url,options,{fetcher=fetch,ms=5000,max=32768}={}){
 const ctrl=new AbortController();
 let reader,timer;
 const expired=new Promise((_,reject)=>{timer=setTimeout(()=>{ctrl.abort();reject(Error("deadline"));},ms);});
 const run=async()=>{
  // Workerd only implements follow/manual. Never follow redirects; the
  // existing non-200 gate rejects every redirect in both runtime environments.
  const res=await fetcher(url,{...options,redirect:"manual",cache:"no-store",signal:ctrl.signal});
  if(ctrl.signal.aborted){res.body?.cancel().catch(()=>{});throw Error("deadline");}
  if(res.status!==200){res.body?.cancel().catch(()=>{});return {status:res.status};}
  if(!/^application\/json(?:\s*;|$)/i.test(res.headers.get("content-type")??"")||!res.body){res.body?.cancel().catch(()=>{});throw Error("invalid content");}
  reader=res.body.getReader();const parts=[];let size=0;
  while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>max)throw Error("bound");parts.push(value);}
  const b=new Uint8Array(size);let at=0;for(const x of parts){b.set(x,at);at+=x.byteLength;}
  return {status:200,data:JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(b))};
 };
 try{return await Promise.race([run(),expired]);}
 finally{clearTimeout(timer);ctrl.abort();if(reader){try{reader.cancel().catch(()=>{});}catch{}}}
}
export async function verifyReportToken(token,env,{clock=Date.now,fetcher=fetch}={}){
 const now=Math.floor(clock()/1000);
 if(typeof token!=="string"||token.length>8192)throw Error("denied");
 const s=token.split(".");if(s.length!==3)throw Error("denied");
 const h=decode(s[0]),c=decode(s[1]);
 if(h?.alg!=="RS256"||typeof h.kid!=="string"||!/^[A-Za-z0-9_-]{1,128}$/.test(h.kid)||h.crit!==undefined||
 !["accounts.google.com","https://accounts.google.com"].includes(c?.iss)||c.aud!==AUDIENCE||
 !/^[0-9]{10,32}$/.test(env.REPORT_SUB??"")||c.sub!==env.REPORT_SUB||
 typeof env.REPORT_EMAIL!=="string"||c.email!==env.REPORT_EMAIL||c.email_verified!==true||
 !Number.isSafeInteger(c.iat)||!Number.isSafeInteger(c.exp)||c.iat<now-120||c.iat>now+30||
 c.exp<=now||c.exp<=c.iat||c.exp-c.iat>3700||
 (c.nbf!==undefined&&(!Number.isSafeInteger(c.nbf)||c.nbf>now+30))||
 Math.floor(c.iat/300)!==Math.floor(now/300))throw Error("denied");
 let keys;
 if(cached?.fetcher===fetcher&&cached.at<=now&&now-cached.at<300)keys=cached.keys;
 else{
  const r=await boundedJson(KEYS,{method:"GET"},{fetcher,max:65536});
  keys=r.data?.keys;if(r.status!==200||!Array.isArray(keys)||keys.length<1||keys.length>64)throw Error("keys unavailable");
  cached={fetcher,at:now,keys};
 }
 const matches=keys.filter(k=>k?.kid===h.kid&&k.kty==="RSA"&&k.alg==="RS256"&&k.use==="sig");
 if(matches.length!==1)throw Error("denied");
 const k=await crypto.subtle.importKey("jwk",matches[0],{name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"},false,["verify"]);
 if(!await crypto.subtle.verify("RSASSA-PKCS1-v1_5",k,bytes(s[2]),new TextEncoder().encode(s[0]+"."+s[1])))throw Error("denied");
 const end=Math.floor(clock()/1000);
 if(end<now||end>=c.exp||end-c.iat>120||Math.floor(end/300)!==Math.floor(c.iat/300))throw Error("expired");
 return Math.floor(c.iat/300);
}
