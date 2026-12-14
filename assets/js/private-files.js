(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else{root.BF=root.BF||{};root.BF.files=api;}})(globalThis,function(){
 'use strict';
 const buckets=['attachments','execution-evidence','project-files','organization-private','newsletter-assets'];
 // Supabase Storage rejects non-ASCII object keys (InvalidKey). The key keeps only ASCII-safe characters;
 // the original name stays in file_name/original_filename for display and download.
 // When characters were replaced, a hash of the NFC name keeps different names on different keys.
 function storageName(name){
  const original=String(name||'').normalize('NFC'),dot=original.lastIndexOf('.');
  const clean=s=>s.replace(/[^A-Za-z0-9._-]+/g,'_').replace(/^[._]+|[._]+$/g,'');
  const rawExt=dot>0?original.slice(dot+1):'',ext=/^[A-Za-z0-9]{1,10}$/.test(rawExt)?rawExt:'';
  const rawBase=ext?original.slice(0,dot):original;let base=clean(rawBase).slice(0,80);
  if(base!==rawBase||(!ext&&rawExt)){
   let h=0x811c9dc5;for(const c of original){h^=c.codePointAt(0);h=Math.imul(h,0x01000193)>>>0;}
   base=(base?base+'-':'')+h.toString(16).padStart(8,'0');
  }
  return (base||'file')+(ext?'.'+ext:'');
 }
 function createClient(supabase,serverUrl){
  const urls=new Map();let disposed=false;
  function location(record,column='file_path'){
   let bucket=column==='thumbnail_path'?record.thumbnail_bucket_id:record.bucket_id,path=record[column];
   if(!buckets.includes(bucket)||!path||path==='placeholder')throw new Error('파일 저장 위치 확인이 필요합니다.');
   if(path.startsWith('storage://')){const url=new URL(path);if(url.hostname!==bucket)throw new Error('파일 위치가 일치하지 않습니다.');path=decodeURIComponent(url.pathname.slice(1));}
   else if(/^https?:/.test(path)){
    const url=new URL(path),prefix='/storage/v1/object/';
    if(url.origin!==new URL(serverUrl).origin||!url.pathname.startsWith(prefix))throw new Error('외부 파일 URL은 사용할 수 없습니다.');
    let suffix=url.pathname.slice(prefix.length).replace(/^(public|authenticated)\//,'');
    if(!suffix.startsWith(bucket+'/'))throw new Error('파일 버킷이 일치하지 않습니다.');
    path=decodeURIComponent(suffix.slice(bucket.length+1));
   }
   if(path.startsWith('/')||path.split('/').some(p=>p==='..'||p==='.')||path.includes('\\'))throw new Error('파일 경로가 올바르지 않습니다.');
   return {bucket,path};
  }
  async function download(record,column){
   if(disposed)throw Object.assign(new Error('세션이 종료되었습니다.'),{name:'AbortError'});
   const {bucket,path}=location(record,column);const result=await supabase.storage.from(bucket).download(path);
   if(result.error||!result.data)throw new Error('파일을 다운로드하지 못했습니다. 권한과 업로드 상태를 확인해주세요.');
   return result.data;
  }
  async function preview(record,column){
   const {bucket,path}=location(record,column),key=bucket+'/'+path;
   if(urls.has(key))return urls.get(key);
   const blob=await download(record,column);
   if(disposed)throw Object.assign(new Error('세션이 종료되었습니다.'),{name:'AbortError'});
   if(urls.has(key))return urls.get(key);
   const url=URL.createObjectURL(blob);urls.set(key,url);return url;
  }
  async function fingerprintOf(file){
   const bytes=await file.arrayBuffer();
   const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),v=>v.toString(16).padStart(2,'0')).join('');
   return {sha256:digest,name:file.name||'file',size:file.size,type:file.type||''};
  }
  async function retry(record,file){
   if(disposed)throw Object.assign(new Error('세션이 종료되었습니다.'),{name:'AbortError'});
   let fingerprint;
   try{fingerprint=await fingerprintOf(file);}
   catch{throw Object.assign(new Error('파일을 읽지 못했습니다. 같은 파일을 다시 선택해 재시도해주세요.'),{record});}
   if(record._retryFingerprint && Object.keys(fingerprint).some(key=>record._retryFingerprint[key]!==fingerprint[key]))throw new Error('처음 선택한 동일 파일로 재시도해주세요.');
   record={...record,_retryFingerprint:record._retryFingerprint||fingerprint};
   if(disposed)throw Object.assign(new Error('세션이 종료되었습니다.'),{name:'AbortError'});
   const {bucket,path}=location(record);
   if(!['execution-evidence','project-files'].includes(bucket))throw new Error('비공개 사업 파일만 업로드할 수 있습니다.');
   const result=await supabase.storage.from(bucket).upload(path,file,{upsert:false});
   if(result.error){
    // A lost upload response may have left the identical bytes at the target.
    if(String(result.error.statusCode||result.error.status)==='409'){
     try{
      const existing=await download(record),left=new Uint8Array(await existing.arrayBuffer()),right=new Uint8Array(await file.arrayBuffer());
      if(left.length===right.length&&left.every((value,index)=>value===right[index]))return record;
     }catch{} // 대조하지 못했으면 덮어쓰지 않고, 등록된 행으로 다시 시도할 수 있게 아래에서 실패로 돌려준다
    }
    throw Object.assign(new Error('자료 등록 후 파일 업로드에 실패했습니다. 동일 파일로 재시도해주세요.'),{record});
   }
   return record;
  }
  async function upload(table,metadata,file,projectId){
   if(!['documents','attachments'].includes(table)||!/^[-a-f0-9]{36}$/i.test(projectId||''))throw new Error('사업 배정 확인이 필요합니다.');
   // 읽을 수 없는 파일이면 자료를 등록하지 않는다 — 파일 없는 행이 남지 않게
   const fingerprint=await fingerprintOf(file).catch(()=>{throw new Error('파일을 읽지 못했습니다. 파일을 다시 선택해주세요.');});
   // 읽는 동안 로그아웃·사업 전환으로 종료됐으면 자료를 등록하지 않는다
   if(disposed)throw Object.assign(new Error('세션이 종료되었습니다.'),{name:'AbortError'});
   const id=crypto.randomUUID(),name=storageName(file.name||'file');
   const record={...metadata,id,bucket_id:table==='documents'?'execution-evidence':'project-files',file_path:projectId+'/'+id+'/'+name,file_size:file.size};
   const result=await supabase.from(table).insert(record).select().single();
   if(result.error||!result.data)throw new Error('파일 자료를 등록하지 못했습니다. 업로드를 시작하지 않았습니다.');
   return retry({...result.data,_retryFingerprint:fingerprint},file);
  }
  async function uploadGalleryImage(gallery,file){
   if(disposed)throw Object.assign(new Error('세션이 종료되었습니다.'),{name:'AbortError'});
   if(!/^[-a-f0-9]{36}$/i.test(gallery.id||'')||!/^[-a-f0-9]{36}$/i.test(gallery.project_id||'')||!file.type?.startsWith('image/'))throw new Error('사업 사진과 배정을 확인해주세요.');
   const fingerprint=await fingerprintOf(file).catch(()=>{throw new Error('사진 파일을 읽지 못했습니다. 파일을 다시 선택해주세요.');});
   if(disposed)throw Object.assign(new Error('세션이 종료되었습니다.'),{name:'AbortError'});
   const name=storageName(file.name||'photo');
   const metadata={bucket_id:'project-files',image_path:gallery.project_id+'/'+gallery.id+'/'+name};
   const result=await supabase.from('galleries').update(metadata).eq('id',gallery.id).select().single();
   if(result.error||!result.data)throw new Error('사진 자료를 등록하지 못했습니다. 업로드를 시작하지 않았습니다.');
   return retry({...result.data,file_path:metadata.image_path,file_name:file.name,file_size:file.size,_retryFingerprint:fingerprint},file);
  }
  return {upload,uploadGalleryImage,retry,download,preview,location,
   async remove(record){const {bucket,path}=location(record);const result=await supabase.storage.from(bucket).remove([path]);if(result.error)throw new Error('파일을 삭제하지 못했습니다.');},
   dispose(){disposed=true;for(const url of urls.values())URL.revokeObjectURL(url);urls.clear();}
  };
 }
 return {createClient,storageName};
});
