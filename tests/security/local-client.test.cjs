const test=require('node:test');const assert=require('node:assert/strict');
let local;try{local=require('../../assets/js/local-client.js');}catch{local={};}
const profile={id:'business-1',name:'가상 관리자',role:'admin'};
function fixture(hostname='127.0.0.1'){
 global.location={hostname,origin:'http://'+hostname+':8765'};
 global.BF_LOCAL_CONFIG={autoLogin:true,supabaseUrl:global.location.origin};
 return {rpc:async()=>({data:profile})};
}
test('local connection restores verified business admin with no login or browser service key',async()=>{
 assert.equal(typeof local.createClient,'function','local runtime adapter is missing');let paths=[];
 const client=local.createClient(fixture(),async(path)=>{paths.push(path);return Response.json({profile});});
 assert.equal((await client.restore()).id,'business-1');assert.deepEqual(paths,['/api/local-session']);
});
test('local adapter cannot activate on hosted origin',()=>{
 assert.equal(typeof local.createClient,'function');assert.throws(()=>local.createClient(fixture('public.example')));
});
test('failed local identity check prevents business requests',async()=>{
 assert.equal(typeof local.createClient,'function');
 const client=local.createClient(fixture(),async()=>Response.json({error:'inactive'},{status:403}));
 assert.equal(await client.restore(),null);await assert.rejects(client.apiFetch('/api/hwpx'));
});
test('local connection retains API origin and scope fences',async()=>{
 assert.equal(typeof local.createClient,'function');let release;
 const client=local.createClient(fixture(),async(path)=>path==='/api/local-session'?Response.json({profile}):new Promise(r=>release=r));
 await client.restore();await assert.rejects(client.apiFetch('https://other.example/api/hwpx'));
 const pending=client.apiFetch('/api/hwpx');await new Promise(r=>setImmediate(r));client.invalidateScope();release(new Response('old'));
 await assert.rejects(pending,{name:'AbortError'});
});
test('launch key travels only in a same-origin header and leaves the address bar',async()=>{
 assert.equal(typeof local.createClient,'function');
 const supabase=fixture();global.BF_LOCAL_CONFIG.localKey='virtual-launch-key';
 const store=new Map();global.sessionStorage={getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,String(v))};
 let replaced;global.location.href='http://127.0.0.1:8765/?launch=virtual-launch-key';global.history={replaceState:(a,b,url)=>{replaced=url;}};
 const seen=[];const transport=async(path,options={})=>{seen.push([String(path),new Headers(options.headers).get('X-BF-Local-Key')]);return Response.json({profile});};
 await local.createClient(supabase,transport).restore();
 assert.deepEqual(seen,[['/api/local-session','virtual-launch-key']]);
 assert.equal(store.get('bf_local_key'),'virtual-launch-key');assert.equal(replaced,'/');
 delete global.BF_LOCAL_CONFIG.localKey;global.location.href='http://127.0.0.1:8765/';
 const reloaded=local.createClient(supabase,transport);await reloaded.restore();
 assert.equal(seen.at(-1)[1],'virtual-launch-key','a reload in the same tab keeps the key');
 await reloaded.databaseFetch('http://127.0.0.1:8765/rest/v1/projects');
 assert.deepEqual(seen.at(-1),['http://127.0.0.1:8765/rest/v1/projects','virtual-launch-key']);
 await reloaded.databaseFetch('https://other.example/rest/v1/projects');
 assert.deepEqual(seen.at(-1),['https://other.example/rest/v1/projects',null],'never sent to another origin');
});
