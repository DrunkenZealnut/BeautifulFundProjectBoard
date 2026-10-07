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
