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
