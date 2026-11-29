const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../../assets/js/auth-client.js');
function fixture(){
  const state={session:null,profile:{id:'business-1',name:'가상 사용자',role:'staff'},rpcCalls:0,refresh:0};
  const supabase={auth:{
    getSession:async()=>({data:{session:state.session}}),
    getUser:async()=>({data:{user:state.session?{id:'auth-1'}:null}}),
    setSession:async s=>{state.session=s;return {data:{session:s}};},
    refreshSession:async()=>{state.refresh++;state.session={access_token:'fresh',refresh_token:'refresh'};return {data:{session:state.session}};},
    signOut:async()=>{state.session=null;return {};},
    onAuthStateChange:cb=>{state.event=cb;return {data:{subscription:{unsubscribe(){}}}};}
  },rpc:async name=>{state.rpcCalls++;return {data:state.profile};}};
  return {state,supabase};
}
test('untrusted legacy profile cannot restore without Auth or issue business queries',async()=>{
  const {supabase,state}=fixture();const client=createClient(supabase);
  assert.equal(await client.restore(),null);assert.equal(state.rpcCalls,0);
});
test('verified inactive profile fails closed',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};state.profile=null;
  assert.equal(await createClient(supabase).restore(),null);
});
test('login uses same origin API, setSession and verified current profile',async()=>{
  const {supabase,state}=fixture();const calls=[];
  const client=createClient(supabase,async(path,options)=>{calls.push([path,options]);return Response.json({session:{access_token:'token',refresh_token:'refresh'},profile:{role:'admin'}});});
  assert.equal((await client.login('id','local-password')).role,'staff');
  assert.equal(calls[0][0],'/api/auth');assert.equal(state.session.access_token,'token');
});
test('401 refreshes once, attaches bearer and retries once',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};const tokens=[];
  const client=createClient(supabase,async(p,o)=>{tokens.push(new Headers(o.headers).get('Authorization'));return new Response('',{status:tokens.length===1?401:200});});
  await client.restore();assert.equal((await client.apiFetch('/api/hwpx',{method:'POST',body:'{}'})).status,200);
  assert.deepEqual(tokens,['Bearer old','Bearer fresh']);assert.equal(state.refresh,1);
});
test('logout invalidates pending responses and immediately clears subscribers',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};let release;
  const client=createClient(supabase,()=>new Promise(r=>release=r));const profiles=[];
  client.subscribe(p=>profiles.push(p));await client.restore();
  const pending=client.apiFetch('/api/hwpx');await new Promise(r=>setImmediate(r));
  await client.logout();release(new Response('private output'));
  await assert.rejects(pending,{name:'AbortError'});assert.equal(profiles.at(-1),null);
});
test('slow restore cannot resurrect a logged out user',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};let release;
  supabase.rpc=()=>new Promise(r=>release=r);const client=createClient(supabase);
  const pending=client.restore();await new Promise(r=>setImmediate(r));await client.logout();
  release({data:state.profile});assert.equal(await pending,null);
});
test('API never forwards credentials to another origin',async()=>{
  const {supabase}=fixture();let count=0;const client=createClient(supabase,async()=>{count++;});
  await assert.rejects(client.apiFetch('https://production.example/api/hwpx'));assert.equal(count,0);
});
test('password change installs returned reauthenticated session',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};
  const client=createClient(supabase,async()=>Response.json({profile:state.profile,session:{access_token:'new',refresh_token:'new-refresh'}}));
  await client.restore();await client.changePassword('old-password','new-password');assert.equal(state.session.access_token,'new');
});
test('project scope invalidation discards old project responses without signing out',async()=>{
 const {supabase,state}=fixture();state.session={access_token:'old'};let release;
 const client=createClient(supabase,()=>new Promise(r=>release=r));await client.restore();
 const pending=client.databaseFetch('https://virtual.example/rest/v1/documents');
 client.invalidateScope();release(new Response('old project'));
 await assert.rejects(pending,{name:'AbortError'});assert.equal((await client.restore()).id,'business-1');
});
test('transient verification failure keeps the verified session and profile',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};const profiles=[];
  const client=createClient(supabase);client.subscribe(p=>profiles.push(p));
  assert.equal((await client.restore()).id,'business-1');
  supabase.rpc=async()=>({error:{message:'TypeError: Failed to fetch'},status:0,data:null});
  assert.equal((await client.restore()).id,'business-1');
  supabase.auth.getUser=async()=>({error:Object.assign(new Error('fetch failed'),{status:0}),data:{user:null}});
  assert.equal((await client.restore()).id,'business-1');
  assert.equal(state.session.access_token,'old');assert.equal(profiles.length,1);assert.equal(client.unreachable(),false);
});
test('first check during an outage asks to reconnect instead of signing out',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};
  supabase.rpc=async()=>({error:{message:'Service Unavailable'},status:503,data:null});
  const client=createClient(supabase);
  assert.equal(await client.restore(),null);assert.equal(client.unreachable(),true);assert.equal(state.session.access_token,'old');
});
test('rejected credentials still sign out',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};const client=createClient(supabase);
  await client.restore();
  supabase.auth.getUser=async()=>({error:Object.assign(new Error('invalid JWT'),{status:403}),data:{user:null}});
  assert.equal(await client.restore(),null);assert.equal(state.session,null);assert.equal(client.unreachable(),false);
});
test('temporary refresh failure keeps the session; a rejected refresh signs out',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};
  const client=createClient(supabase,async()=>new Response('',{status:401}));await client.restore();
  supabase.auth.refreshSession=async()=>({error:Object.assign(new Error('fetch failed'),{status:0})});
  await assert.rejects(client.apiFetch('/api/hwpx'),/갱신하지 못했습니다/);assert.equal(state.session.access_token,'old');
  supabase.auth.refreshSession=async()=>({error:Object.assign(new Error('Invalid Refresh Token'),{status:400})});
  assert.equal((await client.apiFetch('/api/hwpx')).status,401);assert.equal(state.session,null);
});
test('re-verifying the same profile does not re-render subscribers',async()=>{
  const {supabase,state}=fixture();state.session={access_token:'old'};const profiles=[];
  const client=createClient(supabase);client.subscribe(p=>profiles.push(p));
  await client.restore();await client.restore();assert.equal(profiles.length,1);
  state.profile={...state.profile,name:'바뀐 이름'};await client.restore();assert.equal(profiles.length,2);
});
test('rate limited or timed out verification is temporary, not a sign-out',async()=>{
  for(const status of [408,425,429]){
    const {supabase,state}=fixture();state.session={access_token:'old'};
    const client=createClient(supabase,async()=>new Response('',{status:401}));await client.restore();
    supabase.rpc=async()=>({error:{message:'Too Many Requests'},status,data:null});
    assert.equal((await client.restore()).id,'business-1');
    supabase.auth.getUser=async()=>({error:Object.assign(new Error('rate limited'),{status}),data:{user:null}});
    assert.equal((await client.restore()).id,'business-1');
    supabase.auth.refreshSession=async()=>({error:Object.assign(new Error('rate limited'),{status})});
    await assert.rejects(client.apiFetch('/api/hwpx'),/갱신하지 못했습니다/);assert.equal(state.session.access_token,'old');
  }
});
