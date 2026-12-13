const {test}=require('node:test'),assert=require('node:assert/strict');
const access=require('../../assets/js/access.js');
test('capabilities deny unknown roles/actions and separate four roles',()=>{
 for(const role of ['viewer','participant',null,'forged']){
  for(const action of ['business.write','execution.create','execution.approve','users.manage','pii.read','evidence.read'])assert.equal(access.can({role},action),false);
 }
 assert.equal(access.can({role:'staff'},'business.write'),true);assert.equal(access.can({role:'staff'},'execution.approve'),false);
 assert.equal(access.can({role:'admin'},'users.manage'),true);assert.equal(access.can({role:'admin'},'invented'),false);
 assert.equal(access.executionSource({role:'viewer'}),'summary');assert.equal(access.executionSource({role:'participant'}),'none');
});
test('summary strips sensitive fields even if upstream includes them',()=>{
 const row=access.normalizeSummary({id:'x',execution_date:'2026-10-01',amount:12000,recipient:'PRIVATE',notes:'PRIVATE',description:'PRIVATE',account_number:'PRIVATE',created_by:'PRIVATE'});
 assert.equal(row.privacyScope,'summary');assert.equal(row.amount,12000);
 for(const key of ['recipient','notes','description'])assert.equal(row[key],'');
 assert.equal(JSON.stringify(row).includes('PRIVATE'),false);
});
test('viewer printable report includes only summary columns and escapes item text',()=>{
 const html=access.summaryHTML([{execution_date:'2026-10-01',budget_item_name:'<script>virtual</script>',amount:12000,status:'pending',recipient:'PRIVATE',notes:'PRIVATE',description:'PRIVATE'}],'가상 사업');
 assert.equal(html.includes('PRIVATE'),false);assert.equal(html.includes('수급자'),false);
 assert.ok(html.includes('&lt;script&gt;'));assert.ok(html.includes('12,000'));
});
test('staff edits only their own pending execution; UI routes cannot expose forbidden forms',()=>{
 const staff={id:'staff',role:'staff'};
 assert.equal(access.canEditExecution(staff,{created_by:'staff',status:'pending'}),true);
 assert.equal(access.canEditExecution(staff,{created_by:'other',status:'pending'}),false);
 assert.equal(access.canEditExecution(staff,{created_by:'staff',status:'approved'}),false);
 for(const role of ['viewer','participant']){
  assert.equal(access.pageAllowed({role},'admin'),false);assert.equal(access.pageAllowed({role},'newsletter'),false);
  assert.equal(access.budgetTabAllowed({role},'register'),false);assert.equal(access.budgetTabAllowed({role},'history'),role==='viewer');
 }
});
test('client transport rejects forged writes and sensitive viewer source requests',()=>{
 for(const table of ['recipients','budget_executions','documents','system_settings','newsletters'])assert.throws(()=>access.guardRequest({role:'viewer'},'/rest/v1/'+table,{method:'GET'}));
 assert.doesNotThrow(()=>access.guardRequest({role:'viewer'},'/rest/v1/rpc/execution_summaries',{method:'POST'}));
 assert.throws(()=>access.guardRequest({role:'viewer'},'/rest/v1/boards',{method:'PATCH',body:'{}'}));
 assert.throws(()=>access.guardRequest({role:'staff'},'/rest/v1/budget_executions',{method:'PATCH',body:JSON.stringify({status:'approved'})}));
});
