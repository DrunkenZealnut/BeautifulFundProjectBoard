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
test('retry rejects different bytes even when filename and size match and no object exists',async()=>{
 const {sdk,state}=transport();state.fail=true;const client=createClient(sdk,'https://local.example');
 const file=new Blob(['virtual']);file.name='photo.png';let pending;
 try{await client.upload('documents',{execution_id:'execution'},file,PID);}catch(e){pending=e.record;}
 assert.ok(pending);state.fail=false;const before=state.calls.length;
 const wrong=new Blob(['changed']);wrong.name='photo.png';
 await assert.rejects(client.retry(pending,wrong),/동일|같은/);assert.equal(state.calls.length,before);
 await client.retry(pending,file);assert.equal(state.calls.length,before+1);
});
test('new gallery primary image is registered under gallery ID before private upload',async()=>{
 const {sdk,state}=transport();let saved;
 sdk.from=table=>({update:row=>{assert.equal(table,'galleries');state.calls.push('gallery-metadata');saved=row;return{eq:(key,id)=>({select:()=>({single:async()=>({data:{...row,id,project_id:PID}})})})};}});
 const client=createClient(sdk,'https://local.example');const file=new Blob(['photo'],{type:'image/png'});file.name='new.png';
 const gid='50000000-0000-0000-0000-000000000001';
 await client.uploadGalleryImage({id:gid,project_id:PID},file);
 assert.equal(saved.image_path,PID+'/'+gid+'/new.png');assert.equal(saved.bucket_id,'project-files');
 assert.equal(state.calls[0],'gallery-metadata');assert.deepEqual(state.calls[1],['upload','project-files',saved.image_path]);
});
test('unreadable file registers no metadata row',async()=>{
 const {sdk,state}=transport();const client=createClient(sdk,'https://local.example');
 const file={name:'gone.png',size:7,type:'image/png',arrayBuffer:async()=>{throw new Error('NotReadableError');}};
 await assert.rejects(client.upload('attachments',{board_id:'board'},file,PID),/읽지 못했습니다/);
 assert.equal(state.rows.length,0);assert.equal(state.calls.length,0);
});
test('failed conflict comparison keeps the registered record for retry',async()=>{
 const {sdk,state}=transport();const client=createClient(sdk,'https://local.example');
 const file=new Blob(['virtual']);file.name='photo.png';
 sdk.storage.from=bucket=>({upload:async()=>({error:{statusCode:'409',message:'exists'}}),download:async()=>({error:{message:'temporary'}})});
 let failure;try{await client.upload('documents',{execution_id:'exec'},file,PID);}catch(error){failure=error;}
 assert.ok(failure?.record?.id);assert.equal(state.rows.length,1);assert.equal(failure.record.id,state.rows[0].id);
});
test('logout while a file is being read registers nothing',async()=>{
 const {sdk,state}=transport();const client=createClient(sdk,'https://local.example');let release;
 const file={name:'slow.png',size:7,type:'image/png',arrayBuffer:()=>new Promise(r=>release=r)};
 const pending=client.upload('attachments',{board_id:'board'},file,PID);
 await new Promise(r=>setImmediate(r));client.dispose();release(new TextEncoder().encode('virtual').buffer);
 await assert.rejects(pending,{name:'AbortError'});assert.equal(state.rows.length,0);assert.equal(state.calls.length,0);
});
test('logout while a gallery photo is being read changes no gallery row',async()=>{
 const {sdk,state}=transport();let updated=0;sdk.from=()=>({update:()=>{updated++;return{eq:()=>({select:()=>({single:async()=>({data:{}})})})};}});
 const client=createClient(sdk,'https://local.example');let release;
 const file={name:'g.png',size:1,type:'image/png',arrayBuffer:()=>new Promise(r=>release=r)};
 const pending=client.uploadGalleryImage({id:'50000000-0000-0000-0000-000000000001',project_id:PID},file);
 await new Promise(r=>setImmediate(r));client.dispose();release(new ArrayBuffer(1));
 await assert.rejects(pending,{name:'AbortError'});assert.equal(updated,0);assert.equal(state.calls.length,0);
});
// Supabase Storage rejects non-ASCII object keys (InvalidKey); keys must stay ASCII while the original name is kept in metadata.
const {storageName}=require('../../assets/js/private-files.js');
const KEY_SAFE=/^[A-Za-z0-9._-]+$/;
test('storage key name is ASCII-safe for Korean, spaces and symbols',()=>{
 for(const name of ['영수증 2026.pdf','이체 확인증 (1).PDF','회의록#3 최종본.hwpx','사진.jpeg','한글만','.hidden','a b&c.png','x'.repeat(300)+'.txt','파일.확장자'])
  {const key=storageName(name);assert.match(key,KEY_SAFE,name);assert.ok(key.length<=120,name);assert.ok(!key.startsWith('.'),name);}
 assert.equal(storageName('photo.png'),'photo.png');
 assert.equal(storageName('report_v2-final.PDF'),'report_v2-final.PDF');
 assert.match(storageName('영수증 2026.pdf'),/\.pdf$/);
 assert.match(storageName('이체 확인증 (1).PDF'),/\.PDF$/);
 assert.equal(storageName(''),'file');
});
test('different Korean names map to different keys and NFC/NFD forms to the same key',()=>{
 assert.notEqual(storageName('사진1.png'),storageName('사진2.png'));
 assert.notEqual(storageName('영수증.pdf'),storageName('계약서.pdf'));
 assert.equal(storageName('영수증.pdf'.normalize('NFD')),storageName('영수증.pdf'));
});
test('Korean filename uploads to an ASCII key and keeps the original name in metadata',async()=>{
 const {sdk,state}=transport();const client=createClient(sdk,'https://local.example');
 const file=new Blob(['virtual']);file.name='이체 확인증 2026.pdf';
 const record=await client.upload('documents',{execution_id:'exec',file_name:file.name},file,PID);
 const key=state.calls[1][2];assert.equal(key,record.file_path);
 assert.match(key,new RegExp('^'+PID+'/'+record.id+'/[A-Za-z0-9._-]+\\.pdf$'));
 assert.equal(record.file_name,'이체 확인증 2026.pdf');
});
test('Korean gallery image uploads to an ASCII key matching the attachment basename',async()=>{
 const state={calls:[]};
 const sdk={from:()=>({update:m=>({eq:()=>({select:()=>({single:async()=>({data:{...m}})})})}),insert:row=>({select:()=>({single:async()=>({data:row})})})}),storage:{from:b=>({upload:async p=>{state.calls.push(p);return{data:{path:p}};}})}};
 const client=createClient(sdk,'https://local.example');const file=new Blob(['photo'],{type:'image/png'});file.name='행사 사진.png';
 const gid='50000000-0000-0000-0000-000000000001';
 const cover=await client.uploadGalleryImage({id:gid,project_id:PID},file);
 const att=await client.upload('attachments',{original_filename:file.name},file,PID);
 for(const p of state.calls)assert.match(p,/^[A-Za-z0-9/._-]+$/);
 assert.equal(cover.image_path.split('/').pop(),att.file_path.split('/').pop());
 assert.equal(cover.file_name,'행사 사진.png');
});
