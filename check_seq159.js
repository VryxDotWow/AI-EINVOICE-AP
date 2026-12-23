
const toast=m=>{const t=document.getElementById('toast');const message=document.getElementById('toastMessage');if(message)message.textContent=String(m);else t.textContent=String(m);t.style.display='flex';};
let duplicateUploadLock=false;
const duplicateInvoiceNumbers=new Set();
function normalizeInvoiceNumber(value){return String(value??'').trim().toUpperCase().replace(/[\s\-_/]+/g,'');}
function setDuplicateUploadLock(locked){
  duplicateUploadLock=!!locked;
  const inputEl=document.getElementById('invoice');
  const dropZone=document.getElementById('dropZone');
  const proceed=document.getElementById('process');
  if(inputEl)inputEl.disabled=duplicateUploadLock;
  if(proceed)proceed.disabled=duplicateUploadLock;
  if(dropZone){dropZone.style.pointerEvents=duplicateUploadLock?'none':'';dropZone.style.opacity=duplicateUploadLock?'.48':'';dropZone.setAttribute('aria-disabled',String(duplicateUploadLock));dropZone.title=duplicateUploadLock?'Press ESC to dismiss the duplicate notice and continue uploading':'';}
}
function showRecentDuplicateNotice(message){
  const el=document.getElementById('recentDuplicateNotice');if(!el)return;
  if(message){
    setDuplicateUploadLock(true);
    el.replaceChildren();
    const msg=document.createElement('span');msg.className='recent-duplicate-message';msg.textContent=message;
    const esc=document.createElement('span');esc.className='recent-duplicate-esc';esc.textContent='PRESS ESC TO DISMISS';
    el.append(msg,esc);el.hidden=false;
  }else{
    el.replaceChildren();el.hidden=true;duplicateInvoiceNumbers.clear();
    document.querySelectorAll('#recentInvoicesBody tr.duplicate-record').forEach(row=>row.classList.remove('duplicate-record'));
    setDuplicateUploadLock(false);
  }
}
document.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&duplicateUploadLock){event.preventDefault();showRecentDuplicateNotice('');}
});document.getElementById('toastDismiss')?.addEventListener('click',()=>{document.getElementById('toast').style.display='none';});
const navButtons=[...document.querySelectorAll('.nav button')];
const activityDialog=document.getElementById('agentActivityDialog');
const activityNav=document.getElementById('agentActivityNav');
function closeAgentActivity(){if(activityDialog)activityDialog.hidden=true;if(activityNav)activityNav.classList.remove('active');}
activityNav?.addEventListener('click',()=>{navButtons.forEach(x=>x.classList.remove('active'));activityNav.classList.add('active');activityDialog.hidden=false;document.getElementById('closeAgentActivity')?.focus();});
document.getElementById('closeAgentActivity')?.addEventListener('click',closeAgentActivity);
activityDialog?.addEventListener('click',event=>{if(event.target===activityDialog)closeAgentActivity();});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&activityDialog&&!activityDialog.hidden)closeAgentActivity();});
const auditDialog=document.getElementById('auditTrailDialog'),auditNav=document.getElementById('auditTrailNav');
function closeAuditTrail(){if(auditDialog)auditDialog.hidden=true;if(auditNav)auditNav.classList.remove('active');}
auditNav?.addEventListener('click',()=>{navButtons.forEach(x=>x.classList.remove('active'));auditNav.classList.add('active');auditDialog.hidden=false;loadAuditTrail();});
document.getElementById('closeAuditTrail')?.addEventListener('click',closeAuditTrail);
document.getElementById('refreshAuditTrail')?.addEventListener('click',loadAuditTrail);
document.getElementById('auditSearch')?.addEventListener('input',loadAuditTrail);
document.getElementById('auditEventFilter')?.addEventListener('input',loadAuditTrail);
document.getElementById('auditDateFrom')?.addEventListener('change',loadAuditTrail);
document.getElementById('auditDateTo')?.addEventListener('change',loadAuditTrail);
document.getElementById('clearAuditTrail')?.addEventListener('click',async()=>{if(!confirm('Clear invoice and upload audit history for testing? Invoice records and files will remain. A system reset event will be retained.'))return;const ok=await requestActionAuthorization('clear_audit');if(!ok)return;try{const r=await api('/api/audit-trail/clear',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});toast('Audit cleanup complete. '+(r.invoice_audit_events_cleared+r.upload_audit_events_cleared+(r.system_audit_events_cleared||0)+(r.classification_audit_events_cleared||0))+' events cleared.');await loadAuditTrail();}catch(e){toast('Audit cleanup failed: '+e.message);}});

document.querySelectorAll('[data-page]').forEach(b=>b.addEventListener('click',()=>{
  navButtons.forEach(x=>x.classList.toggle('active',x.dataset.page===b.dataset.page));
  if(b.dataset.page==='Upload Invoice'){document.getElementById('dropZone').scrollIntoView({behavior:'smooth',block:'center'});toast('Upload Invoice panel ready');}
  else if(b.dataset.page==='Dashboard'){document.querySelector('.stats').scrollIntoView({behavior:'smooth',block:'start'});toast('Dashboard selected');}
  else toast(b.dataset.page+' module interface will be developed in its scheduled HTML stage.');
}));

const input=document.getElementById('invoice');
const zone=document.getElementById('dropZone');
const queue=document.getElementById('fileQueue');
const info=document.getElementById('fileInfo');
const preview=document.getElementById('filePreview');
const processBtn=document.getElementById('process');
const clearBtn=document.getElementById('clearFiles');
const MAX=25*1024*1024;
const allowed=new Set(['pdf','jpg','jpeg','png']);
let selected=[];
let checkedFiles=new Set();
let previewUrl=null;

