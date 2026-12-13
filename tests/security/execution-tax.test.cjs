const {test}=require('node:test'),assert=require('node:assert/strict');
const tax=require('../../assets/js/execution-tax.js');

test('other income: 125,000 threshold, 8% and 10% local, units below 10 won dropped',()=>{
 assert.deepEqual(tax.calculate('other',125000).income_tax,0);
 assert.deepEqual([tax.calculate('other',200000).income_tax,tax.calculate('other',200000).local_tax],[16000,1600]);
 const r=tax.calculate('other',193936);assert.equal(r.income_tax,15510);assert.equal(r.local_tax,1550);
});
test('business income: 3% with the 1,000 won minimum',()=>{
 const r=tax.calculate('business',640000);assert.equal(r.income_tax,19200);assert.equal(r.local_tax,1920);
 assert.equal(tax.calculate('business',33000).income_tax,0);
});
test('daily wages: per-day 150,000 deduction, 2.7%, minimum applies to the payment',()=>{
 assert.equal(tax.calculate('daily',193936,2).income_tax,0);
 assert.equal(tax.calculate('daily',96968,1).income_tax,0);
 const r=tax.calculate('daily',600000,2);assert.equal(r.income_tax,8100);assert.equal(r.local_tax,810);
 assert.equal(tax.calculate('daily',190000,'').income_tax,1080);
});
test('earned income is manual; unknown types give nothing',()=>{
 assert.equal(tax.calculate('earned',2533289).manual,true);assert.equal(tax.calculate('',1000),null);
});
test('type suggestion follows the budget line',()=>{
 assert.equal(tax.suggestType({type:'운영인건비',budget_item_id:'regular-salary',budget_item_name:'상근활동가 인건비'}),'earned');
 assert.equal(tax.suggestType({type:'운영인건비',budget_item_id:'part-time-salary',budget_item_name:'단순·시간제 인건비'}),'daily');
 assert.equal(tax.suggestType({type:'운영인건비',budget_item_id:'social-insurance-review',budget_item_name:'사회보험 납부액'}),'');
 assert.equal(tax.suggestType({type:'사업인건비'}),'other');assert.equal(tax.suggestType({type:'물품구매비'}),'');
});
test('columns: empty type clears all, numbers parsed, type-specific fields dropped',()=>{
 assert.deepEqual(tax.toColumns(tax.emptyForm()),{income_type:null,gross_amount:null,income_tax:null,local_tax:null,insurance_employee:null,work_days:null});
 assert.deepEqual(tax.toColumns({income_type:'other',gross_amount:'200,000',income_tax:'16000',local_tax:'1,600',insurance_employee:'9',work_days:'3'}),
  {income_type:'other',gross_amount:200000,income_tax:16000,local_tax:1600,insurance_employee:null,work_days:null});
 assert.equal(tax.toColumns({income_type:'forged'}).income_type,null);
 assert.equal(tax.toColumns({income_type:'daily',gross_amount:'1',work_days:'0'}).work_days,null);
 const form=tax.fromRecord({income_type:'earned',gross_amount:2533289,income_tax:30240,local_tax:3020,insurance_employee:223340,work_days:null});
 assert.equal(form.gross_amount,'2533289');assert.equal(form.work_days,'');assert.deepEqual(tax.fromRecord({}),tax.emptyForm());
});
test('summary: net amount and the checks a treasurer needs',()=>{
 const full=tax.summarize({amount:2533289,income_type:'earned',gross_amount:2533289,income_tax:0,local_tax:0,insurance_employee:223340});
 assert.equal(full.net,2309949);
 assert.ok(full.notes.some(n=>n.text.includes('전액을 보냈다면')));assert.ok(full.notes.some(n=>n.text.includes('대개 소득세')));
 assert.ok(tax.summarize({amount:182400,income_type:'other',gross_amount:200000,income_tax:16000,local_tax:1600}).notes.some(n=>n.text.includes('실지급액입니다')));
 assert.ok(tax.summarize({amount:500,income_type:'other',gross_amount:200000,income_tax:16000,local_tax:1600}).notes.some(n=>n.level==='warn'&&n.text.includes('다릅니다')));
 assert.ok(tax.summarize({amount:200000,income_type:'other',gross_amount:200000,income_tax:0,local_tax:0}).notes.some(n=>n.text.includes('계산값')));
 assert.ok(tax.summarize({amount:1,income_type:'daily',gross_amount:96968}).notes.some(n=>n.text.includes('근무일수')));
 assert.ok(tax.summarize({amount:1,income_type:'other'}).notes.some(n=>n.text.includes('지급총액')));
 assert.equal(tax.summarize({amount:1}),null);
});
test('documents follow income type and tax',()=>{
 assert.deepEqual(tax.documents({income_type:'other',income_tax:0,local_tax:0}),['원천징수이행상황신고서']);
 assert.deepEqual(tax.documents({income_type:'daily',income_tax:0}),['원천징수이행상황신고서','일용근로소득 지급명세서 또는 근로내용확인신고서']);
 assert.deepEqual(tax.documents({income_type:'earned',income_tax:30240,local_tax:3020,insurance_employee:223340}),
  ['원천징수이행상황신고서','원천세 납부영수증 (국세·지방세)','사회보험료 납부내역 (근로자분 확인)']);
 assert.deepEqual(tax.documents({}),[]);
});
test('guide covers every type and the shared rules',()=>{
 for(const {id} of tax.TYPES){const lines=tax.guide(id);assert.ok(lines.length>=3);assert.ok(lines.some(l=>l.includes('10원 미만')));}
});
