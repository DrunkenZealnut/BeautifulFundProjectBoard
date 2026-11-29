(function(root,factory){const api=factory(typeof module==='object'&&module.exports?require('./auth-client.js'):root.BF.auth);if(typeof module==='object'&&module.exports)module.exports=api;else{root.BF=root.BF||{};root.BF.local=api;}})(globalThis,function(auth){
 'use strict';
 // 실행 키는 실행 주소로 연 페이지에서만 받아 탭 저장소에 둔다. 쿠키와 달리 다른 포트·탭으로 새지 않는다.
 function launchKey(){
  let store=null;try{store=globalThis.sessionStorage||null;}catch{}
  const fresh=globalThis.BF_LOCAL_CONFIG?.localKey;
  if(fresh){
   try{store?.setItem('bf_local_key',fresh);}catch{}
   try{const url=new URL(globalThis.location.href);if(url.searchParams.has('launch')){url.searchParams.delete('launch');globalThis.history?.replaceState(null,'',url.pathname+url.search+url.hash);}}catch{}
   return fresh;
  }
  try{return store?.getItem('bf_local_key')||'';}catch{return '';}
 }
 function createClient(supabase,fetchImpl=globalThis.fetch.bind(globalThis)){
  if(!['localhost','127.0.0.1'].includes(globalThis.location?.hostname)||!globalThis.BF_LOCAL_CONFIG?.autoLogin||globalThis.BF_LOCAL_CONFIG.supabaseUrl!==globalThis.location.origin)throw new Error('로컬 전용 실행 설정을 확인해주세요.');
  const key=launchKey();
  const keyed=(input,options={})=>{
   const url=new URL(typeof input==='string'?input:input.url,globalThis.location.origin);
   if(!key||url.origin!==globalThis.location.origin)return fetchImpl(input,options);
   const headers=new Headers(options.headers||(typeof input==='string'?undefined:input.headers));headers.set('X-BF-Local-Key',key);
   return fetchImpl(input,{...options,headers});
  };
  let live=true;
  // This placeholder is local protocol state, never a Supabase credential or session.
  const localSession={access_token:'local-only-session'};
  const localAuth={
   async getSession(){return {data:{session:live?localSession:null}};},
   async getUser(){
    const response=await keyed('/api/local-session',{cache:'no-store'});
    if(!response.ok)return {error:new Error('로컬 관리자 연결을 확인해주세요.')};
    const result=await response.json();
    return result.profile?.role==='admin'?{data:{user:{id:result.profile.id}}}:{error:new Error('로컬 관리자 연결을 확인해주세요.')};
   },
   async refreshSession(){return {data:{session:live?localSession:null}};},
   async signOut(){live=false;},
   onAuthStateChange(){return {data:{subscription:{unsubscribe(){}}}};}
  };
  return auth.createClient({auth:localAuth,rpc:(...args)=>supabase.rpc(...args)},keyed);
 }
 return {createClient};
});