function releasePreview(){if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;}preview.style.display='none';preview.innerHTML='';}
function addFiles(fileList){
  if(duplicateUploadLock){toast('Dismiss the duplicate notice with ESC before uploading.');return;}
  let rejected=[];
  [...fileList].forEach(file=>{
    const ext=(file.name.split('.').pop()||'').toLowerCase();
    if(!allowed.has(ext)){rejected.push(file.name+' (unsupported format)');return;}
    if(file.size>MAX){rejected.push(file.name+' (over 25 MB)');return;}
    if(selected.some(x=>x.name===file.name&&x.size===file.size&&x.lastModified===file.lastModified))return;
    selected.push(file);checkedFiles.add(file);
  });
  renderQueue();
  if(rejected.length)toast('Not added: '+rejected.join(', '));
}
function renderQueue(){
  queue.innerHTML='';
  selected.forEach((file,index)=>{
    const row=document.createElement('div');row.className='file-row';
    const left=document.createElement('div');left.className='file-select-wrap';
    const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.className='file-select';
    checkbox.checked=checkedFiles.has(file);checkbox.setAttribute('aria-label','Select '+file.name+' for upload');
    checkbox.title='Include '+file.name+' in the next upload';
    checkbox.addEventListener('change',()=>{if(checkbox.checked)checkedFiles.add(file);else checkedFiles.delete(file);renderQueue();});
    const fileText=document.createElement('div');
    const name=document.createElement('div');name.className='file-name';name.textContent=file.name;
    const meta=document.createElement('div');meta.className='file-meta';
    meta.textContent=(file.size/1024).toFixed(1)+' KB · '+file.type+' · Ready for upload';
    fileText.append(name,meta);left.append(checkbox,fileText);
    const right=document.createElement('div');
    const state=document.createElement('span');state.className='file-state';state.textContent='READY ';
    const remove=document.createElement('button');remove.className='remove-file';remove.type='button';remove.textContent='Remove';
    remove.setAttribute('aria-label','Remove '+file.name);
    remove.addEventListener('click',()=>{selected.splice(index,1);releasePreview();renderQueue();});
    right.append(state,remove);row.append(left,right);queue.append(row);
  });
  const total=selected.reduce((sum,f)=>sum+f.size,0);
  const checkedCount=selected.filter(file=>checkedFiles.has(file)).length;
  info.textContent=selected.length?selected.length+' file(s) added · '+(total/1024/1024).toFixed(2)+' MB total':'No files selected';
  const count=document.getElementById('checkedFileCount');if(count)count.textContent=checkedCount+' selected to upload';
  processBtn.disabled=checkedCount===0;
}
function showPreview(file){
  releasePreview();
  if(!file)return;
  const ext=file.name.split('.').pop().toLowerCase();
  if(!['png','jpg','jpeg','pdf'].includes(ext))return;
  previewUrl=URL.createObjectURL(file);
  const title=document.createElement('div');title.style.textAlign='center';title.style.color='#ffdc70';title.textContent='Preview: '+file.name;
  preview.append(title);
  if(ext==='pdf'){
    const frame=document.createElement('iframe');frame.src=previewUrl;frame.title='PDF invoice preview';frame.style.width='100%';frame.style.height='260px';frame.style.filter='invert(.88) hue-rotate(180deg)';preview.append(frame);
  }else{
    const img=document.createElement('img');img.src=previewUrl;img.alt='Selected invoice preview';preview.append(img);
  }
  preview.style.display='block';
}
input.addEventListener('change',()=>{if(duplicateUploadLock){input.value='';return;}addFiles(input.files);if(input.files.length===1)showPreview(input.files[0]);input.value='';});
zone.addEventListener('dragover',e=>{if(duplicateUploadLock)return;e.preventDefault();zone.classList.add('drag');});
zone.addEventListener('dragleave',()=>zone.classList.remove('drag'));
zone.addEventListener('drop',e=>{e.preventDefault();zone.classList.remove('drag');if(duplicateUploadLock)return;addFiles(e.dataTransfer.files);if(e.dataTransfer.files.length===1)showPreview(e.dataTransfer.files[0]);});
clearBtn.addEventListener('click',()=>{selected=[];checkedFiles.clear();releasePreview();renderQueue();toast('File selection cleared');});
document.getElementById('selectAllFiles').addEventListener('click',()=>{selected.forEach(file=>checkedFiles.add(file));renderQueue();});
document.getElementById('deselectAllFiles').addEventListener('click',()=>{checkedFiles.clear();renderQueue();});
const apiStatus=document.getElementById('apiStatus');
async function api(path,options={}){
  const response=await fetch(path,{credentials:'same-origin',cache:'no-store',...options});
  const raw=await response.text();
  let data={};
  try{data=raw?JSON.parse(raw):{};}catch(_parseError){
    data={detail:raw.replace(/<[^>]*>/g,' ').replace(/\\s+/g,' ').trim().slice(0,500)};
  }
  if(!response.ok) {
    const message=[data.error,data.detail].filter(Boolean).join(' — ');
    throw new Error(message||('HTTP '+response.status));
  }
  return data;
}
let _authPopupResolve=null;
function closeVryxAuthPopup(authorized=false){
  const overlay=document.getElementById('vryxAuthOverlay');if(!overlay||overlay.hidden)return;
  overlay.hidden=true;document.querySelector('.app')?.removeAttribute('inert');document.body.style.overflow='';
  const resolve=_authPopupResolve;_authPopupResolve=null;if(resolve)resolve(authorized);
}
function requestActionAuthorization(action,uses=1){
  const overlay=document.getElementById('vryxAuthOverlay'),input=document.getElementById('vryxActionPassword'),error=document.getElementById('vryxAuthError'),submit=document.getElementById('vryxAuthSubmit');
  if(!overlay||!input||!submit)return Promise.resolve(false);
  overlay.hidden=false;document.querySelector('.app')?.setAttribute('inert','');document.body.style.overflow='hidden';input.value='';error.textContent='';submit.disabled=false;setTimeout(()=>input.focus(),0);
  return new Promise(resolve=>{
    let finished=false;
    const cleanup=()=>{document.removeEventListener('keydown',onKey,true);submit.removeEventListener('click',finish);};
    const close=(ok)=>{if(finished)return;finished=true;cleanup();overlay.hidden=true;document.querySelector('.app')?.removeAttribute('inert');document.body.style.overflow='';resolve(ok);};
    const finish=async()=>{if(submit.disabled)return;submit.disabled=true;error.textContent='Checking password…';try{await api('/api/security/authorize-action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,password:input.value,uses})});close(true);}catch(e){error.textContent=e.message||'Authorization failed.';input.select();submit.disabled=false;input.focus();}};
    const onKey=event=>{if(overlay.hidden)return;if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();close(false);}else if(event.key==='Enter'&&overlay.contains(document.activeElement)){event.preventDefault();finish();}else if(event.key==='Tab'){const f=[input,submit],i=f.indexOf(document.activeElement);if(event.shiftKey&&i<=0){event.preventDefault();submit.focus();}else if(!event.shiftKey&&i===1){event.preventDefault();input.focus();}}else if(!overlay.contains(event.target)){event.preventDefault();event.stopImmediatePropagation();}};
    document.addEventListener('keydown',onKey,true);submit.addEventListener('click',finish);
  });
}

async function ensureAuthenticatedForUpload(){
  const me=await api('/api/auth/me');
  if(me.user)return me.user;
  const setup=me.setup||await api('/api/auth/setup-status');
  if(setup.setup_required){
    return {local_upload_mode:true, user:null};
  }
  toast('Please sign in before uploading invoices.');
  return null;
}

function invoiceDateLabel(value){
  if(!value)return '—';
  const d=new Date(value);
  return Number.isNaN(d.getTime())?String(value):d.toLocaleDateString(undefined,{day:'2-digit',month:'short',year:'numeric'});
}
function amountLabel(value){
  if(value===null||value===undefined||value==='')return '—';
  const n=Number(value);
  return Number.isFinite(n)?n.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2}):'—';
}
function statusLabel(item,registered){
  if(registered){const a=String(item.approval_status||'APPROVED').toUpperCase();return {label:item.is_posted?'APPROVED / POSTED':(a==='REVERSED'?'Reversed':'Approved — Not Posted'),cls:item.is_posted?'registered':'pending'};}
  const s=String(item.processing_status||'').toUpperCase();
  const f=item.extracted_fields||{};
  if(s==='PENDING_REVIEW'){
    const no=String(f.invoice_number_candidate||'').trim();
    const date=String(f.invoice_date_candidate||'').trim();
    const invalidLabels=['order','invoice','invoice no','invoice number','date','tax invoice','receipt','statement','page','customer','cashier','terminal','trn','number','no','n/a','na','none','null'];
    const identityValid= f.invoice_identity_valid===true ||
      (no.length>=4 && /\d/.test(no) && !invalidLabels.includes(no.toLowerCase()) && !!date);
    if(!identityValid)return {label:'Identity Review',cls:'failed'};
  }
  const map={PENDING_AGENT:['Uploaded · Queued','pending'],PROCESSING:['TXT Extraction','pending'],TEXT_READY:['TXT Ready · CSV Queued','pending'],CSV_PROCESSING:['Generating CSV','pending'],PENDING_REVIEW:['Pending Review','pending'],FAILED:['Extraction Failed','failed'],REJECTED:['Rejected','failed']};
  const pair=map[s]||[s.replaceAll('_',' ')||'Uploaded','pending'];return {label:pair[0],cls:pair[1]};
}
function openDarkPdf(url,title){
  const win=window.open('about:blank','_blank');
  if(!win){alert('The PDF viewer was blocked. Please allow pop-ups for this local AP dashboard.');return;}
  const doc=win.document;
  doc.title=title||'Invoice PDF';
  doc.documentElement.style.cssText='height:100%;background:#050607;color:#f5f2eb;';
  doc.body.style.cssText='margin:0;height:100%;overflow:hidden;background:#050607;color:#f5f2eb;font:13px Segoe UI,Arial;';
  const bar=doc.createElement('div');
  bar.style.cssText='height:48px;box-sizing:border-box;display:flex;align-items:center;gap:10px;padding:6px 14px;background:#090a0b;border-bottom:1px solid #9a741e;color:#ffdc70;';
  const label=doc.createElement('strong');label.textContent=title||'Invoice PDF';label.style.cssText='flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
  const toggle=doc.createElement('button');toggle.type='button';toggle.textContent='Original Colors';toggle.title='Switch between dark page colors and the original PDF appearance';toggle.style.cssText='border:1px solid #9a741e;border-radius:6px;background:#171108;color:#ffdc70;padding:7px 11px;cursor:pointer;';
  const note=doc.createElement('span');note.textContent='Dark view changes display only; saved PDF is unchanged.';note.style.cssText='color:#bdb7aa;font-size:11px;';
  bar.append(label,note,toggle);
  const frame=doc.createElement('iframe');frame.title=title||'Invoice PDF';frame.src=url;frame.style.cssText='display:block;width:100%;height:calc(100% - 48px);border:0;background:#050607;filter:invert(.88) hue-rotate(180deg);';
  let dark=true;toggle.addEventListener('click',()=>{dark=!dark;frame.style.filter=dark?'invert(.88) hue-rotate(180deg)':'none';toggle.textContent=dark?'Original Colors':'Dark Mode';});
  doc.body.append(bar,frame);
}
async function deleteRecentInvoiceRecord(item, triggerButton=null){
  if(!item||(!item._registered&&!item.intake_id))return;
  const label=[item.supplier_name||'this supplier',item.invoice_number||'invoice',amountLabel(item.total_amount)].join(' · ');
  const promptText=item._registered
    ? 'PERMANENTLY DELETE THIS REGISTERED INVOICE?\n'+label+'\nOnly this invoice and its directly linked records/files will be removed. This cannot be undone.'
    : 'PERMANENTLY DELETE THIS PENDING UPLOAD?\n'+label+'\nOnly this upload and its linked TXT/CSV/intake records will be removed. This cannot be undone.';
  if(!confirm(promptText))return;
  if(triggerButton){triggerButton.disabled=true;triggerButton.textContent='Deleting…';}
  try{
    if(item._registered){
      const result=await api('/api/invoices/'+encodeURIComponent(item.invoice_id)+'/delete',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})
      });
      if(result.deleted!==true)throw new Error(result.error||'Server did not confirm deletion.');
    }else{
      const result=await api('/api/uploads/'+encodeURIComponent(item.intake_id)+'/clear',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({reason:'Permanently deleted from Recent Invoices by reviewer'})
      });
      if(result.upload?.processing_status!=='DELETED')throw new Error(result.message||'Server did not confirm deletion.');
    }
    toast('Deleted selected record: '+(item.invoice_number||item.original_filename||item.invoice_id||item.intake_id));
    await Promise.all([loadRecentInvoices(),loadIntakeQueue(),loadDashboardSummary()]);
  }catch(error){
    toast('DELETE FAILED: '+error.message);
    if(triggerButton){triggerButton.disabled=false;triggerButton.textContent='Delete';}
  }
}

