(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else{root.BF=root.BF||{};root.BF.access=api;}})(globalThis,function(){
 'use strict';
 const permissions={
  'business.write':['admin','staff'],'execution.create':['admin','staff'],'execution.editOwnPending':['admin','staff'],
  'execution.approve':['admin'],'users.manage':['admin'],'pii.read':['admin','staff'],'evidence.read':['admin','staff'],
  'report.read':['admin','staff','viewer']
 };
 const can=(profile,action)=>!!permissions[action]?.includes(profile?.role);
 const executionSource=profile=>can(profile,'pii.read')?'raw':profile?.role==='viewer'?'summary':'none';
 function normalizeSummary(row){
  const safe={privacyScope:'summary',recipient:'',notes:'',description:'',payment_method:'',type:''};
  for(const key of ['id','project_id','execution_date','amount','status','category_name','subcategory_id','subcategory_name','budget_item_id','budget_item_name'])if(key in row)safe[key]=row[key];
  return safe;
 }
 const canEditExecution=(profile,row)=>profile?.role==='admin'||(profile?.role==='staff'&&row?.created_by===profile.id&&row?.status==='pending');
 function summaryHTML(rows,title){
  const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const labels={pending:'대기',approved:'승인',executed:'집행',completed:'완료'};
  const safe=rows.map(normalizeSummary),total=safe.reduce((sum,row)=>sum+(Number(row.amount)||0),0);
  return '<!doctype html><html lang="ko"><meta charset="utf-8"><title>열람용 집행 요약</title><style>body{font-family:sans-serif;margin:30px;color:#222}table{width:100%;border-collapse:collapse}th,td{padding:8px;border:1px solid #ccc}th{background:#eee}td:nth-child(3){text-align:right}</style><h1>'+escape(title)+' · 집행 요약</h1><p>총 '+total.toLocaleString('ko-KR')+'원 · '+safe.length+'건</p><table><thead><tr><th>집행일</th><th>예산 항목</th><th>금액(원)</th><th>상태</th></tr></thead><tbody>'+safe.map(row=>'<tr><td>'+escape(row.execution_date)+'</td><td>'+escape(row.budget_item_name)+'</td><td>'+(Number(row.amount)||0).toLocaleString('ko-KR')+'</td><td>'+escape(labels[row.status]||row.status)+'</td></tr>').join('')+'</tbody></table></html>';
 }
 function pageAllowed(profile,page){
  if(page==='admin')return can(profile,'users.manage');
  if(page==='newsletter')return can(profile,'business.write');
  if(['budget','schools'].includes(page))return can(profile,'report.read');
  return ['dashboard','schedule','gallery','board','guide'].includes(page)&&!!['admin','staff','viewer','participant'].includes(profile?.role);
 }
 function budgetTabAllowed(profile,tab){
  if(!can(profile,'report.read'))return false;
  return can(profile,'business.write')||['overview','dashboard','breakdown','history','calendar','ratio'].includes(tab);
 }
 function guardRequest(profile,path,options={}){
  const parts=path.split('/'),table=parts[3],method=(options.method||'GET').toUpperCase();
  if(parts[1]!=='rest')return;
  const readRPCs=['current_profile','user_directory','execution_summaries','project_settings','school_directory','app_capabilities'];
  if(table==='rpc'&&readRPCs.includes(parts[4]))return;
  const write=!['GET','HEAD','OPTIONS'].includes(method);
  if(write){
   if(profile?.role==='participant'&&table==='comments')return;
   if(!can(profile,'business.write'))throw new Error('자료 변경 권한이 없습니다.');
   if(['users','system_settings','recipients','projects','public_assets'].includes(table)&&profile.role!=='admin')throw new Error('관리자 권한이 필요합니다.');
   if(table==='budget_executions'&&profile.role==='staff'){
    if(method==='DELETE')throw new Error('관리자 권한이 필요합니다.');
    const raw=typeof options.body==='string'?JSON.parse(options.body):options.body;
    for(const row of Array.isArray(raw)?raw:[raw])if(row&&('approved_by'in row||'approved_at'in row||('status'in row&&(method!=='POST'||row.status!=='pending'))))throw new Error('승인 권한이 없습니다.');
   }
  }else if(!can(profile,'pii.read')&&['recipients','budget_executions','documents','system_settings','newsletters','payee_budget_rules','schools'].includes(table))throw new Error('안전한 요약 조회만 사용할 수 있습니다.');
 }
 return {can,executionSource,normalizeSummary,summaryHTML,canEditExecution,pageAllowed,budgetTabAllowed,guardRequest};
});
