(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  else {root.BF=root.BF||{};root.BF.auth=api;}
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const invalidated=()=>Object.assign(new Error('세션이 변경되었습니다.'),{name:'AbortError'});
  function createClient(supabase,fetchImpl=globalThis.fetch.bind(globalThis)){
    let profile=null,generation=0,scopeGeneration=0,restoreSequence=0;
    const listeners=new Set(),controllers=new Set();
    try{localStorage.removeItem('bf_user_session');localStorage.removeItem('bf_attendance');}catch{}
    function emit(next){
      if(profile?.id!==next?.id||profile?.role!==next?.role){generation++;for(const c of controllers)c.abort();}
      profile=next;for(const fn of listeners)fn(next);
    }
    async function logout(){
      restoreSequence++;emit(null);
      try{localStorage.removeItem('bf_user_session');localStorage.removeItem('bf_attendance');}catch{}
      await supabase.auth.signOut({scope:'local'});
    }
    async function restore(){
      const sequence=++restoreSequence;
      try{
        const session=await supabase.auth.getSession();
        if(session.error||!session.data?.session){if(sequence===restoreSequence)emit(null);return null;}
        const verified=await supabase.auth.getUser();
        if(verified.error||!verified.data?.user)throw new Error('AUTH_REQUIRED');
        const result=await supabase.rpc('current_profile');
        const next=Array.isArray(result.data)?result.data[0]:result.data;
        if(result.error||!next?.id||!['admin','staff','viewer','participant'].includes(next.role))throw new Error('AUTH_REQUIRED');
        if(sequence!==restoreSequence)return null;
        emit(next);return next;
      }catch{
        if(sequence===restoreSequence){emit(null);await supabase.auth.signOut({scope:'local'});}
        return null;
      }
    }
    async function apiFetch(path,options={}){
      if(typeof path!=='string'||!/^\/api\/[a-z0-9-]+(?:\?|$)/i.test(path)||path.includes('\\'))throw new Error('동일 출처 API만 사용할 수 있습니다.');
      if(!profile)throw new Error('로그인이 필요합니다.');
      const stamp=generation,scope=scopeGeneration,controller=new AbortController();controllers.add(controller);
      const onAbort=()=>controller.abort();
      if(options.signal){if(options.signal.aborted)controller.abort();else options.signal.addEventListener('abort',onAbort,{once:true});}
      try{
        let session=(await supabase.auth.getSession()).data?.session;
        for(let attempt=0;attempt<2;attempt++){
          if(stamp!==generation||scope!==scopeGeneration||controller.signal.aborted)throw invalidated();
          if(!session?.access_token){await logout();throw new Error('로그인이 필요합니다.');}
          const headers=new Headers(options.headers);headers.set('Authorization','Bearer '+session.access_token);
          const response=await fetchImpl(path,{...options,headers,signal:controller.signal,cache:'no-store'});
          if(stamp!==generation||scope!==scopeGeneration||controller.signal.aborted)throw invalidated();
          if(response.status!==401)return response;
          if(attempt===0){const result=await supabase.auth.refreshSession();session=result.error?null:result.data?.session;}
          else{await logout();return response;}
        }
      }finally{controllers.delete(controller);options.signal?.removeEventListener('abort',onAbort);}
    }
    async function action(name,fields){
      const response=await apiFetch('/api/auth',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:name,...fields})});
      const result=await response.json();
      if(!response.ok)throw new Error(result.error?.message||'요청을 처리하지 못했습니다.');
      if(result.session){const installed=await supabase.auth.setSession(result.session);if(installed.error)throw new Error('다시 로그인해주세요.');}
      const next=await restore();if(!next)throw new Error('다시 로그인해주세요.');return next;
    }
    const subscription=supabase.auth.onAuthStateChange((event)=>{
      if(event==='SIGNED_OUT'){restoreSequence++;emit(null);}
      // Supabase auth callbacks must finish before another auth call starts.
      else if(event==='TOKEN_REFRESHED'||event==='USER_UPDATED')setTimeout(()=>restore(),0);
    });
    return {
      async login(username,password){
        const response=await fetchImpl('/api/auth',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'login',username,password})});
        const result=await response.json();
        if(!response.ok)throw new Error(result.error?.message||'로그인할 수 없습니다.');
        const installed=await supabase.auth.setSession(result.session);if(installed.error)throw new Error('로그인할 수 없습니다.');
        const next=await restore();if(!next)throw new Error('활성 계정 연결을 확인해주세요.');return next;
      },restore,logout,apiFetch,
      subscribe(fn){listeners.add(fn);return()=>listeners.delete(fn);},
      updateProfile(fields){return action('profile',{fields});},
      changePassword(currentPassword,newPassword){return action('password',{currentPassword,newPassword});},
      async databaseFetch(input,options={}){
        const url=new URL(typeof input==='string'?input:input.url);
        const business=url.pathname.startsWith('/rest/')||url.pathname.startsWith('/storage/');
        if(business&&!profile&&!url.pathname.endsWith('/rpc/current_profile'))throw invalidated();
        if(business&&globalThis.BF?.access)globalThis.BF.access.guardRequest(profile,url.pathname,options);
        const stamp=generation,scope=scopeGeneration;
        const response=await fetchImpl(input,options);
        if(business&&stamp!==generation)throw invalidated();
        if(business&&!url.pathname.endsWith('/rpc/current_profile')&&scope!==scopeGeneration)throw invalidated();
        return response;
      },
      invalidateScope(){scopeGeneration++;for(const controller of controllers)controller.abort();},
      dispose(){subscription.data?.subscription?.unsubscribe();listeners.clear();for(const c of controllers)c.abort();}
    };
  }
  return {createClient};
});
