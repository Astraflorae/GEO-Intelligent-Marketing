"""Offline reading desk for development question drafts. Never writes a review decision."""
import json


def render(report: dict) -> str:
    if report["approved"] != 0 or report["formal"] != 0 or not report["questions"]:
        raise ValueError("only unapproved development questions")
    ids = [q["id"] for q in report["questions"]]
    if len(ids) != len(set(ids)) or not all(isinstance(i, str) and i for i in ids) or not report["digest"]:
        raise ValueError("need distinct question IDs and a snapshot digest")
    content = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return PAGE.replace("__DATA__", content.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e"))


PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>见引 · 无线鼠标开发题核查</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f3;color:#163640;font:16px/1.6 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
header{background:#113b41;color:white;padding:25px 0 27px}main,header>div{width:min(1170px,93%);margin:auto}
header p{color:#cee6e0}header small{letter-spacing:.08em;color:#a6edcf}main{padding:18px 0 44px}
p,h1,h2,h3{margin:0}h1{font-size:clamp(24px,4vw,34px);margin:6px 0}h2{font-size:21px;line-height:1.45}h3{font-size:17px}
small,.note{font-size:14px;color:#456269}strong{color:#125953}
button,select,textarea,input,.button{font:inherit;color:inherit;background:#fff;border:1px solid #b3c9c4;border-radius:9px;padding:8px 12px;min-width:0}
button,select,.button,summary{cursor:pointer}button,.button{font-size:15px;font-weight:600;color:#18584e}
button:hover,.button:hover,summary:hover{background:#eaf5ed}button:disabled{opacity:.55;cursor:default}
button.primary,button.primary:hover{background:#116659;color:white;border-color:#116659}
select,textarea,input{width:100%;display:block;margin-top:4px;font-size:16px}label{min-width:0;font-size:14px;color:#35535b}
:focus-visible{outline:3px solid #dd8529;outline-offset:2px}.line{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.line>*{min-width:0}.push{margin-right:auto}.box{padding:18px 20px;background:white;border:1px solid #d7e2de;border-radius:14px;margin:0 0 14px}
.layout{display:grid;grid-template-columns:minmax(0,2.15fr) minmax(265px,1fr);gap:16px}
.layout>*{min-width:0}.filters,.pair{display:grid;gap:12px;grid-template-columns:1fr 1fr}.filters{grid-template-columns:1.2fr .75fr 2fr}
#intro{margin-bottom:8px}.tag{display:inline-block;background:#eaf1f3;border-radius:6px;padding:3px 9px;color:#365965;font-size:14px}
.match{background:#d9f2e7;color:#145947}.unknown{background:#fff0d7;color:#835115}.different{background:#e9edf6;color:#3d537d}
.conflict{background:#fae6df;color:#8d3528}#question{margin:7px 0 11px}.explain{padding:10px 13px;border-left:3px solid #dc9b3e;background:#fffaee;margin:9px 0}
hr{margin:15px 0;border:none;border-top:1px solid #d7e2de}#outcome{margin-top:8px}#count{margin:8px 0}
details{border-top:1px solid #e3ebe8}summary{padding:12px 0;font-weight:650}summary span{margin-left:7px;font-weight:500}
.check{border-radius:8px;background:#f3f7f5;padding:12px;margin-bottom:8px}.check p{margin-top:4px}.check code{display:block;color:#34595c;margin-top:4px;font-size:13px}
.warn{font-size:14px;color:#774c24;margin:4px 0 12px}aside p{margin:8px 0}textarea{min-height:112px;resize:vertical}
#io{min-height:22px;margin-top:8px}#checked{width:auto;margin:0;accent-color:#126b5d}#priority{max-height:400px;overflow:auto}
#priority div{border-top:1px solid #dce7e2;padding:10px 0}#priority small{display:block}
#priority button{font-size:14px;margin:6px 4px 0 0;padding:4px 9px}
#key{display:block;font-size:12px;color:#546a72}#file{display:none}progress{width:100%;height:10px;accent-color:#116659}ol{padding-left:22px;margin:6px 0}
@media(max-width:790px){.layout{display:flex;flex-direction:column;gap:0}.filters{grid-template-columns:1fr 1fr}.filters label:last-child{grid-column:1/-1}
.box{padding:14px}.line{gap:7px}h2{font-size:19px}summary span{margin-left:5px}.tag{font-size:13px;padding:3px 6px}select{padding:9px}}
</style></head>
<body><header><div><small>见引　/　实验准备　·　团队本机使用</small><h1>无线鼠标开发题核查</h1>
<p id="intro"></p><p>候选记录尚未核实，不能据此确认产品规格。开发题不作独立留出题，笔记不计入人工标注或审批。</p></div></header>
<main>
<section class="box">
<div class="filters">
<label>查找题文、编号或目标型号<input type="search" id="filter" placeholder="输入关键词"></label>
<label>题目来源<select id="source"><option value="">全部来源</option><option value="original">原有题</option><option value="draft">新增拟题</option></select></label>
<label>选择题目<select id="pick"></select></label>
</div>
<div class="line" style="margin-top:12px"><small class="push" id="summary"></small>
<button id="near" aria-pressed="false">仅看缺一个品牌</button><button id="reset">清除筛选</button><button id="next">下一道未检查</button></div>
</section>
<div class="layout">
<div><section class="box" id="detail">
<div class="line"><small id="id" class="push"></small><span class="tag" id="target"></span></div>
<h2 id="question"></h2><strong>逐项核对</strong><ol id="needs"></ol>
<p class="explain" id="boundary"></p><p id="outcome"></p><p class="note">型号按品牌合并计数。同一品牌的不同型号不能拼接证据。缺少字段时保留未知。</p>
<hr><div class="pair">
<label>品牌<select id="brand"></select></label><label>候选字段判断<select id="state"></select></label>
</div><p id="count" class="note"></p><div id="rows"></div></section>
<p class="box" id="empty" hidden>没有符合筛选条件的题目。试试清除筛选。</p></div>
<aside><section class="box"><h3>本机核查笔记</h3><p id="progress"></p><progress id="meter" aria-label="已检查题目"></progress>
<label>当前题的疑点或需补资料<textarea maxlength="2000" id="memo" placeholder="记下要核实的型号、条件或事实编号。请勿填入个人或保密资料。"></textarea></label>
<label class="line" style="margin:12px 0"><input type="checkbox" id="checked">我已检查本题，仅标记个人进度</label>
<div class="line"><button id="save" class="primary">下载笔记</button><button id="restore">导入笔记</button><input id="file" type="file" accept=".json"></div>
<p id="io" role="status" class="note"></p><small>离开前请下载 JSON。笔记仅保存在当前页面内存中。导入只接受同版文件，不会覆盖已有的不同笔记。</small></section>
<section class="box"><h3>优先补哪些字段</h3><p id="absent" class="note"></p><p class="note">按同品牌未知或冲突字段涉及的题数排序。仅核口径的题、已因其他字段排除的型号不计。点击题号查看。</p>
<div id="priority"></div><hr><small>题目版本和资料摘要</small><code id="key"></code></section>
</aside></div></main>
<script type="application/json" id="data">__DATA__</script>
<script>
'use strict';
const $=id=>document.getElementById(id),report=JSON.parse($('data').textContent),qs=report.questions;
const names={match:'候选相符',unknown:'资料不足',different:'条件不同',conflict:'有冲突'};
const titles={original:'原有题',draft:'新增拟题'};
const notes=new Map(),keyset=new Set(qs.map(q=>q.id)),format='mouse-workshop-notes-1';
const add=(p,t,v,c='')=>{const el=document.createElement(t);el.textContent=v;el.className=c;p.append(el);return el};
const put=(id,v)=>$(id).textContent=v;
const current=()=>qs.find(q=>q.id===$('pick').value);
const mark=(p,state)=>add(p,'span',names[state],'tag '+state);
function select(id,values,title){
 const el=$(id),last=el.value;el.replaceChildren(new Option(title,''));
 for(const [key,text] of values)el.add(new Option(text,key));
 if(values.some(pair=>pair[0]===last))el.value=last;
}
put('intro','共 '+qs.length+' 道开发题，其中新增拟题 '+qs.filter(q=>q.source==='draft').length+' 道。已批准 '+report.approved+' 道，正式回答 '+report.formal+' 条。');
put('key',report.version+' · '+report.digest);
put('absent',(report.absent_brands||[]).length?report.absent_brands.join('、')+'没有候选型号，未列入统计。罗技自动获取已停止，须先核实书面许可。':'');
for(const item of report.priorities){
 const el=add($('priority'),'div','');
 add(el,'strong',item.brand+'　'+item.attribute);add(el,'small',item.questions+' 道题 · '+item.products+' 个型号');
 for(const id of item.question_ids||[]){
  const index=qs.findIndex(q=>q.id===id);
  if(index<0)continue;
  const button=add(el,'button','第 '+(index+1)+' 题');
  button.title=qs[index].text;
  button.onclick=()=>{
   $('reset').click();$('pick').value=id;show();
   $('brand').value=item.brand;showRows();$('pick').focus();
  };
 }
}
if(!report.priorities.length)put('priority','暂无待补字段统计。');
select('state',Object.entries(names),'全部判断');
function showRows(){
 const q=current();if(!q)return;
 const visible=q.rows.filter(r=>(!$('brand').value||r.brand===$('brand').value)&&(!$('state').value||r.state===$('state').value));
 visible.sort((a,b)=>Number(b.product===q.target)-Number(a.product===q.target));
 put('count',visible.length?'显示 '+visible.length+' / '+q.rows.length+' 个型号，展开可见逐项判断和来源编号。':'当前筛选下没有型号。');
 $('rows').replaceChildren();
 for(const [i,row] of visible.entries()){
  const item=add($('rows'),'details','');item.open=i===0;
  const title=add(item,'summary',row.name);
  if(row.product===q.target)add(title,'span','目标候选','tag');
  mark(title,row.state);
  row.checks.forEach((c,j)=>{
   const check=add(item,'div','','check');add(check,'strong',q.needs[j]);mark(check,c.state);
   add(check,'p','候选记录　'+c.value);add(check,'p',c.reason,'note');
   add(check,'code',c.ids.length?'事实编号　'+c.ids.join('、'):'无对应事实编号');
  });
  if(row.caution)add(item,'p',row.caution,'warn');
 }
}
function progress(){
 const done=qs.filter(q=>notes.get(q.id)?.checked).length;
 $('meter').max=qs.length;$('meter').value=done;
 put('progress','已检查 '+done+' / '+qs.length+' 道');
 $('next').disabled=!Array.from($('pick').options).some(o=>!notes.get(o.value)?.checked);
}
function show(){
 const q=current();
 $('detail').hidden=!q;$('empty').hidden=!!q;
 $('memo').disabled=$('checked').disabled=!q;
 $('memo').value=notes.get(q?.id)?.note||'';$('checked').checked=!!notes.get(q?.id)?.checked;
 progress();if(!q)return;
 put('id',titles[q.source]+' · '+q.id+' · '+q.family);
 put('target','目标候选　'+(q.rows.find(r=>r.product===q.target)?.name||q.target));
 put('question',q.text);put('boundary',q.boundary);
 $('needs').replaceChildren();q.needs.forEach(n=>add($('needs'),'li',n));
 put('outcome',q.gap===null?'仅核口径，保留未知，不比较品牌。':'候选字段相符的品牌　'+(q.matched_brands.join('、')||'暂无')+'。尚缺 '+q.gap+' 个品牌。');
 select('brand',[...new Set(q.rows.map(r=>r.brand))].map(x=>[x,x]),'全部品牌');showRows();
}
function list(){
 const term=$('filter').value.trim().toLowerCase(),source=$('source').value,prev=$('pick').value;
 const group=qs.filter(q=>(!near||q.gap===1)&&(!source||source===q.source)&&[q.id,q.text,q.family,...q.needs,...q.rows.filter(r=>r.product===q.target).map(r=>r.name)].some(v=>v.toLowerCase().includes(term)));
 $('pick').replaceChildren();
 for(const q of group)$('pick').add(new Option((qs.indexOf(q)+1)+' · '+q.text,q.id));
 if(group.some(q=>q.id===prev))$('pick').value=prev;
 put('summary','找到 '+group.length+' / '+qs.length+' 道题');show();
}
$('source').onchange=list;$('filter').oninput=list;$('pick').onchange=show;
$('brand').onchange=$('state').onchange=showRows;
let near=false;
function nearMode(enabled){
 near=enabled;$('near').setAttribute('aria-pressed',String(near));
 put('near',near?'取消品牌筛选':'仅看缺一个品牌');list();
}
$('near').onclick=()=>nearMode(!near);
$('reset').onclick=()=>{for(const id of ['filter','source','brand','state'])$(id).value='';nearMode(false)};
$('next').onclick=()=>{
 const pick=$('pick');
 for(let i=1;i<=pick.options.length;i++){
  const at=(pick.selectedIndex+i)%pick.options.length;
  if(!notes.get(pick.options[at].value)?.checked){pick.selectedIndex=at;show();pick.focus();break}
 }
};
function edit(){
 const q=current();if(!q)return;
 const note=$('memo').value, checked=$('checked').checked;
 if(note||checked)notes.set(q.id,{id:q.id,note,checked});else notes.delete(q.id);
 progress();put('io','有改动，请下载笔记。');
}
$('memo').oninput=$('checked').onchange=edit;
$('save').onclick=()=>{
 const data={format,version:report.version,digest:report.digest,notes:Array.from(notes.values())};
 const a=document.createElement('a');a.download='无线鼠标开发题笔记.json';
 a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);put('io','已请求下载，请确认文件已保存。');
};
function fields(v,keys){
 return v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===keys.length&&keys.every(k=>Object.hasOwn(v,k));
}
$('restore').onclick=()=>$('file').click();
$('file').onchange=async()=>{
 const file=$('file').files[0];$('file').value='';if(!file)return;
 try{
  if(file.size>1000000)throw Error();
  const data=JSON.parse(await file.text());
  if(!fields(data,['format','version','digest','notes'])||data.format!==format||data.version!==report.version||data.digest!==report.digest||
     !Array.isArray(data.notes)||data.notes.length>qs.length)throw Error();
  const draft=new Map();
  for(const x of data.notes){
   if(!fields(x,['id','checked','note'])||!keyset.has(x.id)||draft.has(x.id)||typeof x.checked!=='boolean'||typeof x.note!=='string'||x.note.length>2000)throw Error();
   const old=notes.get(x.id);
   if(old&&(old.note!==x.note||old.checked!==x.checked)){put('io','同一题已有不同的笔记，整份文件未导入。请先下载当前笔记。');return}
   draft.set(x.id,x);
  }
  draft.forEach((v,k)=>notes.set(k,v));show();put('io','已导入同版笔记 '+draft.size+' 条。');
 }catch{put('io','文件格式或版本不符，原笔记未变。')}
};
list();
</script></body></html>"""