async function undoInvoiceApproval(item,button){const reason=prompt('Why are you reversing this approval?');if(reason===null)return;if(reason.trim().length<5){alert('Enter a reason of at least 5 characters.');return;}if(!confirm('Undo approval for '+(item.invoice_number||'this invoice')+' and return it to Pending Review?'))return;const ok=await requestActionAuthorization('undo_approval');if(!ok)return;if(button){button.disabled=true;button.textContent='Reversing…';}try{await api('/api/invoices/'+encodeURIComponent(item.invoice_id)+'/undo-approval',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason})});toast('Approval reversed. Invoice returned to Pending Review.');await Promise.all([loadRecentInvoices(),loadIntakeQueue(),loadDashboardSummary(),loadAuditTrail()]);loadFinancialCharts();}catch(e){toast('Could not reverse approval: '+e.message);if(button){button.disabled=false;button.textContent='Undo Approval';}}}

async function loadRecentInvoices(){
  const body=document.getElementById('recentInvoicesBody');
  if(!body)return;
  try{
    // Recover missing original invoice references from the already-saved TXT; this updates audit metadata only.
    try{await api('/api/uploads/recover-missing-credit-note-numbers',{method:'POST'});}catch(numberRecoveryError){console.warn('Pending credit-note number recovery skipped:',numberRecoveryError);}
    try{await api('/api/invoices/recover-missing-credit-note-references',{method:'POST'});}catch(referenceRecoveryError){console.warn('Credit-note reference recovery skipped:',referenceRecoveryError);}
    const [registeredData,intakeData]=await Promise.all([
      api('/api/invoices?limit=50'),
      api('/api/uploads?limit=100')
    ]);
    const registered=(registeredData.items||[]).map(x=>({...x,_registered:true,_sort:x.uploaded_at||x.invoice_date||''}));
    const pending=(intakeData.items||[])
      .filter(x=>!['COMPLETED','CLEARED','DELETED'].includes(String(x.processing_status||'').toUpperCase()))
      .map(x=>{
        const f=x.extracted_fields||{};
        return {
          ...x,_registered:false,_sort:x.uploaded_at||x.batch_uploaded_at||'',
          invoice_date:f.invoice_date_candidate||f.transaction_date_candidate||null,
          supplier_name:f.supplier_name_candidate||'Supplier extraction pending',
          invoice_number:f.invoice_number_candidate||'Invoice number pending',
          additional_reference_number:f.additional_reference_number_candidate||f.reference_invoice_number_candidate||f.reference_inv_no_candidate||f.original_invoice_number_candidate||'',
          document_type:String(f.document_type_candidate||f.document_type||'').toUpperCase(),
          subtotal:f.net_amount_candidate??f.subtotal_candidate??f.subtotal??null,
          net_amount:f.net_amount_candidate??f.subtotal_candidate??f.subtotal??null,
          total_amount:f.total_amount_candidate??f.total_amount??null,
          vat_amount:f.vat_amount_candidate??f.vat_amount??null
        };
      });
    const combined=[...registered,...pending].sort((a,b)=>new Date(b._sort||0)-new Date(a._sort||0)).slice(0,12);
    body.replaceChildren();
    if(!combined.length){const tr=document.createElement('tr');const td=document.createElement('td');td.colSpan=13;td.className='file-meta';td.textContent='No invoices uploaded yet.';tr.append(td);body.append(tr);return;}
    combined.forEach(item=>{
      const tr=document.createElement('tr');
      const rowStatus=String(item.processing_status||'').toUpperCase();
      tr.dataset.invoiceState=(item._registered && (rowStatus==='PROCESSED' || item.is_verified===true))?'approved':(item._registered?'pending':'pending');
      const st=statusLabel(item,item._registered);
      // Registered credit-note values are derived by the API from signed source line items.
      // This repairs legacy rows whose AP_INVOICE_SUMMARY header fields were saved in the wrong columns.
      let subtotal=item.display_subtotal??item.subtotal??item.net_amount??item.net_amount_candidate??null;
      const vat=item.display_vat_amount??item.vat_amount??item.vat_amount_candidate??null;
      const gross=item.display_total_amount??item.total_amount??item.total_amount_candidate??null;
      if((subtotal===null||subtotal==='') && vat!==null && vat!=='' && gross!==null && gross!=='' &&
         Number.isFinite(Number(vat)) && Number.isFinite(Number(gross)) &&
         Number(gross)>=Number(vat) && Number(vat)>=0){
        subtotal=Number((Number(gross)-Number(vat)).toFixed(2));
      }
      const financialValid=item.financial_valid===true || (
        subtotal!==null && subtotal!=='' && vat!==null && vat!=='' && gross!==null && gross!=='' &&
        Number.isFinite(Number(subtotal)) && Number.isFinite(Number(vat)) && Number.isFinite(Number(gross)) &&
        Number(subtotal)>=0 && Number(vat)>=0 && Number(gross)>=0 &&
        Number(vat)<=Number(gross) && Math.abs(Number(subtotal)+Number(vat)-Number(gross))<=0.01
      );
      // Credit-note values above are sourced from the registered line-item ledger when available.
      const isReturn=item.document_type==='TAX_CREDIT_NOTE';
      const netValue=Math.abs(Number(subtotal||0)),vatValue=Math.abs(Number(vat||0)),grossValue=Math.abs(Number(gross||0));
      const approveTd=document.createElement('td');
      if(!item._registered && rowStatus==='PENDING_REVIEW'){
        const approveBox=document.createElement('input');approveBox.type='checkbox';approveBox.className='recent-approve-select';
        approveBox.value=String(item.intake_id);approveBox.dataset.filename=String(item.original_filename||item.invoice_number||'Pending invoice');
        approveBox.setAttribute('aria-label','Select '+approveBox.dataset.filename+' for approval');
        approveBox.addEventListener('change',updateRecentApproveButton);
        approveTd.append(approveBox);
      }else{approveTd.textContent='—';}
      tr.append(approveTd);
      const values=[invoiceDateLabel(item.invoice_date),item.supplier_name||'—',item.invoice_number||'—',
        isReturn?(item.additional_reference_number||'—'):'—',
        item.currency||'—',
        isReturn?'—':amountLabel(netValue),isReturn?'—':amountLabel(vatValue),
        isReturn?amountLabel(netValue):'—',isReturn?amountLabel(vatValue):'—',amountLabel(grossValue)];
      values.forEach(v=>{const td=document.createElement('td');td.textContent=String(v);tr.append(td);});
      const rowInvoiceNo=normalizeInvoiceNumber(item.invoice_number);
      if(rowInvoiceNo&&duplicateInvoiceNumbers.has(rowInvoiceNo)){tr.classList.add('duplicate-record');tr.title='Duplicate invoice identified during upload. '+(item.invoice_number||'');}
      const statusTd=document.createElement('td');
      const badge=document.createElement('span');badge.className='status '+st.cls;
      badge.textContent=financialValid?st.label:'Financial Review';
      if(!financialValid){badge.title='Subtotal + VAT must equal total within AED 0.01; VAT cannot exceed total.';tr.title='Financial values do not reconcile. Excluded from Financial Summary until corrected.';}
      statusTd.append(badge);tr.append(statusTd);
      const actionsTd=document.createElement('td');
      const actions=document.createElement('div');actions.className='recent-invoice-actions';
      const del=document.createElement('button');del.type='button';del.className='recent-action-btn';
      del.textContent='Delete';del.style.cssText='border-color:#a33a32;background:#250d0b;color:#ffaaa3';
      del.title='Permanently delete only this invoice and its linked records/files';
      del.addEventListener('click',event=>{event.stopPropagation();deleteRecentInvoiceRecord(item,del);});
      actions.append(del);
      if(item._registered && String(item.approval_status||'APPROVED').toUpperCase()==='APPROVED' && !item.is_posted && !item.posting_reference){const undo=document.createElement('button');undo.type='button';undo.className='recent-action-btn';undo.textContent='Undo Approval';undo.title='Return approved but unposted invoice to Pending Review';undo.addEventListener('click',event=>{event.stopPropagation();undoInvoiceApproval(item,undo);});actions.append(undo);}
      if(item._registered && item.is_posted){const reverse=document.createElement('button');reverse.type='button';reverse.className='recent-action-btn';reverse.textContent='Reverse Posting';reverse.title='Requires a configured general-ledger posting integration';reverse.addEventListener('click',async event=>{event.stopPropagation();if(!confirm('Request reversal of the posted journal entry for '+(item.invoice_number||'this invoice')+'?'))return;const ok=await requestActionAuthorization('reverse_posting');if(!ok)return;try{await api('/api/invoices/'+encodeURIComponent(item.invoice_id)+'/reverse-posting',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});}catch(e){alert(e.message);}});actions.append(reverse);}
      if(item._registered){const analyze=document.createElement('button');analyze.type='button';analyze.className='recent-action-btn';analyze.textContent='Analyze Impact';analyze.title='AI-assisted review of potential financial-statement impact; analysis only';analyze.addEventListener('click',async event=>{event.stopPropagation();const reason=prompt('Describe the posting or invoice error to investigate:');if(reason===null)return;if(reason.trim().length<5){alert('Enter a reason of at least 5 characters.');return;}const ok=await requestActionAuthorization('financial_correction');if(!ok)return;try{const result=await api('/api/invoices/'+encodeURIComponent(item.invoice_id)+'/reversal-analysis',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason})});alert('FINANCIAL IMPACT ANALYSIS\n\nInvoice: '+(item.invoice_number||'')+'\nLLM: '+(result.analysis.llm_status||'Not configured')+'\nPosting confirmed: '+result.analysis.posting_confirmed+'\nPotential impacts: '+result.analysis.possible_impacts.join(', ')+'\n\n'+(result.analysis.llm_recommendation||'Rule-based assessment only. Configure the FastRouter-compatible LLM settings to enable model recommendations.')+'\n\nNo accounting entries or financial statements were changed.');await loadAuditTrail();}catch(e){alert('Analysis failed: '+e.message);}});actions.append(analyze);}
      const base=item._registered?('/api/invoices/'+encodeURIComponent(item.invoice_id)):('/api/uploads/'+encodeURIComponent(item.intake_id));
      const pdfOpen=document.createElement('button');pdfOpen.type='button';pdfOpen.className='recent-action-btn';pdfOpen.textContent='View PDF';pdfOpen.title='Open the original uploaded invoice PDF in a new browser tab.';
      pdfOpen.addEventListener('click',event=>{event.stopPropagation();openDarkPdf(base+'/file',item.original_filename||'Invoice PDF');});
      actions.append(pdfOpen);actionsTd.append(actions);tr.append(actionsTd);
      tr.title='One invoice per row. Use the Delete button and confirm to remove only this invoice.';
      body.append(tr);
    });
    applyInvoiceFilter();
    updateRecentApproveButton();
  }catch(error){
    body.replaceChildren();const tr=document.createElement('tr');const td=document.createElement('td');td.colSpan=13;td.className='file-meta';td.textContent='Recent invoices unavailable: '+error.message;tr.append(td);body.append(tr);
  }
}
function updateRecentApproveButton(){
  const button=document.getElementById('recentApproveSelected');
  if(!button)return;
  const count=document.querySelectorAll('#recentInvoicesBody .recent-approve-select:checked').length;
  button.disabled=count===0;
  button.textContent=count?'Approve Selected ('+count+')':'Approve Selected';
}
async function approveSelectedRecentInvoices(){
  const boxes=[...document.querySelectorAll('#recentInvoicesBody .recent-approve-select:checked')];
  if(!boxes.length)return;
  const selected=boxes.map(box=>({id:box.value,name:box.dataset.filename||'Pending invoice'}));
  const names=selected.map((x,i)=>(i+1)+'. '+x.name).join('\\n');
  if(!confirm('APPROVE AND SAVE '+selected.length+' SELECTED PENDING INVOICE(S)?\\n\\n'+names+'\\n\\nEach invoice will use its existing review form and validation. Failed invoices will remain pending.'))return;
  const authorized=await requestActionAuthorization('approve',selected.length);if(!authorized)return;
  const button=document.getElementById('recentApproveSelected');
  button.disabled=true;button.textContent='Approving…';
  const failures=[],successes=[];
  for(const item of selected){
    try{
      const detail=[...document.querySelectorAll('#agentQueueStatus .intake-detail')].find(node=>String(node.dataset.intakeId)===String(item.id));
      const form=detail?.querySelector('.review-form');
      if(!form)throw new Error('Review form not available. Check that this invoice is visible in the pending upload queue.');
      const payload={};
      form.querySelectorAll('input[name],select[name]').forEach(input=>payload[input.name]=input.value.trim());
      payload.items=(form._apItemRows||[]).map(group=>{const row={};group.querySelectorAll('[data-field]').forEach(input=>row[input.dataset.field]=input.value.trim());return row;});
      const result=await api('/api/uploads/'+encodeURIComponent(item.id)+'/approve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      successes.push(item.name+' → '+(result.excel_sync_warning?'approved; Excel sync warning':'approved'));
    }catch(error){failures.push(item.name+' → '+error.message);}
  }
  if(successes.length)toast(successes.length+' invoice(s) approved and saved.');
  if(failures.length)alert('These invoices remain pending:\\n\\n'+failures.join('\\n'));
  await Promise.all([loadRecentInvoices(),loadIntakeQueue(),loadDashboardSummary()]);
  loadFinancialCharts();
  updateRecentApproveButton();
}
document.getElementById('recentApproveSelected')?.addEventListener('click',approveSelectedRecentInvoices);

async function loadIntakeQueue(){
  const target=document.getElementById('agentQueueStatus');
  try{
    const data=await api('/api/uploads?limit=200');
    target.hidden=false;
    // Preserve expanded batch/invoice panels across the 5-second queue refresh.
    const openBatchIds=new Set([...target.querySelectorAll('.intake-batch[open]')]
      .map(node=>node.dataset.batchId).filter(Boolean));
    const openInvoiceIds=new Set([...target.querySelectorAll('.intake-detail[open]')]
      .map(node=>node.dataset.intakeId).filter(Boolean));
    target.replaceChildren();
    if(!data.items.length){target.textContent='No server-side uploads yet.';return;}
    const pendingItems=(data.items||[]).filter(x=>String(x.processing_status||'').toUpperCase()==='PENDING_REVIEW');
    if(pendingItems.length){
      const bulkBar=document.createElement('div');bulkBar.className='bulk-approval-toolbar';
      const bulkLabel=document.createElement('span');bulkLabel.textContent='Select pending invoices using the checkboxes';
      const bulkButton=document.createElement('button');bulkButton.type='button';bulkButton.className='approve-btn';bulkButton.textContent='Approve Selected';bulkButton.disabled=true;
      const selectedCount=document.createElement('span');selectedCount.className='file-meta';selectedCount.textContent='0 selected';
      bulkButton.addEventListener('click',async()=>{
        const selected=[...target.querySelectorAll('.pending-approval-select:checked')];
        if(!selected.length)return;
        const entries=selected.map(box=>({box,card:box.closest('.intake-card'),name:box.dataset.filename||'Invoice'}));
        const names=entries.map((entry,index)=>(index+1)+'. '+entry.name).join('\\n');
        if(!confirm('APPROVE AND SAVE '+entries.length+' SELECTED INVOICE(S)?\\n\\n'+names+'\\n\\nEach invoice will be validated and processed separately. Any failed invoice will remain pending.'))return;
        const authorized=await requestActionAuthorization('approve',entries.length);if(!authorized)return;
        bulkButton.disabled=true;bulkButton.textContent='Approving…';
        const successes=[],failures=[];
        for(const entry of entries){
          try{
            const form=entry.card?.querySelector('.review-form');
            if(!form)throw new Error('Review form is unavailable. Open/reload this pending invoice and check its fields.');
            const payload={};
            form.querySelectorAll('input[name],select[name]').forEach(input=>payload[input.name]=input.value.trim());
            payload.items=(form._apItemRows||[]).map(group=>{const item={};group.querySelectorAll('[data-field]').forEach(input=>item[input.dataset.field]=input.value.trim());return item;});
            const saved=await api('/api/uploads/'+encodeURIComponent(entry.box.value)+'/approve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
            successes.push(entry.name+' → '+(saved.excel_sync_warning?'approved; Excel sync warning':'approved'));
          }catch(error){failures.push(entry.name+' → '+error.message);}
        }
        if(successes.length)toast(successes.length+' invoice(s) approved and saved.');
        if(failures.length)alert('These invoices were not approved and remain pending:\\n\\n'+failures.join('\\n'));
        await Promise.all([loadIntakeQueue(),loadDashboardSummary()]);loadFinancialCharts();
        bulkButton.textContent='Approve Selected';
      });
      const updateSelectedCount=()=>{const count=target.querySelectorAll('.pending-approval-select:checked').length;selectedCount.textContent=count+' selected';bulkButton.disabled=count===0;};
      bulkBar.append(bulkLabel,selectedCount,bulkButton);target.append(bulkBar);
    }
    const batches=new Map();
    data.items.forEach(item=>{
      const key=item.batch_id||('LEGACY-'+item.intake_id);
      if(!batches.has(key))batches.set(key,[]);
      batches.get(key).push(item);
    });
    batches.forEach((batchItems,batchId)=>{
      const first=batchItems[0];
      const batchDetails=document.createElement('details');batchDetails.className='intake-batch';batchDetails.open=openBatchIds.has(String(batchId));
      batchDetails.dataset.batchId=String(batchId);
      const batchSummary=document.createElement('summary');batchSummary.className='batch-summary';
      const batchTitle=document.createElement('strong');
      const stamp=first.batch_uploaded_at||first.uploaded_at;
      const invoiceNumbers=[...new Set(batchItems
        .map(x=>(x.extracted_fields||{}).invoice_number_candidate)
        .filter(Boolean).map(x=>String(x).trim()))];
      const invoiceLabel=invoiceNumbers.length
        ? ' · INVOICE NO. '+invoiceNumbers.slice(0,3).join(', ')+(invoiceNumbers.length>3?' +'+(invoiceNumbers.length-3)+' more':'')
        : ' · INVOICE NO. PENDING EXTRACTION';
      batchTitle.textContent=(stamp?'UPLOAD BATCH · '+new Date(stamp).toLocaleString():'LEGACY UPLOAD BATCH')+invoiceLabel;
      const batchMeta=document.createElement('span');batchMeta.className='file-state';
      const txtReady=batchItems.filter(x=>['TEXT_READY','CSV_PROCESSING','PENDING_REVIEW','COMPLETED'].includes(x.processing_status)).length;
      const csvReady=batchItems.filter(x=>['PENDING_REVIEW','COMPLETED'].includes(x.processing_status)).length;
      const failed=batchItems.filter(x=>x.processing_status==='FAILED').length;
      batchMeta.textContent=batchItems.length+' files · TXT '+txtReady+'/'+batchItems.length+' · CSV '+csvReady+'/'+batchItems.length+(failed?' · '+failed+' failed':'');
      const batchDownloads=document.createElement('span');batchDownloads.className='batch-downloads';
      if(csvReady===batchItems.length){
        [
          ['headers','STEP 1 · Invoice Headers CSV','Review invoice-level details first: supplier name, TRN, invoice number, invoice date, taxable amount, VAT and invoice total. Check that the header values match the receipt.'],
          ['items','STEP 2 · All Invoice Items CSV','Review every extracted line item: description, quantity, unit price, net amount, VAT rate, VAT amount and line total. Check quantities and arithmetic against the receipt.'],
          ['totals','STEP 3 · Invoice Totals by Invoice No.','Review the consolidated total for each invoice number. Confirm invoice date, supplier TRN, month, year, net amount, VAT amount and total before accounting use.']
        ].forEach(([kind,label,help])=>{
          const link=document.createElement('a');link.className='detail-btn';link.textContent=label;link.title=help;link.setAttribute('aria-label',label+'. '+help);
          link.href='/api/batches/'+encodeURIComponent(batchId)+'/csv/'+kind;link.setAttribute('download','');
          link.addEventListener('click',event=>event.stopPropagation());batchDownloads.append(link);
        });
        [
          ['total_amt','Download TOTAL_AMT.xlsx','Accounting summary workbook: one row per invoice, including invoice date, supplier TRN, month, year, source filename, net amount, VAT amount and total amount.'],
          ['input_vat','Download INPUT_VAT.xlsx','Input VAT workbook: review supplier and invoice details, taxable amount, VAT rate and input VAT amount from each receipt. Verify against the original receipt before posting.']
        ].forEach(([kind,label,help])=>{
          const link=document.createElement('a');link.className='detail-btn';link.textContent=label;link.title=help;link.setAttribute('aria-label',label+'. '+help);
          link.href='/api/batches/'+encodeURIComponent(batchId)+'/excel/'+kind;link.setAttribute('download','');
          link.addEventListener('click',event=>event.stopPropagation());batchDownloads.append(link);
        });
      } else {
        const stageNote=document.createElement('span');stageNote.className='file-meta';
        stageNote.textContent=txtReady<batchItems.length?'Converting all originals to TXT first…':'TXT stage complete · converting TXT records to CSV…';
        batchDownloads.append(stageNote);
      }
      batchSummary.append(batchTitle,batchMeta);batchDetails.append(batchSummary,batchDownloads);
      const batchContent=document.createElement('div');batchContent.className='batch-content';
      batchItems.forEach(item=>{
      const card=document.createElement('div');card.className='intake-card';
      const detail=document.createElement('details');detail.className='intake-detail';
      detail.dataset.intakeId=String(item.intake_id);
      detail.open=openInvoiceIds.has(String(item.intake_id));
      // Double-clicking an expanded invoice row collapses it back to the filename-only row.
      detail.addEventListener('dblclick',event=>{
        event.preventDefault();
        detail.open=false;
      });
      const row=document.createElement('summary');row.className='file-row';
      const cardContent=document.createElement('div');cardContent.className='intake-card-content';
      const name=document.createElement('span');name.className='file-name';name.textContent=item.original_filename;
      const state=document.createElement('span');state.className='file-state';
      const stageLabels={PENDING_AGENT:'QUEUED FOR TXT',PROCESSING:'CONVERTING TO TXT',TEXT_READY:'TXT READY · WAITING FOR BATCH',CSV_PROCESSING:'CONVERTING TXT TO CSV',PENDING_REVIEW:'CSV READY · REVIEW',COMPLETED:'SAVED TO POSTGRESQL',FAILED:'CONVERSION FAILED',REJECTED:'REJECTED',CLEARED:'CLEARED'};
      state.textContent=(stageLabels[item.processing_status]||item.processing_status)+(item.extraction_method?' · '+item.extraction_method:'');
      row.append(name,state);
      detail.append(row,cardContent);card.append(detail);
      if(String(item.processing_status||'').toUpperCase()==='PENDING_REVIEW'){
        const selectWrap=document.createElement('label');selectWrap.className='pending-approval-select-wrap';
        const selectBox=document.createElement('input');selectBox.type='checkbox';selectBox.className='pending-approval-select';
        selectBox.value=String(item.intake_id);selectBox.dataset.filename=String(item.original_filename||'');
        selectBox.setAttribute('aria-label','Select '+String(item.original_filename||'pending invoice')+' for approval');
        selectBox.addEventListener('click',event=>event.stopPropagation());
        selectBox.addEventListener('change',()=>{const count=target.querySelector('.bulk-approval-toolbar .file-meta');const button=target.querySelector('.bulk-approval-toolbar .approve-btn');const selected=target.querySelectorAll('.pending-approval-select:checked').length;if(count)count.textContent=selected+' selected';if(button)button.disabled=selected===0;});
        selectWrap.append(selectBox);card.insertBefore(selectWrap,detail);
      }
      if(!['COMPLETED','CLEARED','DELETED'].includes(String(item.processing_status||'').toUpperCase())){
        const actionBar=document.createElement('div');actionBar.className='intake-row-actions';
        const remove=document.createElement('button');
        remove.type='button';remove.className='queue-remove-btn';
        remove.textContent='Remove';remove.title='Permanently delete this unregistered upload and its generated files';
        remove.addEventListener('click',async(event)=>{
          event.preventDefault();event.stopPropagation();
          if(!confirm('PERMANENTLY DELETE this unregistered upload? This removes its original PDF/image, TXT, CSV files, and intake history. Registered invoices are protected and remain in Invoices.'))return;
          remove.disabled=true;remove.textContent='Removing…';
          try{
            const result=await api('/api/uploads/'+encodeURIComponent(item.intake_id)+'/clear',{
              method:'POST',headers:{'Content-Type':'application/json'},
              body:JSON.stringify({reason:'Removed from active AP intake queue by reviewer'})
            });
            if(result.upload?.processing_status!=='DELETED') throw new Error(result.message||'Server did not confirm permanent deletion.');
            const verify=await api('/api/uploads?limit=200');
            const stillThere=(verify.items||[]).some(x=>String(x.intake_id)===String(item.intake_id));
            if(stillThere){let active='unknown backend';try{const build=await api('/api/system/build');active=build.build+' at '+build.backend_file;}catch(_diagnosticError){}throw new Error('The server reported deletion, but this intake UUID is still in the queue. Active backend: '+active);}
            if(result.upload?.file_cleanup_warning) toast('Database record deleted. File cleanup warning: '+result.upload.file_cleanup_warning);
            else toast('Deleted successfully: '+item.original_filename);
            await loadIntakeQueue();
          }catch(error){toast('DELETE FAILED: '+error.message);remove.disabled=false;remove.textContent='Remove';}
        });
        actionBar.append(remove);
        card.append(actionBar);
      }
      const meta=document.createElement('div');meta.className='file-meta';
      const size=(Number(item.file_size_bytes||0)/1024).toFixed(1)+' KB';
      const uploaded=item.uploaded_at?new Date(item.uploaded_at).toLocaleString():'';
      meta.textContent=size+' · '+item.mime_type+(uploaded?' · Uploaded '+uploaded:'');cardContent.append(meta);
      const details=document.createElement('div');details.className='file-meta';
      const f=item.extracted_fields||{};
      if(Object.keys(f).length)details.textContent='Extracted candidates available — verify every field before saving.';
      else if(item.failure_reason)details.textContent=item.failure_reason;
      else details.textContent='Waiting for document extraction.';
      details.style.marginTop='5px';cardContent.append(details);
      const tools=document.createElement('div');tools.className='detail-tools';
      const view=document.createElement('button');view.type='button';view.className='detail-btn';view.textContent='View Original Document';
      const viewer=document.createElement('div');viewer.className='document-viewer';
      view.addEventListener('click',()=>{
        const open=viewer.style.display==='block';
        viewer.style.display=open?'none':'block';
        view.textContent=open?'View Original Document':'Hide Document Preview';
        if(!open&&!viewer.querySelector('iframe')){const frame=document.createElement('iframe');frame.title='Original invoice '+item.original_filename;frame.src='/api/uploads/'+encodeURIComponent(item.intake_id)+'/file';frame.style.filter='invert(.88) hue-rotate(180deg)';viewer.append(frame);}
      });
      tools.append(view);
      cardContent.append(tools,viewer);
      if(item.processing_status==='PENDING_REVIEW'){
        const form=document.createElement('div');form.className='review-form';
        const documentTypeWrap=document.createElement('label');documentTypeWrap.textContent='Document Type';
        const documentTypeSelect=document.createElement('select');documentTypeSelect.name='document_type';
        [['TAX_INVOICE','Tax Invoice'],['TAX_CREDIT_NOTE','Tax Credit Note / Return'],['RECEIPT','Receipt'],['OTHER','Other']].forEach(([value,label])=>{const option=document.createElement('option');option.value=value;option.textContent=label;documentTypeSelect.append(option);});
        const evidenceText=String(f.extracted_text||f.text_preview||'').toUpperCase();
        if(String(f.document_type_candidate||f.document_type||'').toUpperCase()==='TAX_CREDIT_NOTE'||/TAX CREDIT NOTE|CREDIT NOTE|CREDIT MEMO/.test(evidenceText))documentTypeSelect.value='TAX_CREDIT_NOTE';
        documentTypeWrap.append(documentTypeSelect);form.append(documentTypeWrap);
        const fields=[
          ['supplier_name','Supplier',f.supplier_name_candidate||'','text'],
          ['supplier_trn','Supplier TRN',f.supplier_trn_candidate||'','text'],
          ['invoice_number','Invoice Number',f.invoice_number_candidate||'','text'],
          ['additional_reference_number','Addl. Ref. No. (Original Invoice)',f.additional_reference_number_candidate||f.reference_invoice_number_candidate||f.reference_inv_no_candidate||f.original_invoice_number_candidate||'','text'],
          ['invoice_date','Invoice Date',normalizeReviewDate(f.invoice_date_candidate||''),'date'],
          ['transaction_date','Transaction Date',normalizeReviewDate(f.transaction_date_candidate||f.invoice_date_candidate||''),'date'],
          ['net_amount','Net Amount',f.net_amount_candidate??'','number'],
          ['total_amount','Total Amount',f.total_amount_candidate??'','number'],
          ['vat_amount','VAT Amount',f.vat_amount_candidate??'','number'],
          ['currency','Currency',f.currency_candidate||'','text'],
          ['foreign_currency','Foreign Currency',f.foreign_currency_candidate||'','text'],
          ['foreign_amount','Foreign Amount',f.foreign_amount_candidate??'','number'],
          ['forex_rate','Forex Rate to AED',f.forex_rate_candidate??'','number'],
          ['forex_rate_date','Forex Rate Date',normalizeReviewDate(f.forex_rate_date_candidate||f.invoice_date_candidate||''),'date'],
          ['forex_rate_source','Forex Rate Source',f.forex_rate_source_candidate||'','text']
        ];
        fields.forEach(([key,label,value,type])=>{
          const wrap=document.createElement('label');wrap.textContent=label;
          const input=document.createElement('input');input.name=key;input.type=type;input.value=value;
          if(type==='number'){input.step='0.01';input.min=documentTypeSelect.value==='TAX_CREDIT_NOTE'?'-999999999':'0';}
          wrap.append(input);form.append(wrap);
        });
        documentTypeSelect.addEventListener('change',()=>{
          const minimum=documentTypeSelect.value==='TAX_CREDIT_NOTE'?'-999999999':'0';
          form.querySelectorAll('input[name="net_amount"],input[name="vat_amount"],input[name="total_amount"]').forEach(input=>{input.min=minimum;});
          financialCheck.textContent=documentTypeSelect.value==='TAX_CREDIT_NOTE'
            ?'Credit-note check: signed negative net, VAT and total must balance.'
            :'Financial check: enter Subtotal / Net Amount, VAT Amount and Invoice Total.';
          updateFinancialCheck();
        });
        const financialCheck=document.createElement('div');
        financialCheck.className='financial-check';
        financialCheck.style.cssText='margin:8px 0;padding:8px 10px;border:1px solid #9a741e;border-radius:7px;font-size:11px;background:#100d06;';
        financialCheck.setAttribute('role','status');
        financialCheck.textContent='Financial check: enter Subtotal / Net Amount, VAT Amount and Invoice Total.';
        form.append(financialCheck);
        const artifactBar=document.createElement('div');artifactBar.className='detail-tools';
        [['text','Download extracted TXT'],['header-csv','Download invoice CSV'],['items-csv','Download items CSV']].forEach(([kind,label])=>{
          const link=document.createElement('a');link.className='detail-btn';link.textContent=label;
          link.href='/api/uploads/'+encodeURIComponent(item.intake_id)+'/artifact/'+kind;link.setAttribute('download','');
          artifactBar.append(link);
        });
        form.append(artifactBar);
        const extractedItems=Array.isArray(item.extracted_items)?item.extracted_items:[];
        if(extractedItems.length){
          const itemTitle=document.createElement('div');itemTitle.className='file-meta';itemTitle.textContent='Extracted invoice line items — review and edit before saving';form.append(itemTitle);
          const itemTable=document.createElement('div');itemTable.className='ap-item-editor';
          const itemInputs=[];
          extractedItems.forEach((line,index)=>{
            const group=document.createElement('div');group.className='ap-item-row';
            const desc=document.createElement('input');desc.value=line.description||'';desc.dataset.field='description';desc.placeholder='Description';
            const qty=document.createElement('input');qty.type='number';qty.step='0.0001';qty.value=line.quantity??'';qty.dataset.field='quantity';qty.title='Quantity';
            const unitIncl=document.createElement('input');unitIncl.type='number';unitIncl.step='0.0001';unitIncl.value=line.unit_price_incl_vat??'';unitIncl.dataset.field='unit_price_incl_vat';unitIncl.title='Unit price incl. VAT';
            const unit=document.createElement('input');unit.type='number';unit.step='0.0001';unit.value=line.unit_price_excl_vat??'';unit.dataset.field='unit_price_excl_vat';unit.title='Unit price excl. VAT';
            const lineNet=document.createElement('input');lineNet.type='number';lineNet.step='0.01';lineNet.value=line.line_net_amount??'';lineNet.dataset.field='line_net_amount';lineNet.title='Line net amount';
            const rate=document.createElement('input');rate.type='number';rate.step='0.01';rate.value=line.vat_rate_percent??'';rate.dataset.field='vat_rate_percent';rate.title='VAT rate %';
            const vatLine=document.createElement('input');vatLine.type='number';vatLine.step='0.01';vatLine.value=line.vat_amount??'';vatLine.dataset.field='vat_amount';vatLine.title='VAT amount';
            const totalLine=document.createElement('input');totalLine.type='number';totalLine.step='0.01';totalLine.value=line.line_total_incl_vat??'';totalLine.dataset.field='line_total_incl_vat';totalLine.title='Line total incl. VAT';
            [desc,qty,unitIncl,unit,lineNet,rate,vatLine,totalLine].forEach(el=>group.append(el));itemTable.append(group);itemInputs.push(group);
          });
          form.append(itemTable);form.dataset.itemRows='true';
          form._apItemRows=itemInputs;
        }
        const actions=document.createElement('div');actions.className='review-actions';
        const reject=document.createElement('button');reject.type='button';reject.className='reject-btn';reject.textContent='Reject';
        reject.addEventListener('click',async()=>{if(!confirm('Reject this upload? The original file will be preserved.'))return;reject.disabled=true;try{await api('/api/uploads/'+item.intake_id+'/reject',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason:'Rejected by AP reviewer'})});toast('Upload rejected; original preserved.');await loadIntakeQueue();}catch(e){toast('Reject failed: '+e.message);reject.disabled=false;}});
        const approve=document.createElement('button');approve.type='button';approve.className='approve-btn';approve.textContent='Approve & Save Invoice';
        const updateFinancialCheck=()=>{
          const values={};form.querySelectorAll('input[name]').forEach(input=>values[input.name]=input.value.trim());
          const keys=['net_amount','vat_amount','total_amount'];
          const missing=keys.filter(k=>values[k]==='');
          if(missing.length){
            financialCheck.style.borderColor='#d94b4b';financialCheck.style.color='#ff8b8b';
            financialCheck.textContent='FINANCIAL MISMATCH — REVIEW REQUIRED: '+missing.map(k=>({net_amount:'Subtotal / Net Amount',vat_amount:'VAT Amount',total_amount:'Invoice Total'}[k])).join(', ')+' missing. Approval is blocked.';
            approve.disabled=true;return false;
          }
          const net=Number(values.net_amount),vat=Number(values.vat_amount),total=Number(values.total_amount);
          if(![net,vat,total].every(Number.isFinite)){
            financialCheck.style.borderColor='#d94b4b';financialCheck.style.color='#ff8b8b';
            financialCheck.textContent='FINANCIAL MISMATCH — REVIEW REQUIRED: enter valid numeric amounts.';
            approve.disabled=true;return false;
          }
          const difference=net+vat-total;
          if(Math.abs(difference)>0.01){
            financialCheck.style.borderColor='#d94b4b';financialCheck.style.color='#ff8b8b';
            financialCheck.textContent='FINANCIAL MISMATCH — REVIEW REQUIRED: '+net.toFixed(2)+' + '+vat.toFixed(2)+' = '+(net+vat).toFixed(2)+'; invoice total is '+total.toFixed(2)+'. Difference: '+difference.toFixed(2)+' AED. Approval blocked.';
            approve.disabled=true;return false;
          }
          financialCheck.style.borderColor='#20a85a';financialCheck.style.color='#75e6a0';
          financialCheck.textContent='FINANCIAL CHECK PASSED: '+net.toFixed(2)+' + '+vat.toFixed(2)+' = '+total.toFixed(2)+' AED.';
          approve.disabled=false;return true;
        };
        form.querySelectorAll('input[name="net_amount"],input[name="vat_amount"],input[name="total_amount"]').forEach(input=>input.addEventListener('input',updateFinancialCheck));
        approve.addEventListener('click',async()=>{if(!updateFinancialCheck())return;const authorized=await requestActionAuthorization('approve');if(!authorized)return;const payload={};form.querySelectorAll('input[name],select[name]').forEach(input=>payload[input.name]=input.value.trim());payload.items=(form._apItemRows||[]).map(group=>{const row={};group.querySelectorAll('[data-field]').forEach(input=>row[input.dataset.field]=input.value.trim());return row;});approve.disabled=true;try{const result=await api('/api/uploads/'+item.intake_id+'/approve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});toast(result.excel_sync_warning?'APPROVED IN POSTGRESQL; EXCEL SYNC FAILED: '+result.excel_sync_warning:'Invoice approved and Excel register updated: '+result.invoice.invoice_id);await loadIntakeQueue();await loadDashboardSummary();loadFinancialCharts();}catch(e){toast('Cannot save: '+e.message);updateFinancialCheck();}});
        updateFinancialCheck();
        actions.append(reject,approve);form.append(actions);cardContent.append(form);
      }
      batchContent.append(card);
      });
      batchDetails.append(batchContent);
      target.append(batchDetails);
    });
  }catch(e){target.textContent='Upload queue unavailable: '+e.message;}
}
async function loadAuditTrail(){const body=document.getElementById('auditTrailBody');if(!body)return;try{const q=encodeURIComponent(document.getElementById('auditSearch')?.value||''),event=encodeURIComponent(document.getElementById('auditEventFilter')?.value||''),from=encodeURIComponent(document.getElementById('auditDateFrom')?.value||''),to=encodeURIComponent(document.getElementById('auditDateTo')?.value||'');const data=await api('/api/audit-trail?limit=300&q='+q+'&event='+event+'&date_from='+from+'&date_to='+to);body.replaceChildren();if(!data.items?.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=7;td.textContent='No audit events found.';tr.append(td);body.append(tr);return;}data.items.forEach(item=>{const tr=document.createElement('tr'),vals=[item.created_at||'',item.invoice_number||item.event_details?.invoice_number||'—',item.supplier_name||item.event_details?.supplier_name||'—',item.event_type||'',item.event_status||'',item.source||'',JSON.stringify(item.event_details||{})];vals.forEach(v=>{const td=document.createElement('td');td.textContent=String(v);tr.append(td);});body.append(tr);});}catch(e){body.replaceChildren();const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=7;td.textContent='Audit trail unavailable: '+e.message;tr.append(td);body.append(tr);}}

function normalizeReviewDate(value){
  const v=String(value||'').trim();
  let m=v.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if(m)return m[3]+'-'+m[2].padStart(2,'0')+'-'+m[1].padStart(2,'0');
  m=v.match(/^(\d{1,2})[- ]([A-Za-z]{3})[- ](\d{2,4})$/);
  if(m){const months={jan:'01',feb:'02',mar:'03',apr:'04',may:'05',jun:'06',jul:'07',aug:'08',sep:'09',oct:'10',nov:'11',dec:'12'};const mm=months[m[2].toLowerCase()];let yy=m[3];if(yy.length===2)yy='20'+yy;if(mm)return yy+'-'+mm+'-'+m[1].padStart(2,'0');}
  return /^\d{4}-\d{2}-\d{2}$/.test(v)?v:'';
}
let activeInvoiceFilter='all';
function applyInvoiceFilter(){
  const rows=[...document.querySelectorAll('#recentInvoicesBody tr')];
  rows.forEach(row=>{row.hidden=activeInvoiceFilter!=='all' && row.dataset.invoiceState!==activeInvoiceFilter;});
  document.querySelectorAll('[data-invoice-filter]').forEach(button=>{
    const active=button.dataset.invoiceFilter===activeInvoiceFilter;
    button.classList.toggle('active',active);
    button.setAttribute('aria-pressed',String(active));
  });
}
document.querySelectorAll('.month-summary-table [data-invoice-filter]').forEach(row=>row.addEventListener('click',()=>{activeInvoiceFilter=activeInvoiceFilter===row.dataset.invoiceFilter?'all':row.dataset.invoiceFilter;applyInvoiceFilter();const title=document.querySelector('.recent-invoices-title');if(title){const label=activeInvoiceFilter==='all'?'All':activeInvoiceFilter==='pending'?'Pending':'Approved';title.dataset.filterLabel=label;}}));

function renderFinancialPie(pieId,legendId,parts){
  const pie=document.getElementById(pieId),legend=document.getElementById(legendId);if(!pie||!legend)return;
  const colors=['#d5a52b','#d9534f'];const total=parts.reduce((n,x)=>n+Math.max(0,Number(x.value)||0),0);
  if(total<=0){pie.style.background='conic-gradient(#51472f 0 100%)';pie.innerHTML='<span>No data</span>';legend.textContent='No approved financial records';return;}
  let cursor=0;const slices=parts.map((part,i)=>{const pct=Math.max(0,Number(part.value)||0)/total*100;const start=cursor;cursor+=pct;return `${colors[i]} ${start}% ${cursor}%`;});
  pie.style.background=`conic-gradient(${slices.join(',')})`;pie.innerHTML='<span>'+moneyChart(total)+'</span>';
  legend.replaceChildren();parts.forEach((part,i)=>{const row=document.createElement('div'),swatch=document.createElement('i'),label=document.createElement('span'),amount=document.createElement('b');swatch.style.background=colors[i];label.textContent=part.label+' ';amount.textContent=moneyChart(part.value);row.append(swatch,label,amount);legend.append(row);});
}
function moneyChart(v){return 'AED '+Number(v||0).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});}
async function loadFinancialCharts(){
  const period=document.getElementById('chartPeriod')?.value||'month';
  const from=document.getElementById('chartFrom')?.value||'',to=document.getElementById('chartTo')?.value||'';
  const params=new URLSearchParams({period});if(period==='custom'){if(from)params.set('from',from);if(to)params.set('to',to);}
  try{
    const d=await api('/api/dashboard/financial-charts?'+params.toString(),{cache:'no-store'});
    renderFinancialPie('vatPie','vatLegend',[{label:'Invoice VAT',value:d.invoice_vat},{label:'Return VAT',value:d.return_vat}]);
    renderFinancialPie('returnPie','returnLegend',[{label:'Purchases',value:d.purchase_total},{label:'Returns',value:d.return_total}]);
    renderFinancialPie('totalRefundPie','totalRefundLegend',[{label:'Total Amount',value:d.purchase_total},{label:'Total Refund Amount',value:d.return_total}]);
    const refundNet=document.getElementById('totalRefundNet');if(refundNet)refundNet.textContent='Net Amount: '+moneyChart(d.net_ap);
    const vat=document.getElementById('netVatTotal'),ap=document.getElementById('netApTotal');
    if(vat)vat.textContent='Net VAT: '+moneyChart(d.net_vat);
    if(ap)ap.textContent='Net AP: '+moneyChart(d.net_ap);
    const bars=document.getElementById('monthlySpendChart');
    if(bars){bars.replaceChildren();const series=d.monthly_spend||[];const max=Math.max(1,...series.map(x=>Math.abs(Number(x.amount)||0)));
      series.forEach(x=>{const col=document.createElement('div');col.className='barcol';const bar=document.createElement('div');bar.className='bar';bar.style.height=Math.max(2,Math.abs(Number(x.amount)||0)/max*88)+'%';bar.title=moneyChart(x.amount);const label=document.createElement('small');label.textContent=x.label;col.append(bar,label);bars.append(col);});
    }
  }catch(e){['vatLegend','returnLegend'].forEach(id=>{const el=document.getElementById(id);if(el)el.textContent='Chart unavailable: '+e.message;});}
}
document.getElementById('chartPeriod')?.addEventListener('change',()=>{
  const custom=document.getElementById('chartPeriod').value==='custom';
  document.getElementById('chartFrom').hidden=!custom;document.getElementById('chartTo').hidden=!custom;
  loadFinancialCharts();
});
document.getElementById('refreshCharts')?.addEventListener('click',loadFinancialCharts);
document.getElementById('chartFrom')?.addEventListener('change',loadFinancialCharts);
document.getElementById('chartTo')?.addEventListener('change',loadFinancialCharts);
async function loadDashboardSummary(options={}){
  const ids=['kpiPending','kpiApproved','kpiPendingBeforeVat','kpiPendingVat','kpiPendingReturnsBeforeVat','kpiPendingReturnVat','kpiPendingNetBeforeVat','kpiPendingNetInputVat','kpiPendingNetTotal','kpiApprovedBeforeVat','kpiApprovedVat','kpiApprovedReturnsBeforeVat','kpiApprovedReturnVat','kpiApprovedNetBeforeVat','kpiApprovedNetInputVat','kpiApprovedNetTotal','kpiSummaryCount','kpiSummaryBeforeVat','kpiSummaryVat','kpiSummaryReturnsBeforeVat','kpiSummaryReturnVat','kpiSummaryNetBeforeVat','kpiSummaryNetInputVat','kpiSummaryNetTotal'];
  const money=v=>Number(v??0).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
  const refreshButton=document.getElementById('refreshFinancialSummary');
  if(options.manual&&refreshButton){refreshButton.disabled=true;refreshButton.textContent='↻ Refreshing…';refreshButton.style.opacity='.65';}
  try{
    // Each request runs a fresh PostgreSQL aggregation; no browser-side totals or cached response.
    const data=await api('/api/dashboard/summary?_refresh='+Date.now(),{cache:'no-store'});
    const month=data.current_month_totals||data.current_month;
    // Compatibility with older deployed backend versions returning flat totals.
    const p=month?.pending||{
      count:data.pending_count??0,
      before_vat:data.pending_before_vat??0,
      vat:data.pending_input_vat??data.pending_vat??0,
      total:data.pending_total??0,
      returns_before_vat:data.pending_returns_before_vat??0,
      return_vat:data.pending_return_vat??0,
      returns_total:data.pending_returns_total??0
    };
    const a=month?.approved||{
      count:data.approved_count??0,
      before_vat:data.approved_before_vat??0,
      vat:data.approved_input_vat??data.approved_vat??0,
      total:data.approved_total??0,
      returns_before_vat:data.approved_returns_before_vat??0,
      return_vat:data.approved_return_vat??0,
      returns_total:data.approved_returns_total??0
    };
    const t=month?.summary||{
      count:data.total_invoices??(Number(p.count||0)+Number(a.count||0)),
      before_vat:data.total_before_vat??(Number(p.before_vat||0)+Number(a.before_vat||0)),
      vat:data.total_input_vat??(Number(p.vat||0)+Number(a.vat||0)),
      total:data.total_amount??(Number(p.total||0)+Number(a.total||0)),
      returns_before_vat:data.total_returns_before_vat??(Number(p.returns_before_vat||0)+Number(a.returns_before_vat||0)),
      return_vat:data.total_return_vat??(Number(p.return_vat||0)+Number(a.return_vat||0)),
      returns_total:data.total_returns??(Number(p.returns_total||0)+Number(a.returns_total||0)),
      net_before_vat:data.net_before_vat??(Number(p.before_vat||0)+Number(a.before_vat||0)-Number(data.total_returns_before_vat||0)),
      net_input_vat:data.net_input_vat??(Number(p.vat||0)+Number(a.vat||0)-Number(data.total_return_vat||0)),
      net_total:data.net_total??(Number(p.total||0)+Number(a.total||0)-Number(data.total_returns||0))
    };
    document.getElementById('kpiCurrentMonth').textContent=month?.label||'Current Month';
    for(const [id,val] of Object.entries({kpiPending:p.count??0,kpiPendingBeforeVat:money(p.before_vat),kpiPendingVat:money(p.vat),kpiPendingReturnsBeforeVat:money(Math.abs(Number(p.returns_before_vat||0))),kpiPendingReturnVat:money(Math.abs(Number(p.return_vat||0))),kpiPendingNetBeforeVat:money(Number(p.before_vat||0)-Math.abs(Number(p.returns_before_vat||0))),kpiPendingNetInputVat:money(Number(p.vat||0)-Math.abs(Number(p.return_vat||0))),kpiPendingNetTotal:money(Number(p.total||0)-Math.abs(Number(p.returns_total||0))),kpiPendingTotal:money(p.total),kpiApproved:a.count??0,kpiApprovedBeforeVat:money(a.before_vat),kpiApprovedVat:money(a.vat),kpiApprovedReturnsBeforeVat:money(Math.abs(Number(a.returns_before_vat||0))),kpiApprovedReturnVat:money(Math.abs(Number(a.return_vat||0))),kpiApprovedNetBeforeVat:money(Number(a.before_vat||0)-Math.abs(Number(a.returns_before_vat||0))),kpiApprovedNetInputVat:money(Number(a.vat||0)-Math.abs(Number(a.return_vat||0))),kpiApprovedNetTotal:money(Number(a.total||0)-Math.abs(Number(a.returns_total||0))),kpiApprovedTotal:money(a.total),kpiSummaryCount:t.count??0,kpiSummaryBeforeVat:money(t.before_vat),kpiSummaryVat:money(t.vat),kpiSummaryReturnsBeforeVat:money(Math.abs(Number(t.returns_before_vat||0))),kpiSummaryReturnVat:money(Math.abs(Number(t.return_vat||0))),kpiSummaryNetBeforeVat:money(t.net_before_vat),kpiSummaryNetInputVat:money(t.net_input_vat),kpiSummaryNetTotal:money(t.net_total),kpiSummaryTotal:money(t.total)})){
      const el=document.getElementById(id); if(el)el.textContent=val;
    }
    if(options.manual)toast('Financial Summary refreshed from PostgreSQL.');
  }catch(error){ids.forEach(id=>{const el=document.getElementById(id);if(el)el.textContent='Unavailable';});console.error('Dashboard summary failed:',error);if(options.manual)toast('Financial Summary refresh failed: '+error.message);}
  finally{if(options.manual&&refreshButton){refreshButton.disabled=false;refreshButton.textContent='↻ Refresh';refreshButton.style.opacity='1';}}
}
const refreshFinancialSummary=document.getElementById('refreshFinancialSummary');
if(refreshFinancialSummary)refreshFinancialSummary.addEventListener('click',()=>loadDashboardSummary({manual:true}));
async function checkBackend(){
  try{
    const h=await api('/api/health');
    apiStatus.textContent=h.postgresql_connected?'Backend: connected · PostgreSQL ready':'Backend: running · database not ready';
    apiStatus.style.color=h.postgresql_connected?'#20c65a':'#ffb347';
    if(h.postgresql_connected)apiStatus.textContent+=' · local OCR extraction enabled';
  }catch(e){apiStatus.textContent='Backend: unavailable';apiStatus.style.color='#ff6b6b';}
}
processBtn.addEventListener('click',async()=>{
  const filesToUpload=selected.filter(file=>checkedFiles.has(file));
  if(!filesToUpload.length){toast('Please tick at least one invoice to upload.');return;}
  processBtn.disabled=true;const original=processBtn.textContent;processBtn.textContent='Uploading…';
  try{
    const user=await ensureAuthenticatedForUpload();
    if(!user){toast('Sign in is required. Your selected files have been kept for retry.');return;}
    const body=new FormData();
    filesToUpload.forEach(file=>body.append('files',file,file.name));
    const result=await api('/api/uploads/batch',{method:'POST',body});
    const acceptedNames=new Set((result.uploads||[]).map(x=>String(x.filename||'').toLowerCase()));
    const duplicateNames=new Set((result.duplicates||[]).map(x=>String(x.filename||'').toLowerCase()));
    const completedNames=new Set([...acceptedNames,...duplicateNames]);
    // Only remove files the backend accepted or positively identified as already uploaded.
    filesToUpload.filter(file=>completedNames.has(file.name.toLowerCase())).forEach(file=>checkedFiles.delete(file));
    selected=selected.filter(file=>!completedNames.has(file.name.toLowerCase()));
    input.value='';releasePreview();renderQueue();
    const uploaded=acceptedNames.size,duplicates=duplicateNames.size,failed=(result.errors||[]).length;
    let message='';
    if(uploaded)message=uploaded+' invoice(s) successfully transferred to Uploaded-Doc and registered in the AP system. TXT/CSV extraction has started; records now appear in Recent Invoices as processing or Pending Review.';
    if(duplicates){const duplicateInvoiceNos=[...new Set((result.duplicates||[]).map(x=>String(x.invoice_number||x.invoice_number_candidate||'').trim()).filter(Boolean))];duplicateInvoiceNumbers.clear();duplicateInvoiceNos.forEach(n=>duplicateInvoiceNumbers.add(normalizeInvoiceNumber(n)));const invoiceLabel=duplicateInvoiceNos.length?'Invoice No(s): '+duplicateInvoiceNos.join(', '):'Invoice number unavailable from duplicate response';showRecentDuplicateNotice('DUPLICATE · '+duplicates+' already registered · '+invoiceLabel+' · Press ESC to dismiss and continue');}else{duplicateInvoiceNumbers.clear();showRecentDuplicateNotice('');}
    if(failed)message+=(message?' ':'')+failed+' file(s) failed and remain selected so you can retry: '+result.errors.map(x=>x.filename+': '+x.error).join(' | ');
    if(!message&&!duplicates)message='No new files were uploaded. Check the selected files and try again.';
    if(uploaded)message+=' These invoices are not posted to the accounting ledger until human review and approval.';
    if(message)toast(message);
    await Promise.all([checkBackend(),loadIntakeQueue(),loadRecentInvoices(),loadDashboardSummary()]);
  }catch(e){toast('Batch upload failed: '+e.message+' Your selected files have been kept for retry.');}
  finally{processBtn.disabled=duplicateUploadLock;processBtn.textContent=original;renderQueue();}
});
renderQueue();
checkBackend();
loadIntakeQueue();
loadRecentInvoices();
loadDashboardSummary();
window.addEventListener('pageshow',()=>{loadDashboardSummary();});
window.addEventListener('focus',()=>{loadDashboardSummary();});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)loadDashboardSummary();});
setInterval(loadIntakeQueue,5000);
setInterval(loadRecentInvoices,5000);
setInterval(loadDashboardSummary,15000);
