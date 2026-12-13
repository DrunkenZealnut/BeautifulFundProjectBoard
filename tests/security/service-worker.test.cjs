const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
test('service worker bypasses API, bearer, writes and Supabase and caches only static assets',()=>{
 const events={};vm.runInNewContext(fs.readFileSync('service-worker.js','utf8'),{self:{location:{origin:'http://localhost'},addEventListener:(n,f)=>events[n]=f},URL,Promise,fetch:async()=>new Response(''),caches:{open:async()=>({put(){}})}});
 for(const [url,method,headers] of [
  ['http://localhost/api/hwpx','GET',{}],['http://localhost/index.html','GET',{Authorization:'Bearer private'}],
  ['http://localhost/file','POST',{}],['https://db.supabase.co/rest/v1/users','GET',{}],['http://localhost/sensitive.json','GET',{}]]){
  let handled=false;events.fetch({request:new Request(url,{method,headers}),respondWith:()=>handled=true});assert.equal(handled,false,url);
 }
});
