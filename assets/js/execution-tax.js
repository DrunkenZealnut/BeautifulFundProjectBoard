(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else{root.BF=root.BF||{};root.BF.tax=api;}})(globalThis,function(){
 'use strict';
 // Withholding for payments to individuals (2026 rules). Whole won; tax amounts drop units below 10 won.
 const TYPES=[
  {id:'earned',label:'근로소득 (상근 급여)'},
  {id:'daily',label:'일용근로소득 (단순·시간제)'},
  {id:'other',label:'기타소득 (일시 강의·자문·원고)'},
  {id:'business',label:'사업소득 (직업 강사·프리랜서)'}
 ];
 const COLUMNS=['income_type','gross_amount','income_tax','local_tax','insurance_employee','work_days'];
 const OTHER_THRESHOLD=125000,DAILY_DEDUCTION=150000,MIN_TAX=1000,EARNED_TAX_FLOOR=1060000;
 const TAX_TYPES=['운영인건비','사업인건비','지급수수료'];
 const label=id=>TYPES.find(t=>t.id===id)?.label||'';
 const won=v=>{const s=String(v??'').replace(/[^0-9]/g,'');return s?Number(s):null;};
 const cut10=n=>Math.floor(n/10)*10;
 const localOf=incomeTax=>cut10(Math.floor(incomeTax/10));

 function calculate(type,gross,days){
  const g=won(gross)||0;
  if(type==='other'){
   if(g<=OTHER_THRESHOLD)return{income_tax:0,local_tax:0,basis:'12만 5천 원 이하라 과세최저한(세금 없음)'};
   const t=cut10(Math.floor(g*8/100));return{income_tax:t,local_tax:localOf(t),basis:'지급액 × 8% (필요경비 60% 뒤 20%)'};
  }
  if(type==='business'){
   const t=cut10(Math.floor(g*3/100));
   return t<MIN_TAX?{income_tax:0,local_tax:0,basis:'소득세 1천 원 미만이라 떼지 않음'}:{income_tax:t,local_tax:localOf(t),basis:'지급액 × 3%'};
  }
  if(type==='daily'){
   const n=Math.max(1,won(days)||1),perDay=Math.floor(g/n);
   const t=cut10(Math.floor(Math.max(0,perDay-DAILY_DEDUCTION)*27/1000)*n);
   return t<MIN_TAX?{income_tax:0,local_tax:0,basis:`일당 ${perDay.toLocaleString('ko-KR')}원 · 소득세 1천 원 미만이라 떼지 않음`}
    :{income_tax:t,local_tax:localOf(t),basis:`(일당 − 15만 원) × 2.7% × ${n}일`};
  }
  if(type==='earned')return{manual:true,basis:'국세청 근로소득 간이세액표의 금액을 직접 입력'};
  return null;
 }

 function suggestType(execution){
  const name=`${execution?.budget_item_id||''} ${execution?.budget_item_name||''}`;
  if(execution?.type==='운영인건비'){
   if(/사회보험|insurance/i.test(name))return '';
   return /시간제|단순|part-time/i.test(name)?'daily':'earned';
  }
  return execution?.type==='사업인건비'?'other':'';
 }

 const emptyForm=()=>({income_type:'',gross_amount:'',income_tax:'',local_tax:'',insurance_employee:'',work_days:''});
 function fromRecord(rec){
  const form=emptyForm();if(!rec?.income_type)return form;
  for(const key of COLUMNS)form[key]=rec[key]==null?'':String(rec[key]);
  return form;
 }
 // Columns for insert/update. An empty income type clears every tax column.
 function toColumns(form){
  const type=TYPES.some(t=>t.id===form?.income_type)?form.income_type:'';
  const cols=Object.fromEntries(COLUMNS.map(key=>[key,null]));
  if(!type)return cols;
  cols.income_type=type;
  for(const key of ['gross_amount','income_tax','local_tax'])cols[key]=won(form[key]);
  cols.insurance_employee=type==='earned'?won(form.insurance_employee):null;
  cols.work_days=type==='daily'?(won(form.work_days)||null):null;
  return cols;
 }
 const record=(form,amount)=>({amount:won(amount),...toColumns(form)});

 function summarize(rec){
  if(!rec?.income_type)return null;
  const fmt=n=>n.toLocaleString('ko-KR');
  const amount=rec.amount==null?null:Number(rec.amount),gross=rec.gross_amount==null?null:Number(rec.gross_amount);
  const incomeTax=Number(rec.income_tax)||0,localTax=Number(rec.local_tax)||0,insurance=Number(rec.insurance_employee)||0;
  const deductions=incomeTax+localTax+insurance,net=gross==null?null:gross-deductions;
  const notes=[],warn=text=>notes.push({level:'warn',text}),info=text=>notes.push({level:'info',text});
  if(gross==null)warn('「지급총액 (세전)」을 입력하세요.');
  else if(net<0)warn('공제액이 지급총액보다 큽니다.');
  else if(amount!=null&&deductions>0){
   if(amount===net)info('집행 금액이 실지급액입니다. 원천세를 운영통장으로 옮긴 이체를 같은 예산 항목으로 따로 등록했는지 확인하세요.');
   else if(amount===gross)info('집행 금액이 지급총액입니다. 받는 사람에게 실지급액만 보냈는지 확인하세요. 전액을 보냈다면 공제가 빠진 것입니다.');
   else warn(`집행 금액(${fmt(amount)}원)이 지급총액·실지급액과 다릅니다.`);
  }
  if(gross!=null){
   if(rec.income_type==='earned'&&incomeTax===0&&gross>=EARNED_TAX_FLOOR)warn('간이세액표에서 이 금액이면 대개 소득세가 있습니다. 부양가족 수 때문에 0원이 맞는지 확인하세요.');
   if(rec.income_type==='daily'&&!rec.work_days)warn('「근무일수」를 입력하세요. 일당 계산과 지급명세서에 필요합니다.');
   if(['other','business','daily'].includes(rec.income_type)){
    const expected=calculate(rec.income_type,gross,rec.work_days);
    if(expected&&!expected.manual&&(expected.income_tax!==incomeTax||expected.local_tax!==localTax))
     warn(`계산값(소득세 ${fmt(expected.income_tax)}원 · 지방소득세 ${fmt(expected.local_tax)}원)과 다릅니다. 「🧮 자동 계산」으로 확인하세요.`);
   }
  }
  return{gross,deductions,net,notes};
 }

 function documents(rec){
  if(!rec?.income_type)return [];
  const docs=['원천징수이행상황신고서'];
  if((Number(rec.income_tax)||0)+(Number(rec.local_tax)||0)>0)docs.push('원천세 납부영수증 (국세·지방세)');
  if(rec.income_type==='daily')docs.push('일용근로소득 지급명세서 또는 근로내용확인신고서');
  if(rec.income_type==='earned'&&(Number(rec.insurance_employee)||0)>0)docs.push('사회보험료 납부내역 (근로자분 확인)');
  return docs;
 }

 const GUIDE={
  earned:['국세청 홈택스의 근로소득 간이세액표에서 월 급여와 공제대상 가족 수로 소득세를 찾아 넣습니다. 지방소득세는 소득세의 10%입니다.',
   '국민연금·건강보험·장기요양·고용보험의 근로자분은 급여에서 뗍니다. 운영인건비로 쓸 수 있는 사회보험은 사용자부담금입니다.',
   '지급한 달의 다음 달 10일까지 원천징수이행상황신고·납부, 다음 해 2월 연말정산, 3월 10일까지 근로소득 지급명세서를 냅니다.'],
  daily:['하루 15만 원을 뺀 일당의 2.7%(6% × 45%)가 소득세입니다. 일당 18만 7천 원 이하는 보통 0원입니다.',
   '세금이 0원이어도 다음 달 10일까지 원천징수이행상황신고, 다음 달 말일까지 일용근로소득 지급명세서를 냅니다. 근로내용확인신고(다음 달 15일)에 국세청 항목을 적으면 지급명세서를 대신합니다.',
   '일용직도 고용·산재보험 적용 대상입니다.'],
  other:['가끔 하는 강의·자문·원고·회의참석 대가입니다. 지급액의 8.8%(소득세 8% + 지방소득세 0.8%)를 뗍니다. 12만 5천 원 이하는 세금이 없지만 신고는 합니다.',
   '뗀 금액은 운영통장으로 옮긴 뒤 다음 달 10일까지 신고·납부합니다. 다음 해 2월 말까지 기타소득 지급명세서를 냅니다(주민등록번호 필요).'],
  business:['강의·용역을 계속 반복해서 하는 개인(프리랜서)입니다. 지급액의 3.3%(소득세 3% + 지방소득세 0.3%)를 뗍니다. 소득세가 1천 원 미만이면 떼지 않습니다.',
   '다음 달 10일까지 신고·납부하고, 다음 달 말일까지 사업소득 간이지급명세서를 냅니다.']
 };
 const COMMON_GUIDE=['「집행 금액」은 통장에서 나간 금액 그대로 둡니다. 원천세를 운영통장으로 따로 옮겼다면 그 이체도 같은 예산 항목으로 등록하세요(두 건의 합계 = 지급총액).',
  '세금은 10원 미만을 버립니다. 같은 달의 신고서·납부영수증 파일은 그 달 여러 집행에 함께 붙여도 됩니다.'];
 const guide=type=>[...(GUIDE[type]||[]),...COMMON_GUIDE];

 return {TYPES,COLUMNS,TAX_TYPES,label,calculate,suggestType,emptyForm,fromRecord,toColumns,record,summarize,documents,guide};
});
