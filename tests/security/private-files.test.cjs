const {test}=require('node:test'),assert=require('node:assert/strict');
const {createClient}=require('../../assets/js/private-files.js');
const PID='20000000-0000-0000-0000-000000000001';
function transport(){
 const state={calls:[],rows:[],fail:false};
 const sdk={from:table=>({insert:row=>{state.calls.push('metadata');state.rows.push(row);return{select:()=>({single:async()=>({data:row})})};}}),storage:{from:bucket=>({
  upload:async(path,file)=>{state.calls.push(['upload',bucket,path]);return state.fail?{error:{message:'failed'}}:{data:{path}};},
  download:async path=>{state.calls.push(['download',bucket,path]);return{data:new Blob(['virtual'])};}
 })}};
 return{sdk,state};
}
test('metadata is registered before private upload with project and record IDs',async()=>{
 const {sdk,state}=transport();const client=createClient(sdk,'https://local.example');
 const file=new Blob(['virtual']);file.name='photo.png';
 const record=await client.upload('documents',{execution_id:'exec',uploaded_by:'user'},file,PID);
 assert.equal(state.calls[0],'metadata');assert.equal(record.bucket_id,'execution-evidence');
 assert.equal(record.file_path,PID+'/'+record.id+'/photo.png');assert.equal(state.calls[1][1],'execution-evidence');
});
test('failed upload retains registered metadata and retry uses same path/id',async()=>{
 const {sdk,state}=transport();state.fail=true;const client=createClient(sdk,'https://local.example');
 const file=new Blob(['virtual']);file.name='photo.png';let record;
 try{await client.upload('attachments',{board_id:'board',uploaded_by:'user'},file,PID);}catch(error){record=error.record;}
 assert.equal(state.rows.length,1);assert.ok(record.id);state.fail=false;await client.retry(record,file);
 assert.equal(state.rows.length,1);assert.equal(state.calls.at(-1)[2],record.file_path);
});
test('downloads use record bucket, no public fallback or inferred bucket',async()=>{
 const {sdk,state}=transport();const client=createClient(sdk,'https://local.example');
 await client.download({bucket_id:'project-files',file_path:PID+'/id/file.txt'});
 assert.deepEqual(state.calls.at(-1),['download','project-files',PID+'/id/file.txt']);
 await assert.rejects(client.download({file_path:'unknown'}));
 await assert.rejects(client.download({bucket_id:'project-files',file_path:'https://foreign.example/storage/v1/object/public/project-files/file.txt'}));
});
test('private image URLs are revoked on disposal and pending images cannot survive logout',async()=>{
 const {sdk}=transport();let release;
 sdk.storage.from=()=>({download:()=>new Promise(resolve=>release=resolve)});
 const client=createClient(sdk,'https://local.example');const pending=client.preview({bucket_id:'project-files',file_path:PID+'/id/photo.png'});
 client.dispose();release({data:new Blob(['virtual'])});await assert.rejects(pending,{name:'AbortError'});
});
