(function(root,factory){const api=factory(typeof module==='object'&&module.exports?require('./auth-client.js'):root.BF.auth);if(typeof module==='object'&&module.exports)module.exports=api;else{root.BF=root.BF||{};root.BF.local=api;}})(globalThis,function(auth){
 'use strict';
 function createClient(supabase,fetchImpl=globalThis.fetch.bind(globalThis)){
  if(!['localhost','127.0.0.1'].includes(globalThis.location?.hostname)||!globalThis.BF_LOCAL_CONFIG?.autoLogin||globalThis.BF_LOCAL_CONFIG.supabaseUrl!==globalThis.location.origin)throw new Error('로컬 전용 실행 설정을 확인해주세요.');
  let live=true;
  // This placeholder is local protocol state, never a Supabase credential or session.
  const localSession={access_token:'local-only-session'};
  const localAuth={
   async getSession(){return {data:{session:live?localSession:null}};},
   async getUser(){
    const response=await fetchImpl('/api/local-session',{cache:'no-store'});
    if(!response.ok)return {error:new Error('로컬 관리자 연결을 확인해주세요.')};
    const result=await response.json();
    return result.profile?.role==='admin'?{data:{user:{id:result.profile.id}}}:{error:new Error('로컬 관리자 연결을 확인해주세요.')};
   },
   async refreshSession(){return {data:{session:live?localSession:null}};},
   async signOut(){live=false;},
   onAuthStateChange(){return {data:{subscription:{unsubscribe(){}}}};}
  };
  return auth.createClient({auth:localAuth,rpc:(...args)=>supabase.rpc(...args)},fetchImpl);
 }
 return {createClient};
});
