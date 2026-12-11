const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const icons = {
  shield:'M12 22s7-3 7-10V5l-7-3-7 3v7c0 7 7 10 7 10z M9 12l2 2 4-4',
  grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  brief:'M3 7h18v14H3z M8 7V4h8v3 M3 13h18 M10 13v2h4v-2',
  file:'M6 3h8l4 4v14H6z M14 3v5h4 M9 13h6 M9 17h6',
  list:'M8 6h12 M8 12h12 M8 18h12 M3 6h1 M3 12h1 M3 18h1',
  chat:'M20 17H9l-5 4V4h16z M8 9h8 M8 13h6',
  calc:'M5 3h14v18H5z M8 7h8 M8 11h1 M14 11h1 M8 15h1 M14 15h1 M8 18h1 M14 18h1',
  send:'M3 4l18 8-18 8 4-8-4-8z M7 12h14',
  layers:'M12 3l9 5-9 5-9-5 9-5z M3 12l9 5 9-5 M3 16l9 5 9-5',
  history:'M3 12a9 9 0 1 1 2 6 M3 4v8h8 M12 7v6l4 2',
  lock:'M6 10h12v11H6z M9 10V7a3 3 0 0 1 6 0v3 M12 14v3',
  plus:'M12 5v14 M5 12h14', arrow:'M4 12h15 M13 6l6 6-6 6', chev:'M9 6l6 6-6 6',
  calendar:'M4 6h16v15H4z M8 3v6 M16 3v6 M4 11h16',
  check:'M4 12l5 5L20 6', quote:'M5 6h14v13H5z M8 10h8 M8 14h5',
  warning:'M12 3l10 18H2L12 3z M12 9v5 M12 17h.01',
  download:'M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5',
  close:'M6 6l12 12 M18 6L6 18', upload:'M12 16V4 M7 9l5-5 5 5 M4 16v5h16v-5',
};
const icon = (name,size=17) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
let page = 'dashboard', token, opportunities = [], selected, audience = 'Customer', previewData, templates, historyRows, noticeTimer, savedWorkspace=false;
const categories = ['Solution','Professional Services','Managed Security Services'];
const headers = ['Option','Category','Description','Qty','Unit','Billing','Periods','Currency','Unit sell','Total'];
const nav = [
  ['dashboard','Overview','grid'],['opportunities','Opportunities','brief'],
  ['documents','Tender Documents','file'],['requirements','Requirement Register','list'],
  ['questions','Clarifications','chat'],['costs','Cost Sheets & BOQ','calc'],
  ['proposal','Proposal & Export','send'],['templates','Template Mapping','layers'],['history','Version History','history']
];
const stageNames = ['Intake','Requirements','Clarifications','Costing','Proposal','Ready'];
const workflowPages = ['documents','requirements','questions','costs','proposal','proposal'];
const textInput = (label,name,value='',more='') => `<label>${label}<input name="${name}" value="${esc(value)}" ${more}></label>`;
const textarea = (label,name,value='',more='') => `<label class="wide">${label}<textarea name="${name}" ${more}>${esc(value)}</textarea></label>`;
const select = (label,name,values,value) => `<label>${label}<select name="${name}">${values.map(option => `<option ${option===value?'selected':''}>${esc(option)}</option>`).join('')}</select></label>`;
const button = (label,action,{glyph='',primary=false,attributes=''}={}) => `<button type="button" class="btn ${primary?'primary':''}" data-action="${action}" ${attributes}>${glyph?icon(glyph,15):''}${label}</button>`;
const go = (label,target,glyph='') => button(label,'go',{glyph,attributes:`data-page="${target}"`});
const tag = (label,color='') => `<span class="tag ${color}">${esc(label)}</span>`;
const panel = (title,body,action='') => `<section class="panel"><div class="panel-header"><h2>${title}</h2>${action}</div>${body}</section>`;
const empty = message => `<div class="empty">${message}</div>`;
const table = (headers,rows) => `<div class="table-wrap"><table><thead><tr>${headers.map(h=>`<th scope="col">${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const money = number => new Intl.NumberFormat('en',{minimumFractionDigits:2,maximumFractionDigits:2}).format(number);
const date = value => value ? new Date(value.length===10?value+'T00:00:00Z':value).toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric'}) : 'Date pending';
const op = () => opportunities.find(item=>item.id===selected);
const openQuestions = state => state.questions.filter(q=>!q.answer?.trim());
const pendingQuote = state => state.costs.filter(c=>!c.quote?.trim());
const priced = state => state.costs.filter(c=>String(c.cost??'').trim() && String(c.sell??'').trim() && Number(c.quantity)>0 && c.currency?.length===3);
const pct = state => state.costs.length ? Math.round(priced(state).length/state.costs.length*100) : 0;

async function api(path,{method='GET',body}={}) {
  const response = await fetch('/api'+path,{method,headers:{'X-Workspace-Token':token??'',...(body instanceof FormData?{}:{'Content-Type':'application/json'})},
    body:body instanceof FormData?body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok) {
    const error = await response.json().catch(()=>({}));
    throw Error(typeof error.detail==='string'?error.detail:'Unable to complete the action.');
  }
  return response;
}
const read = async (path, options) => (await api(path,options)).json();
function notify(text,error=false) {
  clearTimeout(noticeTimer);
  $('notice').textContent=text;
  $('notice').className=error?'error':'';
  $('notice').style.display='block';
  noticeTimer=setTimeout(()=>$('notice').style.display='none',5000);
}
function setState(state) {
  const index=opportunities.findIndex(item=>item.id===state.id);
  if(index<0) opportunities.push(state);
  else opportunities[index]=state;
  selected=state.id;
  sessionStorage.setItem('amcc-opportunity',selected);
}
async function update(changes, message='Changes saved.') {
  setState(await read('/opportunities/'+selected,{method:'PUT',body:{...changes,revision:op().revision}}));
  notify(message);
  await show(page);
}
function title(name,subtitle,action='') {
  return `<div class="heading"><div><h1>${name}</h1><p class="muted">${subtitle}</p></div>${action}</div>`;
}
function sidebar() {
  const groups=[['WORKSPACE',nav.slice(0,2)],['TENDER WORKFLOW',nav.slice(2,7)],['ADMINISTRATION',nav.slice(7)]];
  return `<div class="brand"><div class="brand-icon">${icon('shield',23)}</div><span>Account Manager<small>Command Center</small></span></div>
  ${groups.map(([label,list])=>`<div class="side-caption">${label}</div><nav class="nav">${list.map(([key,label,glyph])=>`<button title="${label}" ${key===page?'aria-current="page"':''} class="${key===page?'active':''}" data-action="go" data-page="${key}">${icon(glyph)}<span class="label">${label}</span></button>`).join('')}</nav>`).join('')}
  <div class="bottom"><div class="private">${icon('lock',14)}<span>Private workspace</span></div><div class="profile"><div class="avatar">MG</div><span>Mohamad Ghanem<small>Account manager</small></span></div></div>`;
}
function topbar() {
  return `<div class="crumb">${icon('grid',14)} Workspace ${icon('chev',13)} <strong>${nav.find(n=>n[0]===page)?.[1]??'Overview'}</strong></div>
  <div class="top-actions">${button('Session','session',{glyph:'lock'})}${op()?button('Upload files','upload',{glyph:'upload'}):''}${button('New opportunity','new',{glyph:'plus',primary:true})}</div>`;
}
function opportunitiesTable(states) {
  return table(['Opportunity','Stage','Deadline','Costing'],states.map(state=>[
    `<button class="row-button" data-action="select" data-id="${state.id}">${esc(state.title)}</button><div class="muted small">${esc(state.customer||state.reference||'Customer pending')}</div>`,
    tag(state.stage,state.stage==='Ready'?'green':'blue'),`<span class="nowrap">${date(state.deadline)}</span>`,
    `<strong>${pct(state)}%</strong><div class="bar" aria-hidden="true"><div style="width:${pct(state)}%"></div></div>`
  ]));
}
function dashboard() {
  if(!op()) return title('Tender workspace','Start a local session to analyze and price a tender.')+
    panel('No opportunities',`<div class="pad"><p class="muted">Create an opportunity, upload your files, then select Analyze pending files.</p>
    <div class="actions" style="margin-top:12px">${button('New opportunity','new',{glyph:'plus',primary:true})}
    ${savedWorkspace?button('Load saved workspace','session-load',{glyph:'history'}):''}</div></div>`);
  const state=op(), costing=pct(state), unanswered=openQuestions(state).length, pending=pendingQuote(state).length;
  const upcoming=opportunities.filter(item=>item.stage!=='Ready'&&item.deadline).sort((a,b)=>a.deadline.localeCompare(b.deadline))[0];
  const metrics=[['Active opportunities',opportunities.filter(o=>o.stage!=='Ready').length,'Across the workspace','brief','opportunities'],
    ['Next submission',upcoming?date(upcoming.deadline):'Pending',upcoming?.reference||'Confirm the tender deadline','calendar','opportunities'],
    ['Open clarifications',opportunities.reduce((n,o)=>n+openQuestions(o).length,0),'Across all audiences','chat','questions'],
    ['Pending quotes',opportunities.reduce((n,o)=>n+pendingQuote(o).length,0),'Cost lines without a quote reference','quote','costs']];
  const active=Math.max(0,stageNames.indexOf(state.stage));
  const next=[
    [unanswered?'Resolve open clarifications':'Review clarification answers',`${unanswered} open across customer, vendor, and presales.`,'questions','chat',unanswered?'amber':'blue'],
    [pending?'Follow up on pending quotes':'Verify vendor quote coverage',`${pending} cost lines without a quote reference.`,'costs','quote',pending?'amber':'blue'],
    ['Review the financial proposal','Check the customer BOQ and commercial terms.','proposal','check','']
  ];
  return title('Tender workspace','Track submissions, close costing gaps, and prepare financial proposals.')+
    `<div class="metrics">${metrics.map(([label,value,description,glyph,target])=>`<button class="metric" data-action="go" data-page="${target}"><div class="metric-head"><span>${label}</span><span class="metric-icon">${icon(glyph,15)}</span></div><strong>${esc(value)}</strong><small>${esc(description)}</small></button>`).join('')}</div>
    <section class="hero"><div class="hero-content"><div class="hero-row"><div><div class="eyebrow">Selected opportunity</div><div class="hero-title"><h2>${esc(state.title)}</h2></div>
    <div class="hero-meta"><span>${esc(state.customer||'Customer pending')}</span>${state.reference?`<span>·</span><span>${esc(state.reference)}</span>`:''}<span>·</span>${icon('calendar',13)}<span>${date(state.deadline)}</span></div></div>${button('Opportunity details','edit-opportunity',{glyph:'arrow'})}</div>
    <div class="steps">${stageNames.map((step,i)=>`<button class="${i===active?'current':i<active?'completed':''}" data-action="go" data-page="${workflowPages[i]}"><span>${i<active?icon('check',12):i+1}</span>${step}</button>`).join('')}</div></div></section>
    <div class="dashboard-grid"><div class="stack">${panel('Opportunity pipeline',opportunitiesTable(opportunities.slice(0,5)),buttonLink('View all','opportunities'))}
    ${panel('Next actions',next.map(([label,detail,target,glyph,color])=>`<div class="item"><span class="item-icon ${color}">${icon(glyph,15)}</span><div class="item-copy"><button class="row-button" data-action="go" data-page="${target}">${label}</button><p>${detail}</p></div><button class="link" data-action="go" data-page="${target}" aria-label="${label}">${icon('chev',15)}</button></div>`).join(''))}
    </div><div class="stack">${panel('Costing progress',`<div class="pad"><div class="summary-line"><strong>${costing}% priced</strong><span class="muted">${priced(state).length} of ${state.costs.length} lines</span></div><div class="bar"><div style="width:${costing}%"></div></div>
    <div style="margin-top:14px">${categories.map(category=>`<div class="summary-line"><span>${category}</span><strong>${state.costs.filter(c=>c.category===category).length}</strong></div>`).join('')}</div></div><div class="status-strip">${icon('shield',14)} Internal costs stay in the workspace and Excel.</div>`,buttonLink('Open costing','costs'))}
    ${panel('Tender files',state.docs.length?state.docs.slice(0,4).map(d=>`<div class="item"><span class="item-icon blue">${icon('file',15)}</span><div class="item-copy"><a href="/api/files/${d.id}">${esc(d.name)}</a><p>${esc(d.kind)}</p></div></div>`).join(''):empty('Upload the tender to get started.'),buttonLink('Manage files','documents'))}</div></div>`;
}
function buttonLink(label,target) {
  return `<button class="link" data-action="go" data-page="${target}">${label} ${icon('chev',13)}</button>`;
}
function scoped(name,description,content,action='') {
  return title(name,`${esc(op().title)} · ${description}`,action)+content;
}
function sources(r) {
  const d=op().docs.find(d=>d.id===r.file);
  return d?`<a class="source" href="/api/files/${d.id}">${esc(d.name)}</a><div class="muted small">${esc(r.where)}</div>`:
    `<span class="muted small">${esc(r.where||'Manual entry')}</span>`;
}
function requirements() {
  const rows=op().requirements.map((r,i)=>[`<div class="long">${esc(r.text)}</div>${r.flag?`<div style="margin-top:5px">${tag(r.flag,'amber')}</div>`:''}`,
    `${esc(r.type)}${r.mandatory?'<div><strong>Mandatory</strong></div>':''}`,sources(r),tag(r.status,r.status==='Needs review'?'amber':'green'),
    button('Review','req',{attributes:`data-index="${i}"`})]);
  return scoped('Requirement register','Review extracted text and confirm its source.',panel('Extracted requirements', rows.length?table(['Requirement','Type','Source','Status',''],rows):empty('Upload a tender or add a requirement.')),
    button('Add requirement','req',{glyph:'plus',primary:true}));
}
function questionView() {
  const qs=op().questions.map((q,i)=>({q,i})).filter(({q})=>q.audience===audience);
  return scoped('Clarifications','Resolve gaps that affect scope, sizing, or price.',
    `<div class="tabs" role="group" aria-label="Questionnaire audience">${['Customer','Vendor','Internal presales'].map(name=>`<button class="btn ${name===audience?'active':''}" data-action="audience" data-value="${name}">${name}</button>`).join('')}</div>`+
    panel(audience+' questionnaire',qs.length?table(['Question and impact','Source requirement','Answer / affected lines','Status',''],qs.map(({q,i})=>{
      const r=op().requirements.find(r=>r.id===q.requirement);
      return [`<div class="long"><strong>${esc(q.missing)}</strong><div class="muted">${esc(q.impact)}</div></div>`,
        r?`${sources(r)}<span class="small muted">${esc(r.text.slice(0,145))}</span>`:'—',
        `${esc(q.answer||'Awaiting answer')}${q.affects?`<div class="muted small">${esc(q.affects)}</div>`:''}`,
        tag(q.answer?'Answered':q.blocking?'Blocks costing':'Open',q.answer?'green':q.blocking?'amber':'blue'),
        button('Edit','question',{attributes:`data-index="${i}"`})];
    })):empty('No questions for this audience.'),button('Download editable Word','questionnaire',{glyph:'download'})),
    button('Add question','question',{glyph:'plus',primary:true}));
}
function costing() {
  const state=op();
  return scoped('Cost sheets & BOQ','Build the internal P&L and customer selling schedule.',
    `<div class="tab-stack">${categories.map(cat=>{
      const rows=state.costs.map((c,i)=>({c,i})).filter(({c})=>c.category===cat);
      return panel(cat,rows.length?table(['Line / customer description','Vendor / SKU','Quantity / unit','Billing','Currency','Unit cost','Unit sell','Quote',''],rows.map(({c,i})=>[
        `<div class="long"><strong>${esc(c.description||'Pending description')}</strong><div class="muted small">${esc(c.id)} · ${esc(c.option||'Base')}${c.role?' · '+esc(c.role):''}</div></div>`,
        `${esc(c.vendor||'—')}<div class="muted small">${esc(c.sku)}</div>`,`${esc(c.quantity||'—')} ${esc(c.unit)}`,
        `${esc(c.billing||'—')} ${c.billing!=='One-time'?esc(c.periods||'') : ''}${c.coverage?`<div class="small muted">${esc(c.coverage)}</div>`:''}`,
        esc(c.currency||'—'),c.cost!==''&&c.cost!=null?esc(money(c.cost)):tag('Pending','amber'),c.sell!==''&&c.sell!=null?esc(money(c.sell)):tag('Pending','amber'),
        esc(c.quote||'Pending'),button('Edit','cost',{attributes:`data-index="${i}"`})
      ])):empty('No cost lines in this category.'),button('Add line','cost',{glyph:'plus',attributes:`data-category="${cat}"`}));
    }).join('')}</div>`,button('From requirement','convert',{primary:true,glyph:'plus'}));
}
function proposal() {
  const result=previewData;
  const state=op();
  const blocking=result.issues.some(issue=>issue.blocking);
  return scoped('Proposal & export','Review customer-facing content and validate the export package.',
  `<div class="tab-stack">
  ${!result.mapped?`<div class="callout">Standard Excel and Word layouts are available. Upload both originals and approve their mappings to use your own templates. ${buttonLink('Open template mapping','templates')}</div>`:''}
  ${panel('Validation',result.issues.length?`<div class="pad">${result.issues.map(issue=>`<div class="summary-line"><span>${esc(issue.text)}</span>${tag(issue.blocking?'Blocking':'Review','amber')}</div>`).join('')}</div>`:`<div class="status-strip">${icon('check',15)} Pricing review passed. Template validation runs during export.</div>`)}
  ${panel('Customer BOQ preview',result.rows.length?table(headers,result.rows.map(row=>row.map(esc))):empty('No priced lines to preview.'))}
  <div class="two">
  ${panel('Commercial terms',`<div class="pad">${esc(state.terms||'No opportunity-specific terms entered.')}</div>`,button('Edit terms','terms'))}
  ${panel('Account manager contact',`<div class="pad"><strong>Mohamad Ghanem</strong><div>Account manager</div><div>0549508023</div><div>mghanem@is.com.sa</div></div>`)}
  </div>
  ${panel('P&L reconciliation',result.totals.length?table(['Option','Currency','Internal cost','Customer sell','Gross profit','Margin'],result.totals.map(t=>[
      esc(t.option),esc(t.currency),money(t.cost),money(t.sell),money(t.profit),t.margin==null?'—':esc(t.margin)+'%'
    ])):empty('Totals will appear when you price a line.'))}
  ${panel('Export package',`<div class="pad"><label class="tick"><input type="checkbox" id="approved"> I reviewed the customer-facing BOQ and commercial terms.</label>
    ${result.issues.some(i=>!i.blocking)?'<label class="tick"><input type="checkbox" id="marginApproved"> I reviewed the margin warnings.</label>':''}
    ${button('Download Excel and Word','export',{glyph:'download',primary:true,attributes:blocking?'disabled':''})}
    ${result.mapped?'<label class="tick"><input type="checkbox" id="standard"> Use the standard layouts for this download</label>':'<p class="small muted">This download uses the standard layouts.</p>'}</div>`)}
  </div>`);
}
function templatePage() {
  return title('Template mapping','Inspect your Office files and approve the destinations before exporting.')+
    `<div class="tab-stack">${['xlsx','docx'].map(ext=>{
      const entry=templates[ext], isBook=ext==='xlsx';
      const example=isBook?[{sheet:'Internal P&L',start:5,end:24,columns:{description:'B',quantity:'G',currency:'H',cost:'I',sell:'J',billing:'K',periods:'L',line_cost:'P',line_sell:'Q'},
          reconcile:[{cell:'P26',field:'cost',currency:'SAR',option:'Base'},{cell:'Q26',field:'sell',currency:'SAR',option:'Base'},
          {cell:'Q27',field:'profit',currency:'SAR',option:'Base'}]},
          {sheet:'Customer BOQ',start:5,end:24,columns:{description:'C',quantity:'D',currency:'H',sell:'I',billing:'F',periods:'G',line_sell:'J'},
          reconcile:[{cell:'J26',field:'boq',currency:'SAR',option:'Base'}]}]:
        {table:0,prototype:1,columns:Object.fromEntries(headers.map((h,i)=>[h,i])),contact:[7],title:1,customer:2,terms:5};
      const suggested=isBook?entry?.inspection.sheets.map(s=>s.proposal).filter(Boolean):null;
      return panel(isBook?'Excel P&L and BOQ':'Word financial proposal',
        `<div class="pad"><div class="actions">${entry?tag(entry.mapping?'Mapping approved':'Awaiting mapping review',entry.mapping?'green':'amber'):tag('Original template missing','amber')}
        </div>
        ${entry?`<p style="margin-top:9px"><strong>${esc(entry.name)}</strong></p>
        <details class="details"><summary>Inspect ${isBook?'sheets, cell addresses and formula text':'paragraphs and tables'}</summary><pre>${esc(JSON.stringify(entry.inspection,null,2))}</pre></details>
        <p class="small muted" style="margin-top:10px">${isBook?'Set a sheet, start and end row, and column letters. Add category-specific ranges when needed. Add reconcile entries for cost, sell, profit and boq by currency and option. Approve only confirmed input ranges.':'Use zero-based indices. Contact supports one paragraph or four paragraphs. For a table cell use [table, row, column, paragraph].'}</p>
        <form data-form="mapping" data-ext="${ext}" data-id="${entry.id}"><label style="margin-top:7px">Proposed mapping<textarea class="mono" name="mapping" rows="11" required>${esc(JSON.stringify(entry.mapping??(suggested?.length?suggested.map((r,i)=>({...r,reconcile:example[i]?.reconcile??[]})):example),null,2))}</textarea></label><div class="form-actions"><button class="btn primary">Approve mapping</button></div></form>`:
        '<p class="muted small" style="margin-top:8px">Upload your original to inspect its structure.</p>'}</div>`,button('Upload template','upload-template',{glyph:'upload',attributes:`data-ext="${ext}"`}));
    }).join('')}</div>`;
}
function history() {
  return scoped('Version history','Saved snapshots for this opportunity.',
    panel('Snapshots',historyRows.length?table(['Version','Saved','Requirements','Questions','Cost lines',''],historyRows.map(row=>[
      'Version '+row.id,esc(date(row.recorded)),row.body.requirements.length,row.body.questions.length,row.body.costs.length,
      button('Inspect','inspect-version',{attributes:`data-id="${row.id}"`})
    ])):empty('No snapshots yet.')),button('Save snapshot','snapshot',{glyph:'history',primary:true}));
}
async function show(target) {
  page=target;
  if(!op()&&!['dashboard','opportunities','templates'].includes(page)) page='dashboard';
  if(page==='proposal') previewData=await read('/opportunities/'+selected+'/preview');
  if(page==='templates') templates=await read('/templates');
  if(page==='history') historyRows=await read('/opportunities/'+selected+'/versions');
  $('sidebar').innerHTML=sidebar();
  $('topbar').innerHTML=topbar();
  const views={dashboard,requirements,questions:questionView,costs:costing,proposal,templates:templatePage,history,
    opportunities:()=>title('Opportunities','Select a tender or create an opportunity.',button('New opportunity','new',{glyph:'plus',primary:true}))+
      panel('Opportunity pipeline',opportunities.length?opportunitiesTable(opportunities):empty('Create an opportunity to begin.')),
    documents:()=>scoped('Tender documents','Upload tender files, annexes, and vendor quotes.',
      panel('Uploaded files',op().docs.length?table(['File','Type','Analysis',''],op().docs.map(d=>[
        esc(d.name),tag(d.kind),tag(d.analyzed?'Analyzed':'Pending',d.analyzed?'green':'amber'),`<a class="link" href="/api/files/${d.id}">Download original ${icon('download',13)}</a>`
      ])):empty('Upload the RFP or RFQ to start extracting requirements.')),
      `<div class="actions">${button('Upload files','upload',{glyph:'upload'})}${button('Analyze pending files','analyze',{primary:true,attributes:op().docs.some(d=>!d.analyzed)?'':'disabled'})}</div>`)};
  $('view').innerHTML=views[page]();
}
function dialog(title,form,fields,{index='',submit='Save',remove='',attributes=''}={}) {
  $('dialog').innerHTML=`<div class="dialog-head"><h2>${title}</h2>${button('', 'close',{glyph:'close',attributes:'aria-label="Close"'})}</div>
  <form class="dialog-body" data-form="${form}" data-index="${index}" ${attributes}><div class="form-grid">${fields}</div>
  <div class="form-actions">${remove?button('Remove','remove',{attributes:`data-kind="${remove}" data-index="${index}"`}):''}<button class="btn primary">${submit}</button></div></form>`;
  if(!$('dialog').open) $('dialog').showModal();
}
function opportunityDialog(edit) {
  const state=edit?op():{};
  dialog(edit?'Opportunity details':'New opportunity','opportunity',
    textInput('Opportunity name','title',state.title,'required maxlength="150"')+
    textInput('Customer','customer',state.customer)+textInput('Tender reference','reference',state.reference)+
    textInput('Submission date','deadline',state.deadline,'type="date"')+
    (edit?select('Workflow stage','stage',stageNames.filter(s=>s!=='Ready'||state.stage==='Ready'),state.stage):''),
    {submit:edit?'Save details':'Create opportunity',attributes:`data-edit="${edit}"`});
}
function reqDialog(index) {
  const r=op().requirements[index]??{};
  dialog(r.id?'Review requirement':'Add requirement','requirement',
    textarea('Requirement text','text',r.text,'required')+textInput('Type','type',r.type||'Technical')+
    select('Status','status',['Needs review','Reviewed','Excluded'],r.status)+
    select('Mandatory','mandatory',['No','Yes'],r.mandatory?'Yes':'No')+
    textInput('Source location','where',r.where)+textarea('Review flag or presales note','flag',r.flag),{index});
}
function requirementField(value) {
  return `<label class="wide">Source requirement<select name="requirement"><option value="">Select a requirement</option>${op().requirements.map(r=>
    `<option value="${esc(r.id)}" ${r.id===value?'selected':''}>${esc(r.where)} · ${esc(r.text.slice(0,110))}</option>`).join('')}</select></label>`;
}
function questionDialog(index) {
  const q=op().questions[index]??{};
  dialog(q.missing?'Edit clarification':'Add clarification','question',
    requirementField(q.requirement)+textarea('What information is missing?','missing',q.missing,'required')+
    textarea('Sizing or pricing impact','impact',q.impact,'required')+
    select('Who should answer?','audience',['Customer','Vendor','Internal presales'],q.audience||audience)+
    select('Blocks costing','blocking',['Yes','No'],q.blocking===false?'No':'Yes')+
    textarea('Answer','answer',q.answer)+textarea('Affected cost line IDs or assumptions','affects',q.affects),
    {index,remove:index!==undefined?'questions':''});
}
function costDialog(index,category,requirement) {
  const c=op().costs[index]??{};
  dialog(c.id?'Edit cost line':'Add cost line','cost',
    requirementField(c.requirement||requirement?.id)+
    textarea('Customer-facing description','description',c.description||requirement?.text,'required')+
    select('Category','category',categories,c.category||category)+textInput('Option or schedule','option',c.option||'Base')+
    textInput('Vendor','vendor',c.vendor)+textInput('SKU','sku',c.sku)+
    textInput('Quantity or effort','quantity',c.quantity,'type="number" min="0" step="any"')+textInput('Unit','unit',c.unit)+
    textInput('Currency','currency',c.currency,'maxlength="3"')+select('Billing','billing',['One-time','Monthly','Quarterly','Annual'],c.billing)+
    textInput('Contract term in billing periods','periods',c.periods,'type="number" min="1" step="1"')+
    textInput('Quote reference','quote',c.quote)+textInput('Unit cost or role rate','cost',c.cost,'type="number" min="0" step="0.01"')+
    textInput('Unit selling price','sell',c.sell,'type="number" min="0" step="0.01"')+
    textInput('Professional services role','role',c.role)+textInput('MSS coverage','coverage',c.coverage),
    {index,remove:index!==undefined?'costs':''});
}
function fileDialog(template) {
  const ext=template??'';
  dialog(ext?'Upload original template':'Upload tender documents','files',
    (ext?'':select('Document type','kind',['Tender','Annex','Vendor quote'],'Tender'))+
    `<label class="wide">Select ${ext?'Office file':'one or more files'}<input name="files" type="file" required ${ext?'accept=".'+ext+'"':'multiple accept=".txt,.md,.pdf,.docx,.xlsx,.csv"'}></label>
    <p class="muted small wide">Files are stored in this private workspace. Maximum 16 MB per file.</p>`,
    {submit:'Upload files',attributes:`data-ext="${ext}"`});
}
function downloadBlob(blob,name) {
  const url=URL.createObjectURL(blob);
  const link=document.createElement('a');
  link.href=url; link.download=name; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
document.addEventListener('click',async event=>{
  const trigger=event.target.closest('[data-action]');
  if(!trigger) return;
  const {action,page:target,id,index,category,ext,value,kind}=trigger.dataset;
  try {
    switch(action) {
      case 'go': return await show(target);
      case 'session':
        $('dialog').innerHTML=`<div class="dialog-head"><h2>Local session</h2>${button('Close','close')}</div>
          <div class="dialog-body"><p class="muted">This session stays in memory. Save a workspace to keep its opportunities, source files, versions, and template mappings on this computer.</p>
          <div class="actions" style="margin-top:14px">${button('Save workspace','session-save',{primary:true})}
          ${savedWorkspace?button('Load saved workspace','session-load')+button('Delete saved workspace','session-delete-saved'):''}
          ${button('Clear session','session-clear')}</div></div>`;
        return $('dialog').showModal();
      case 'session-save':
      case 'session-load':
      case 'session-clear':
      case 'session-delete-saved': {
        const operation=action.slice(8);
        const warning={
          save:savedWorkspace?'Replace the saved workspace with this session?':'',
          load:opportunities.length?'Replace the current session with the saved workspace?':'',
          clear:'Clear all open opportunities, uploads and mappings from this session?',
          'delete-saved':'Delete the saved workspace from this computer?'
        }[operation];
        if(warning&&!confirm(warning)) return;
        const fresh=await read('/session/'+operation,{method:'POST'});
        savedWorkspace=fresh.saved;
        opportunities=fresh.opportunities;
        selected=opportunities.find(o=>o.id===selected)?.id??opportunities[0]?.id;
        if(!selected) sessionStorage.removeItem('amcc-opportunity');
        if($('dialog').open) $('dialog').close();
        notify({save:'Workspace saved to this computer.',load:'Saved workspace loaded.',clear:'Session cleared.','delete-saved':'Saved workspace deleted.'}[operation]);
        return await show(operation==='save'?page:'dashboard');
      }
      case 'analyze': {
        trigger.disabled=true;
        try {
          setState(await read('/opportunities/'+selected+'/analyze',{method:'POST'}));
          notify('Analysis complete. Review the extracted requirements.');
          return await show('requirements');
        } finally {trigger.disabled=false;}
      }
      case 'new': return opportunityDialog(false);
      case 'edit-opportunity': return opportunityDialog(true);
      case 'select':
        selected=id;
        sessionStorage.setItem('amcc-opportunity',id);
        return await show('dashboard');
      case 'upload':return fileDialog();
      case 'upload-template':return fileDialog(ext);
      case 'close':return $('dialog').close();
      case 'req':return reqDialog(index);
      case 'question':return questionDialog(index);
      case 'cost':return costDialog(index,category);
      case 'convert':return dialog('Create cost line from requirement','convert',requirementField(''),{submit:'Continue'});
      case 'audience':audience=value;return await show('questions');
      case 'terms':return dialog('Commercial terms','terms',textarea('Customer-facing commercial terms','terms',op().terms));
      case 'questionnaire':{
        const response=await api('/opportunities/'+selected+'/questionnaire',{method:'POST',body:{audience}});
        return downloadBlob(await response.blob(),audience+' clarification questionnaire.docx');
      }
      case 'export':{
        if(!$('approved').checked) throw Error('Confirm that you reviewed the proposal preview.');
        trigger.disabled=true;
        try {
          const response=await api('/opportunities/'+selected+'/export',{method:'POST',body:{approved:true,marginApproved:$('marginApproved')?.checked,standard:!previewData.mapped||!!$('standard')?.checked,revision:op().revision}});
          downloadBlob(await response.blob(),response.headers.get('Content-Disposition')?.includes('Standard')?'Standard Financial Package.zip':'Financial Package.zip');
          const fresh=await read('/bootstrap');
          opportunities=fresh.opportunities;
          notify('Financial package downloaded. Version saved.');
          await show('proposal');
        } finally {trigger.disabled=false;}
        return;
      }
      case 'snapshot':return await update({snapshot:true},'Version saved.');
      case 'inspect-version':{
        const row=historyRows.find(row=>row.id===Number(id));
        return dialog('Version '+id,'restore',`<div class="wide"><p>${esc(row.body.title)} · ${esc(row.body.stage)}</p>
           <details class="details"><summary>View saved data</summary><pre>${esc(JSON.stringify(row.body,null,2))}</pre></details></div>`,{submit:'Restore as new version',attributes:`data-id="${id}"`});
      }
      case 'remove':{
        if(!confirm('Remove this entry from the current opportunity?')) return;
        const items=op()[kind].filter((_,i)=>i!==Number(index));
        await update({[kind]:items});
        return $('dialog').close();
      }
    }
  } catch(error) {notify(error.message,true);}
});
document.addEventListener('submit',async event=>{
  const form=event.target.closest('[data-form]');
  if(!form) return;
  event.preventDefault();
  const submit=form.querySelector('button[type="submit"],button:not([type])');
  if(submit) submit.disabled=true;
  const data=new FormData(form), values=Object.fromEntries(data);
  const {form:kind,index,ext,id,edit}=form.dataset;
  try {
    switch(kind) {
      case 'opportunity':
        if(edit==='true') await update(values,'Opportunity updated.');
        else {
          setState(await read('/opportunities',{method:'POST',body:values}));
          await show('dashboard');notify('Opportunity created.');
        }
        break;
      case 'files':
        for(const file of data.getAll('files')) {
          const payload=new FormData();
          payload.set('file',file);
          if(ext) await read('/templates/'+ext,{method:'POST',body:payload});
          else {
            payload.set('kind',values.kind);
            setState(await read('/opportunities/'+selected+'/upload',{method:'POST',body:payload}));
          }
        }
        await show(ext?'templates':'documents');notify('Files uploaded.');
        break;
      case 'requirement':{
        const items=[...op().requirements];
        const updated={...items[index],...values,mandatory:values.mandatory==='Yes'};
        if(index==='') items.push({...updated,id:crypto.randomUUID()});
        else items[index]=updated;
        await update({requirements:items});
        break;
      }
      case 'question':{
        const items=[...op().questions], updated={...values,blocking:values.blocking==='Yes'};
        if(index==='') items.push(updated);
        else items[index]=updated;
        audience=values.audience;
        await update({questions:items});
        break;
      }
      case 'convert':{
        const r=op().requirements.find(r=>r.id===values.requirement&&r.status==='Reviewed');
        if(!r) throw Error('Select a requirement with Reviewed status.');
        return costDialog(undefined,undefined,r);
      }
      case 'cost':{
        const items=[...op().costs];
        const next=Math.max(0,...items.map(c=>Number(c.id.split('-').at(-1))||0))+1;
        const updated={...values,id:items[index]?.id||'C-'+String(next).padStart(2,'0')};
        if(index==='') items.push(updated);
        else items[index]=updated;
        await update({costs:items});
        break;
      }
      case 'mapping':
        await read('/templates/'+ext,{method:'PUT',body:{id,mapping:JSON.parse(values.mapping)}});
        await show('templates');notify('Template mapping approved.');
        break;
      case 'terms':await update(values);break;
      case 'restore':
        setState(await read('/opportunities/'+selected+'/restore',{method:'POST',body:{version:Number(id),revision:op().revision}}));
        await show('history');notify('Version restored and saved.');break;
    }
    if($('dialog').open) $('dialog').close();
  } catch(error) {notify(error.message,true);}
  finally {if(submit) submit.disabled=false;}
});
(async()=>{
  try {
    const result=await read('/bootstrap');
    token=result.token;
    savedWorkspace=result.saved;
    opportunities=result.opportunities;
    selected=opportunities.find(item=>item.id===sessionStorage.getItem('amcc-opportunity'))?.id??opportunities[0]?.id;
    await show('dashboard');
  } catch(error) {notify(error.message,true);}
})();
