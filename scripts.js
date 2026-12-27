

let vryxToastTimer=null;
const toast=m=>{
  const t=document.getElementById('toast');
  const message=document.getElementById('toastMessage');
  if(!t)return;
  if(message)message.textContent=String(m);else t.textContent=String(m);
  const approveButton=document.getElementById('recentApproveSelected');
  if(approveButton&&t.parentElement!==approveButton.parentElement){approveButton.insertAdjacentElement('afterend',t);}
  t.style.display='flex';
  if(vryxToastTimer)clearTimeout(vryxToastTimer);
  vryxToastTimer=setTimeout(()=>{t.style.display='none';vryxToastTimer=null;},5000);
};
function dismissVryxToast(){
  const t=document.getElementById('toast');
  if(t)t.style.display='none';
  if(vryxToastTimer)clearTimeout(vryxToastTimer);
  vryxToastTimer=null;
}
document.addEventListener('keydown',event=>{
  if(event.key==='Escape'){
    const t=document.getElementById('toast');
    if(t&&t.style.display!=='none'&&t.style.display!=='')dismissVryxToast();
  }
});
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
});
const navButtons=[...document.querySelectorAll('.nav button')];
const activityDialog=document.getElementById('agentActivityDialog');
const activityNav=document.getElementById('agentActivityNav');
function closeAgentActivity(){if(activityDialog)activityDialog.hidden=true;if(activityNav)activityNav.classList.remove('active');}
activityNav?.addEventListener('click',()=>{navButtons.forEach(x=>x.classList.remove('active'));activityNav.classList.add('active');activityDialog.hidden=false;document.getElementById('closeAgentActivity')?.focus();});
document.getElementById('closeAgentActivity')?.addEventListener('click',closeAgentActivity);
activityDialog?.addEventListener('click',event=>{if(event.target===activityDialog)closeAgentActivity();});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&activityDialog&&!activityDialog.hidden)closeAgentActivity();});
const auditDialog=document.getElementById('auditTrailDialog'),auditNav=document.getElementById('auditTrailNav');
// Keep the audit dialog closed on every fresh dashboard load; it opens only from its navigation control.
if(auditDialog)auditDialog.hidden=true;
function closeAuditTrail(){if(auditDialog)auditDialog.hidden=true;if(auditNav)auditNav.classList.remove('active');}
auditNav?.addEventListener('click',async()=>{const authorized=await requestActionAuthorization('audit_view',250);if(!authorized)return;navButtons.forEach(x=>x.classList.remove('active'));auditNav.classList.add('active');auditDialog.hidden=false;loadAuditTrail();});
document.getElementById('closeAuditTrail')?.addEventListener('click',closeAuditTrail);
document.getElementById('refreshAuditTrail')?.addEventListener('click',loadAuditTrail);
document.getElementById('auditSearch')?.addEventListener('input',loadAuditTrail);
document.getElementById('auditEventFilter')?.addEventListener('input',loadAuditTrail);
document.getElementById('auditDateFrom')?.addEventListener('change',loadAuditTrail);
document.getElementById('auditDateTo')?.addEventListener('change',loadAuditTrail);
document.getElementById('clearAuditTrail')?.addEventListener('click',async()=>{if(!confirm('Clear invoice and upload audit history for testing? Invoice records and files will remain. A system reset event will be retained.'))return;const ok=await requestActionAuthorization('clear_audit');if(!ok)return;try{const r=await api('/api/audit-trail/clear',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});toast('Audit cleanup complete. '+(r.invoice_audit_events_cleared+r.upload_audit_events_cleared+(r.system_audit_events_cleared||0)+(r.classification_audit_events_cleared||0))+' events cleared.');await loadAuditTrail();}catch(e){toast('Audit cleanup failed: '+e.message);}});


const fileRegisterDialog=document.getElementById('fileRegisterDialog');
function closeFileRegister(){if(fileRegisterDialog)fileRegisterDialog.hidden=true;document.body.classList.remove('file-register-print');}
function fileRegisterParams(){const p=new URLSearchParams();document.querySelectorAll('#fileRegisterDialog [data-filter]').forEach(el=>{if(el.value)p.set(el.dataset.filter,el.value)});return p.toString();}
async function loadFileRegister(){const body=document.getElementById('fileRegisterBody'),summary=document.getElementById('fileRegisterSummary');body.innerHTML='<tr><td colspan="16">Loading live File Register from PostgreSQL…</td></tr>';try{const data=await api('/api/reports/file-register?'+fileRegisterParams());const rows=data.items||[];const yearSelect=document.querySelector('#fileRegisterDialog [data-filter=year]');if(yearSelect&&yearSelect.options.length===1){[...new Set(rows.map(x=>x.year).filter(Boolean))].sort((a,b)=>b-a).forEach(y=>{const o=document.createElement('option');o.value=y;o.textContent=y;yearSelect.append(o);});}summary.textContent=rows.length+' file record(s) shown. Month and Year are derived from Date Transaction. Missing transaction dates remain blank and are not inferred from upload date.';body.replaceChildren();if(!rows.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=16;td.textContent='No file records match the selected filters.';tr.append(td);body.append(tr);return;}rows.forEach(r=>{const tr=document.createElement('tr');const vals=[r.month,r.year,r.transaction_date||'MISSING',r.uploaded_at,r.supplier,r.invoice_number,r.uploaded_status,r.approved_status,r.approved_at,r.posted_status,r.posted_at,r.processing_status,r.original_filename,r.document_type,r.record_id];vals.forEach((v,i)=>{const td=document.createElement('td');td.textContent=String(v??'');if([6,7,9].includes(i))td.className=String(v)==='YES'?'file-register-status-yes':'file-register-status-no';if(i===2&&!r.transaction_date)td.className='file-register-status-no';tr.append(td);});const td=document.createElement('td'),a=document.createElement('a');a.href=r.original_file_url;a.target='_blank';a.rel='noopener';a.textContent='View Original';td.append(a);tr.append(td);body.append(tr);});}catch(e){summary.textContent='File Register unavailable: '+e.message;body.innerHTML='<tr><td colspan="16">Unable to load records. Check PostgreSQL connection and try Refresh.</td></tr>';}}
function openFileRegister(){fileRegisterDialog.hidden=false;loadFileRegister();}
document.getElementById('closeFileRegister')?.addEventListener('click',closeFileRegister);
document.getElementById('refreshFileRegister')?.addEventListener('click',loadFileRegister);
document.getElementById('exportFileRegister')?.addEventListener('click',()=>{window.location.href='/api/reports/file-register.xlsx?'+fileRegisterParams();});
document.getElementById('printFileRegister')?.addEventListener('click',()=>{document.body.classList.add('file-register-print');window.print();setTimeout(()=>document.body.classList.remove('file-register-print'),500);});
fileRegisterDialog?.addEventListener('click',e=>{if(e.target===fileRegisterDialog)closeFileRegister();});
document.querySelectorAll('#fileRegisterDialog [data-filter]').forEach(el=>el.addEventListener(el.tagName==='INPUT'&&el.type==='text'?'input':'change',()=>{if(el.dataset.filter==='year'){}loadFileRegister();}));
const invoicePurgeDialog=document.getElementById('invoicePurgeDialog');
const invoicePurgePreview=document.getElementById('invoicePurgePreview');
const invoicePurgeStatus=document.getElementById('invoicePurgeStatus');
const runInvoicePurgeButton=document.getElementById('runInvoicePurge');
let invoiceBackupVerified=false;
let invoiceProgressPoll=null, invoiceProgressStarted=0, invoiceProgressElapsed=null;
const invoiceActionButtons=()=>['runInvoiceBackup','runInvoiceRestore','runInvoicePurge','refreshInvoicePurgePreview'].map(id=>document.getElementById(id)).filter(Boolean);
function setInvoiceBusy(busy){
  invoiceActionButtons().forEach(b=>{if(busy)b.disabled=true;else{b.disabled=(b.id==='runInvoicePurge')?!invoiceBackupVerified:false;}});
  document.getElementById('invoiceOperationProgress').hidden=!busy;
  const meta=document.getElementById('invoiceOperationMeta');
  if(meta)meta.hidden=!busy;
  if(invoiceProgressPoll){clearInterval(invoiceProgressPoll);invoiceProgressPoll=null;}
  if(invoiceProgressElapsed){clearInterval(invoiceProgressElapsed);invoiceProgressElapsed=null;}
  if(busy){
    invoiceProgressStarted=Date.now();
    const counter=document.getElementById('invoiceOperationCounter');
    const metaText=document.getElementById('invoiceOperationMetaText');
    if(metaText)metaText.textContent='Starting operation…';
    const updateElapsed=()=>{const sec=Math.floor((Date.now()-invoiceProgressStarted)/1000);if(counter)counter.textContent='Elapsed '+String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0');};
    updateElapsed();invoiceProgressElapsed=setInterval(updateElapsed,500);
    const poll=async()=>{try{
      const s=await api('/api/admin/invoice-purge/progress');
      if(metaText){
        const count=s.total>0?` · ${s.current} / ${s.total}`:' · Working';
        metaText.textContent=(s.stage||'Processing')+count+(s.message?' — '+s.message:'');
      }
    }catch(_e){}};
    poll();invoiceProgressPoll=setInterval(poll,650);
  }
}
async function refreshInvoicePurgePreview(){invoicePurgePreview.textContent='Checking PostgreSQL transaction counts and designated invoice folders…';try{const r=await api('/api/admin/invoice-purge/preview');const lines=(r.tables||[]).map(x=>x.table+': '+x.rows+' row(s)');invoicePurgePreview.textContent='DATABASE ROWS TO PURGE: '+r.total_rows+'\n'+lines.join('\n')+'\n\nINVOICE FILES TO PURGE: '+r.files+'\nFile types: '+(r.file_types||[]).join(', ')+'\n\nEligible folders:\n'+(r.scope||[]).join('\n');}catch(e){invoicePurgePreview.textContent='Preview unavailable: '+e.message;}}
document.getElementById('invoicePurgeNav')?.addEventListener('click',async()=>{navButtons.forEach(x=>x.classList.remove('active'));document.getElementById('invoicePurgeNav').classList.add('active');invoicePurgeDialog.hidden=false;invoiceBackupVerified=false;runInvoicePurgeButton.disabled=true;invoicePurgeStatus.textContent='PURGE BLOCKED — BACKUP REQUIRED\nYou cannot proceed with PURGE until a verified backup is completed in this session.\nRun BACKUP first. Your invoice records have not been deleted.';await refreshInvoicePurgePreview();await loadInvoiceBackupChoices();});
document.getElementById('closeInvoicePurge')?.addEventListener('click',()=>{invoicePurgeDialog.hidden=true;});
document.getElementById('refreshInvoicePurgePreview')?.addEventListener('click',refreshInvoicePurgePreview);
document.getElementById('runInvoiceBackup')?.addEventListener('click',async()=>{const ok=await requestActionAuthorization('backup_invoice_data');if(!ok)return;const b=document.getElementById('runInvoiceBackup');setInvoiceBusy(true);b.textContent='Creating backup…';invoicePurgeStatus.textContent='Creating PostgreSQL dump and invoice-file archive. Do not close the application.';try{const r=await api('/api/admin/invoice-purge/backup',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});invoiceBackupVerified=!!r.verified;runInvoicePurgeButton.disabled=!invoiceBackupVerified;invoicePurgeStatus.textContent='BACKUP VERIFIED — PURGE AUTHORIZED\nDatabase: '+r.database_backup+'\nFiles: '+r.file_backup+' ('+r.files_backed_up+' files)\nLocation: '+r.backup_dir+'\n\nThe backup passed verification for this session. PURGE is now available.';await refreshInvoicePurgePreview();}catch(e){invoiceBackupVerified=false;runInvoicePurgeButton.disabled=true;invoicePurgeStatus.textContent='BACKUP VERIFICATION FAILED — PURGE BLOCKED\nThe backup could not be verified. Run BACKUP again and resolve the reported errors.\nNo purge operation was performed.\n\n'+e.message;}finally{setInvoiceBusy(false);b.textContent='1 · BACKUP INVOICE DATA';}});
async function loadInvoiceBackupChoices(){const sel=document.getElementById('invoiceBackupSelect');try{const r=await api('/api/admin/invoice-purge/backups');sel.innerHTML='<option value="">Select verified backup ZIP</option>'+(r.backups||[]).map(x=>'<option value="'+x.name.replace(/&/g,'&amp;').replace(/"/g,'&quot;')+'">'+x.name+'</option>').join('');}catch(e){sel.innerHTML='<option value="">Backup list unavailable</option>';}}
async function runInvoiceLifecycleOperation(buttons,stage,work){const progress=document.getElementById('invoiceOperationProgress');setInvoiceBusy(true);buttons.forEach(b=>b.disabled=true);progress.hidden=false;invoicePurgeStatus.textContent=stage+'… Please wait; do not close the application.';try{return await work();}finally{progress.hidden=true;setInvoiceBusy(false);buttons.forEach(b=>{b.disabled=(b.id==='runInvoicePurge')?!invoiceBackupVerified:false;});}}
document.getElementById('runInvoiceRestore')?.addEventListener('click',async()=>{const name=document.getElementById('invoiceBackupSelect').value;if(!name){alert('Select a backup ZIP first.');return;}if(!confirm('Restore AP invoice lifecycle data and invoice files from '+name+'? Existing invoice transaction tables must be empty.'))return;const ok=await requestActionAuthorization('restore_invoice_data');if(!ok)return;const buttons=[document.getElementById('runInvoiceBackup'),runInvoicePurgeButton,document.getElementById('runInvoiceRestore'),document.getElementById('refreshInvoicePurgePreview')];await runInvoiceLifecycleOperation(buttons,'RESTORE IN PROGRESS',async()=>{try{const r=await api('/api/admin/invoice-purge/restore',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:name})});invoicePurgeStatus.textContent='RESTORE FINISHED\nSource: '+r.source+'\nInvoice rows present after restore: '+r.restored_rows+'\nFiles restored: '+r.files_restored+'\nMasters, users, settings and schema were not restored.';await refreshInvoicePurgePreview();}catch(e){invoicePurgeStatus.textContent='RESTORE FAILED\n'+e.message;}});});
runInvoicePurgeButton?.addEventListener('click',async()=>{
  if(!invoiceBackupVerified){
    invoicePurgeStatus.textContent='PURGE BLOCKED — BACKUP REQUIRED\nYou cannot proceed because a verified backup has not been completed for this purge session.\nPlease run BACKUP first. Your invoice records have not been deleted.';
    alert('PURGE BLOCKED — BACKUP REQUIRED. Run and verify BACKUP first.');
    return;
  }
  const typed=prompt('This permanently deletes invoice transactions and designated invoice files. The verified backup will be retained.\n\nType PURGE to continue:');
  if(typed!=='PURGE')return;
  const ok=await requestActionAuthorization('purge_invoice_data');if(!ok)return;
  const buttons=invoiceActionButtons();
  await runInvoiceLifecycleOperation(buttons,'PURGE IN PROGRESS',async()=>{
    try{
      const r=await api('/api/admin/invoice-purge/execute',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirmation:'PURGE'})});
      invoiceBackupVerified=false;
      invoicePurgeStatus.textContent='PURGE COMPLETED\nDatabase rows cleared: '+r.database_rows_cleared+'\nFiles deleted: '+r.deleted_files+'\nBackup retained at: '+r.backup_dir;
      await refreshInvoicePurgePreview();
    }catch(e){
      invoicePurgeStatus.textContent='PURGE BLOCKED OR FAILED\n'+e.message+'\n\nIf the backup is missing, invalid or out of date, run BACKUP again. No purge is authorized.';
      invoiceBackupVerified=false;
      await refreshInvoicePurgePreview();
    }
  });
  runInvoicePurgeButton.disabled=true;
});
document.querySelectorAll('[data-page]').forEach(b=>b.addEventListener('click',()=>{
  navButtons.forEach(x=>x.classList.toggle('active',x.dataset.page===b.dataset.page));
  if(b.dataset.page==='Upload Invoice'){document.getElementById('dropZone').scrollIntoView({behavior:'smooth',block:'center'});toast('Upload Invoice panel ready');}
  else if(b.dataset.page==='Dashboard'){document.querySelector('.stats').scrollIntoView({behavior:'smooth',block:'start'});toast('Dashboard selected');}
  else if(b.dataset.page==='Reports'){openFileRegister();}
  else if(b.dataset.page==='Invoices'){openInvoiceDateReport();}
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
async function api(path,options={}){
  const response=await fetch(path,{credentials:'same-origin',cache:'no-store',...options});
  const raw=await response.text();
  let data={};
  try{data=raw?JSON.parse(raw):{};}catch(_parseError){
    data={detail:raw.replace(/<[^>]*>/g,' ').replace(/\\s+/g,' ').trim().slice(0,500)};
  }
  if(!response.ok) {
    const duplicateNames=(Array.isArray(data.duplicates)?data.duplicates:[])
      .map(item=>String(item.filename||'').trim()).filter(Boolean);
    const duplicateMessage=duplicateNames.length
      ? ' Duplicate file(s): '+duplicateNames.join(', ')+'. Nothing from this batch was added.'
      : '';
    const message=[data.error,data.detail].filter(Boolean).join(' — ');
    const error=new Error((message||('HTTP '+response.status))+duplicateMessage);
    error.status=response.status;
    throw error;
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
async function undoInvoiceApproval(item,button){const reason=prompt('Why are you reversing this approval?');if(reason===null)return;if(reason.trim().length<5){alert('Enter a reason of at least 5 characters.');return;}if(!confirm('Undo approval for '+(item.invoice_number||'this invoice')+' and return it to Pending Review?'))return;const ok=await requestActionAuthorization('undo_approval');if(!ok)return;if(button){button.disabled=true;button.textContent='Reversing…';}try{await api('/api/invoices/'+encodeURIComponent(item.invoice_id)+'/undo-approval',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason})});toast('Approval reversed. Invoice returned to Pending Review.');await Promise.all([loadRecentInvoices(),loadIntakeQueue(),loadDashboardSummary(),loadAuditTrail()]);loadFinancialCharts();}catch(e){console.error('Undo Approval failed:',e);if(button){button.disabled=false;button.textContent='Undo Approval';button.title='Undo Approval failed. Check the VRYX application log.';}}}

async function loadRecentInvoices(){
  const body=document.getElementById('recentInvoicesBody');
  if(!body)return;
  try{
    // Preserve checkbox selections across the automatic five-second Recent Invoices refresh.
    // Replacing the table body otherwise clears checked inputs before the user clicks Approve Selected.
    const selectedIntakeIds=new Set(
      [...body.querySelectorAll('.recent-approve-select:checked')].map(box=>String(box.value))
    );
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
          currency:f.currency_candidate||f.currency||'',
          foreign_currency:f.foreign_currency_candidate||f.foreign_currency||'',
          foreign_amount:f.foreign_amount_candidate??f.foreign_amount??null,
          forex_rate:f.forex_rate_candidate??f.forex_rate??null,
          aed_equivalent:f.aed_equivalent_candidate??f.aed_equivalent??null,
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
        approveBox.checked=selectedIntakeIds.has(String(approveBox.value));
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
      const del=window.VryxAPDeleteApp.createButton(item,{
        api,toast,label:'Delete',className:'recent-action-btn',
        style:'border-color:#a33a32;background:#250d0b;color:#ffaaa3',
        title:'Permanently delete this invoice and its exclusively linked SQL, TXT, CSV, Excel and document records',
        reason:'Permanently deleted from Recent Invoices by reviewer',
        refresh:async()=>{await Promise.all([loadRecentInvoices(),loadIntakeQueue(),loadDashboardSummary()]);await loadFinancialCharts();}
      });
      actions.append(del);
      if(item._registered && String(item.approval_status||'APPROVED').toUpperCase()==='APPROVED' && !item.is_posted && !item.posting_reference){const undo=document.createElement('button');undo.type='button';undo.className='recent-action-btn';undo.hidden=true;undo.style.display='none';undo.textContent='Undo Approval';undo.title='Return approved but unposted invoice to Pending Review';undo.addEventListener('click',event=>{event.stopPropagation();undoInvoiceApproval(item,undo);});actions.append(undo);}
      if(item._registered && item.is_posted){const reverse=document.createElement('button');reverse.type='button';reverse.className='recent-action-btn';reverse.textContent='Reverse Posting';reverse.title='Requires a configured general-ledger posting integration';reverse.addEventListener('click',async event=>{event.stopPropagation();if(!confirm('Request reversal of the posted journal entry for '+(item.invoice_number||'this invoice')+'?'))return;const ok=await requestActionAuthorization('reverse_posting');if(!ok)return;try{await api('/api/invoices/'+encodeURIComponent(item.invoice_id)+'/reverse-posting',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});}catch(e){alert(e.message);}});actions.append(reverse);}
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
function vryxConfirm(options={}){
  const overlay=document.getElementById('vryxConfirmOverlay'),title=document.getElementById('vryxConfirmTitle'),message=document.getElementById('vryxConfirmMessage'),details=document.getElementById('vryxConfirmDetails'),note=document.getElementById('vryxConfirmNote'),accept=document.getElementById('vryxConfirmAccept'),cancel=document.getElementById('vryxConfirmCancel');
  if(!overlay||!accept||!cancel)return Promise.resolve(window.confirm(options.message||'Confirm this action?'));
  title.textContent=options.title||'Confirm action';message.textContent=options.message||'Please confirm this action.';details.textContent=options.details||'';details.hidden=!options.details;note.textContent=options.note||'';accept.textContent=options.confirmText||'Confirm';
  overlay.hidden=false;document.querySelector('.app')?.setAttribute('inert','');document.body.style.overflow='hidden';
  return new Promise(resolve=>{let done=false;const finish=value=>{if(done)return;done=true;document.removeEventListener('keydown',onKey,true);accept.removeEventListener('click',onAccept);cancel.removeEventListener('click',onCancel);overlay.hidden=true;document.querySelector('.app')?.removeAttribute('inert');document.body.style.overflow='';resolve(value);};const onAccept=()=>finish(true),onCancel=()=>finish(false);const onKey=event=>{if(overlay.hidden)return;if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();finish(false);}else if(event.key==='Enter'&&overlay.contains(document.activeElement)){event.preventDefault();finish(true);}else if(event.key==='Tab'){const f=[cancel,accept],i=f.indexOf(document.activeElement);if(event.shiftKey&&i<=0){event.preventDefault();accept.focus();}else if(!event.shiftKey&&i===1){event.preventDefault();cancel.focus();}}else if(!overlay.contains(event.target)){event.preventDefault();event.stopImmediatePropagation();}};accept.addEventListener('click',onAccept);cancel.addEventListener('click',onCancel);document.addEventListener('keydown',onKey,true);cancel.focus();});
}
window.VryxConfirm=vryxConfirm;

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
  if(!await vryxConfirm({title:'Confirm invoice approval',message:'You are about to approve and save '+selected.length+' selected pending invoice(s).',details:names,note:'Each invoice will use its existing review form and validation. Failed invoices will remain pending.',confirmText:'Confirm Approval'}))return;
  const authorized=await requestActionAuthorization('approve',selected.length);if(!authorized)return;
  const button=document.getElementById('recentApproveSelected');
  button.disabled=true;button.textContent='Approving…';
  const failures=[],successes=[];
  for(const item of selected){
    try{
      const detail=[...document.querySelectorAll('#agentQueueStatus .intake-detail')].find(node=>String(node.dataset.intakeId)===String(item.id));
      const form=detail?.querySelector('.review-form');
      // If the queue accordion is not rendered, backend hydrates from saved OCR TXT extraction.
      const payload={};
      if(form){
        form.querySelectorAll('input[name],select[name]').forEach(input=>payload[input.name]=input.value.trim());
        payload.items=(form._apItemRows||[]).map(group=>{const row={};group.querySelectorAll('[data-field]').forEach(input=>row[input.dataset.field]=input.value.trim());return row;});
      }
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
        if(!await vryxConfirm({title:'Confirm invoice approval',message:'You are about to approve and save '+entries.length+' selected invoice(s).',details:names,note:'Each invoice will be validated and processed separately. Any failed invoice will remain pending.',confirmText:'Confirm Approval'}))return;
        const authorized=await requestActionAuthorization('approve',entries.length);if(!authorized)return;
        bulkButton.disabled=true;bulkButton.textContent='Approving…';
        const successes=[],failures=[];
        for(const entry of entries){
          try{
            const form=entry.card?.querySelector('.review-form');
            const payload={};
            if(form){
              form.querySelectorAll('input[name],select[name]').forEach(input=>payload[input.name]=input.value.trim());
              payload.items=(form._apItemRows||[]).map(group=>{const item={};group.querySelectorAll('[data-field]').forEach(input=>item[input.dataset.field]=input.value.trim());return item;});
            }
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
        const remove=window.VryxAPDeleteApp.createButton(item,{
          api,toast,label:'Remove',className:'queue-remove-btn',
          title:'Permanently delete this upload and its exclusively linked SQL, original document, TXT, CSV and Excel records',
          reason:'Removed from active AP intake queue by reviewer',
          confirmText:'PERMANENTLY DELETE this unregistered upload?\n\nThis removes only its original PDF/image, TXT, CSV, Excel register row and directly linked PostgreSQL records. Audit history is retained. Registered invoices are protected.',
          verify:async()=>{
            const verify=await api('/api/uploads?limit=200');
            const stillThere=(verify.items||[]).some(x=>String(x.intake_id)===String(item.intake_id));
            if(stillThere){let active='unknown backend';try{const build=await api('/api/system/build');active=build.build+' at '+build.backend_file;}catch(_diagnosticError){}throw new Error('The server reported deletion, but this intake UUID remains in the queue. Active backend: '+active);}
          },
          refresh:async()=>{await loadIntakeQueue();await loadFinancialCharts();}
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
        approve.addEventListener('click',async()=>{if(!updateFinancialCheck())return;const authorized=await requestActionAuthorization('approve');if(!authorized)return;const payload={};form.querySelectorAll('input[name],select[name]').forEach(input=>payload[input.name]=input.value.trim());payload.items=(form._apItemRows||[]).map(group=>{const row={};group.querySelectorAll('[data-field]').forEach(input=>row[input.dataset.field]=input.value.trim());return row;});approve.disabled=true;try{const result=await api('/api/uploads/'+item.intake_id+'/approve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});toast(result.excel_sync_warning?'APPROVED IN POSTGRESQL; EXCEL SYNC FAILED: '+result.excel_sync_warning:'Invoice approved and Excel register updated: '+result.invoice.invoice_id);await Promise.all([loadIntakeQueue(),loadRecentInvoices(),loadDashboardSummary()]);loadFinancialCharts();}catch(e){toast('Cannot save: '+e.message);updateFinancialCheck();}});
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

function renderFinancialPie(pieId,legendId,parts,palette){
  const pie=document.getElementById(pieId),legend=document.getElementById(legendId);if(!pie||!legend)return;
  // Each dashboard chart receives its own palette so colors have consistent,
  // chart-specific meaning and are not reused ambiguously across panels.
  const colors=palette||['#d5a52b','#4b9b75','#8b8b8b','#d9534f'];const total=parts.reduce((n,x)=>n+Math.max(0,Number(x.value)||0),0);
  if(total<=0){pie.style.background='conic-gradient(#343b46 0 100%)';pie.innerHTML='<span>No data</span>';legend.textContent='No financial records for the selected period';return;}
  let cursor=0;const slices=parts.map((part,i)=>{const pct=Math.max(0,Number(part.value)||0)/total*100;const start=cursor;cursor+=pct;return `${colors[i%colors.length]} ${start}% ${cursor}%`;});
  pie.style.background=`conic-gradient(${slices.join(',')})`;pie.innerHTML='<span>'+moneyChart(total)+'</span>';
  legend.replaceChildren();parts.forEach((part,i)=>{const row=document.createElement('div'),swatch=document.createElement('i'),label=document.createElement('span'),amount=document.createElement('b');swatch.style.background=colors[i%colors.length];label.textContent=part.label+' ';amount.textContent=moneyChart(part.value);row.append(swatch,label,amount);legend.append(row);});
}
function moneyChart(v){return 'AED '+Number(v||0).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});}
let financialChartsRequestId=0;
function renderInvoiceStatusBars(containerId,parts){
  const host=document.getElementById(containerId);if(!host)return;
  host.replaceChildren();
  const max=Math.max(1,...parts.map(x=>Number(x.value)||0));
  const colors=['#FBBF24','#34D399','#F87171'];
  const chart=document.createElement('div');chart.className='status-bars-grid';
  parts.forEach((part,i)=>{
    const item=document.createElement('div');item.className='status-bar-item';
    const value=document.createElement('strong');value.className='status-bar-value';value.textContent=Number(part.value||0).toLocaleString();
    const track=document.createElement('div');track.className='status-bar-track';
    const bar=document.createElement('div');bar.className='status-bar-fill';bar.style.height=(Math.max(0,Number(part.value)||0)/max*100)+'%';bar.style.background=`linear-gradient(180deg,${colors[i]},${colors[i]}99)`;bar.style.boxShadow=`0 0 10px ${colors[i]}44`;
    const label=document.createElement('span');label.className='status-bar-label';label.textContent=part.label;
    track.append(bar);item.append(value,track,label);chart.append(item);
  });
  host.append(chart);
}
async function loadFinancialCharts(){
  const requestId=++financialChartsRequestId;
  const period=document.getElementById('chartPeriod')?.value||'all';
  const from=document.getElementById('chartFrom')?.value||'',to=document.getElementById('chartTo')?.value||'';
  const params=new URLSearchParams({period});if(period==='custom'){if(from)params.set('from',from);if(to)params.set('to',to);}
  try{
    let d;
    let lastError=null;
    for(let attempt=0;attempt<10;attempt++){
      if(requestId!==financialChartsRequestId)return;
      try{
        d=await api('/api/dashboard/financial-charts?'+params.toString(),{cache:'no-store'});
        lastError=null;
        break;
      }catch(error){
        lastError=error;
        const message=String(error?.message||'').toLowerCase();
        const permanentSqlError=/syntax error|column .* does not exist|relation .* does not exist|undefined table|undefined column|invalid input syntax|cannot cast/.test(message);
        const transientNetworkError=error instanceof TypeError;
        const transientServerError=[502,503,504].includes(error?.status);
        if(permanentSqlError||(!transientNetworkError&&!transientServerError)||attempt===9)throw error;
        const delay=Math.min(1000*Math.pow(2,attempt),10000);
        ['vatLegend','returnLegend','totalRefundLegend'].forEach(id=>{const el=document.getElementById(id);if(el)el.textContent='Recalculating dashboard… (attempt '+(attempt+1)+' of 10)';});
        await new Promise(resolve=>setTimeout(resolve,delay));
      }
    }
    if(lastError)throw lastError;
    // A slower response from an earlier filter must never overwrite the latest selection.
    if(requestId!==financialChartsRequestId)return;
    renderFinancialPie('vatPie','vatLegend',[{label:'Pending Input VAT',value:d.pending_input_vat},{label:'Approved Input VAT',value:d.approved_input_vat}],['#22C7D6','#A78BFA']);
    renderFinancialPie('returnPie','returnLegend',[{label:'Purchases',value:d.purchase_total},{label:'Returns',value:d.return_total}],['#3B82F6','#F97316']);
    renderFinancialPie('totalRefundPie','totalRefundLegend',[{label:'Invoice Amount',value:d.all_purchase_total??d.purchase_total},{label:'Return Amount',value:d.all_return_total??d.return_total}],['#E879F9','#14B8A6']);
    const statusParts=[{label:'Pending',value:d.status_counts?.pending||0},{label:'Approved',value:d.status_counts?.approved||0},{label:'Reversed',value:d.status_counts?.reversed||0}];
    renderInvoiceStatusBars('approvalStatusBars',statusParts);
    const statusTotal=document.getElementById('approvalStatusTotal');if(statusTotal)statusTotal.textContent='Invoices: '+statusParts.reduce((n,x)=>n+Number(x.value||0),0).toLocaleString();
    const refundNet=document.getElementById('totalRefundNet');if(refundNet)refundNet.textContent='Net Amount: '+moneyChart(d.all_net_ap??d.net_ap);
    const vat=document.getElementById('netVatTotal'),ap=document.getElementById('netApTotal');
    if(vat)vat.textContent='Net VAT: '+moneyChart(d.net_vat);
    if(ap)ap.textContent='Net AP: '+moneyChart(d.net_ap);
    const bars=document.getElementById('monthlySpendChart');
    if(bars){
      bars.replaceChildren();
      // Fixed calendar order for FY2026; never trust the database's text-label ordering.
      const monthNames=['January','February','March','April','May','June','July','August','September','October','November','December'];
      const monthShort=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
      const monthTotals=Array(12).fill(0);
      const monthIndex=(item)=>{
        const raw=String(item.month ?? item.label ?? item.period ?? item.date ?? '').trim();
        const yearMatch=raw.match(/\b(20\d{2})\b/);
        if(yearMatch && Number(yearMatch[1])!==2026)return -1;
        const numeric=Number(item.month);
        if(Number.isInteger(numeric)&&numeric>=1&&numeric<=12)return numeric-1;
        const lower=raw.toLowerCase();
        return monthNames.findIndex((name,i)=>lower.includes(name.toLowerCase())||lower.includes(monthShort[i].toLowerCase()));
      };
      (Array.isArray(d.monthly_spend)?d.monthly_spend:[]).forEach(item=>{
        const i=monthIndex(item);
        if(i>=0)monthTotals[i]+=Number(item.amount)||0;
      });
      const max=Math.max(1,...monthTotals.map(v=>Math.abs(v)));
      monthTotals.forEach((amount,i)=>{
        const col=document.createElement('div');col.className='barcol';
        col.style.flex='1 1 0';col.style.minWidth='0';col.style.maxWidth='none';
        const bar=document.createElement('div');bar.className='bar'+(amount<0?' negative':'');
        bar.style.height=(amount===0?'2px':Math.max(2,Math.abs(amount)/max*88)+'%');
        bar.title=monthNames[i]+' 2026: '+moneyChart(amount);
        bar.setAttribute('aria-label',bar.title);
        const label=document.createElement('small');label.textContent=monthShort[i];label.title=monthNames[i]+' 2026';
        label.style.fontSize='9px';col.append(bar,label);bars.append(col);
      });
    }
  }catch(e){
    if(requestId!==financialChartsRequestId)return;
    ['vatLegend','returnLegend','totalRefundLegend'].forEach(id=>{const el=document.getElementById(id);if(el)el.textContent='Chart unavailable: '+e.message;});
    ['vatPie','returnPie','totalRefundPie'].forEach(id=>{const el=document.getElementById(id);if(el)el.innerHTML='<span>Chart unavailable</span>';});
    const bars=document.getElementById('monthlySpendChart');if(bars)bars.textContent='Chart unavailable: '+e.message;
    console.error('Financial charts failed to load:',e);
  }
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
    // Sequence 178: successful uploads are already visible in the Uploaded Record
    // card and Recent Invoices, so do not show a redundant success toast.
    let message='';
    if(duplicates){const duplicateInvoiceNos=[...new Set((result.duplicates||[]).map(x=>String(x.invoice_number||x.invoice_number_candidate||'').trim()).filter(Boolean))];duplicateInvoiceNumbers.clear();duplicateInvoiceNos.forEach(n=>duplicateInvoiceNumbers.add(normalizeInvoiceNumber(n)));const invoiceLabel=duplicateInvoiceNos.length?'Invoice No(s): '+duplicateInvoiceNos.join(', '):'Invoice number unavailable from duplicate response';showRecentDuplicateNotice('DUPLICATE · '+duplicates+' already registered · '+invoiceLabel+' · Press ESC to dismiss and continue');}else{duplicateInvoiceNumbers.clear();showRecentDuplicateNotice('');}
    if(failed)message=failed+' file(s) failed and remain selected so you can retry: '+result.errors.map(x=>x.filename+': '+x.error).join(' | ');
    if(message)toast(message);
    await Promise.all([loadIntakeQueue(),loadRecentInvoices(),loadDashboardSummary()]);
    await loadFinancialCharts();
  }catch(e){
    const message=String(e.message||e);
    if(message.toLowerCase().includes('duplicate')){
      toast('UPLOAD BLOCKED — '+message+' Remove the duplicate file(s) from the selection before trying again.');
    }else{
      toast('Batch upload failed: '+message+' Your selected files have been kept for retry.');
    }
  }
  finally{processBtn.disabled=duplicateUploadLock;processBtn.textContent=original;renderQueue();}
});
renderQueue();
loadIntakeQueue();
loadRecentInvoices();
loadDashboardSummary();
loadFinancialCharts();
window.addEventListener('pageshow',()=>{loadDashboardSummary();loadFinancialCharts();});
window.addEventListener('focus',()=>{loadDashboardSummary();loadFinancialCharts();});
document.addEventListener('visibilitychange',()=>{if(!document.hidden){loadDashboardSummary();loadFinancialCharts();}});
setInterval(loadIntakeQueue,5000);
setInterval(loadRecentInvoices,5000);
setInterval(loadDashboardSummary,15000);
setInterval(loadFinancialCharts,15000);


async function openInvoiceDateReport(){
 const modal=document.getElementById('invoiceDateReport');if(!modal)return;
 modal.hidden=false;
 const today=new Date();const iso=d=>{const x=new Date(d.getTime()-d.getTimezoneOffset()*60000);return x.toISOString().slice(0,10);};
 const from=document.getElementById('invoiceReportFrom'),to=document.getElementById('invoiceReportTo');
 if(!from.value){const first=new Date(today.getFullYear(),today.getMonth(),1);from.value=iso(first);}if(!to.value)to.value=iso(today);
 document.getElementById('invoiceReportResults').innerHTML='<div class="file-meta">Select a date range and click View Report.</div>';
 document.getElementById('invoiceReportCount').textContent='Choose a date range.';
 document.getElementById('printInvoiceDateReport').disabled=true;
}
function closeInvoiceDateReport(){const modal=document.getElementById('invoiceDateReport');if(modal)modal.hidden=true;document.body.classList.remove('invoice-report-print');}
document.getElementById('closeInvoiceDateReport')?.addEventListener('click',closeInvoiceDateReport);
document.getElementById('invoiceDateReport')?.addEventListener('click',e=>{if(e.target.id==='invoiceDateReport')closeInvoiceDateReport();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){const m=document.getElementById('invoiceDateReport');if(m&&!m.hidden)closeInvoiceDateReport();}});
let invoiceReportExportState=null;
function invoiceReportDownload(blob,filename){const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1500);}
function invoiceReportFilename(ext){const from=document.getElementById('invoiceReportFrom').value||'from',to=document.getElementById('invoiceReportTo').value||'to';return 'VRYX-Invoice-Register-'+from+'-to-'+to+'.'+ext;}
function invoiceReportCsvCell(value){const v=String(value??'');return '"'+v.replace(/"/g,'""')+'"';}
document.getElementById('exportInvoiceReportCsv')?.addEventListener('click',()=>{if(!invoiceReportExportState)return;const {rows,cols}=invoiceReportExportState;const lines=[cols.map(c=>invoiceReportCsvCell(c[0])).join(','),...rows.map(r=>cols.map(c=>invoiceReportCsvCell(c[1](r))).join(','))];invoiceReportDownload(new Blob(['\ufeff'+lines.join('\r\n')],{type:'text/csv;charset=utf-8;'}),invoiceReportFilename('csv'));});
document.getElementById('exportInvoiceReportExcel')?.addEventListener('click',()=>{if(!invoiceReportExportState)return;const {rows,cols,heading}=invoiceReportExportState;const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const table='<table><caption>'+esc(heading)+'</caption><thead><tr>'+cols.map(c=>'<th>'+esc(c[0])+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+cols.map(c=>'<td>'+esc(c[1](r))+'</td>').join('')+'</tr>').join('')+'</tbody></table>';const workbook='<html><head><meta charset="utf-8"></head><body>'+table+'</body></html>';invoiceReportDownload(new Blob(['\ufeff',workbook],{type:'application/vnd.ms-excel;charset=utf-8;'}),invoiceReportFilename('xls'));});
document.getElementById('viewInvoiceDateReport')?.addEventListener('click',async()=>{
 const from=document.getElementById('invoiceReportFrom').value,to=document.getElementById('invoiceReportTo').value;
 const status=document.querySelector('input[name="invoiceReportStatus"]:checked')?.value||'both';
 const results=document.getElementById('invoiceReportResults'),count=document.getElementById('invoiceReportCount'),print=document.getElementById('printInvoiceDateReport'),excel=document.getElementById('exportInvoiceReportExcel'),csv=document.getElementById('exportInvoiceReportCsv');
 if(!from||!to||from>to){count.textContent='Please enter a valid date range.';return;}
 results.innerHTML='<div class="file-meta">Loading invoice register…</div>';print.disabled=true;excel.disabled=true;csv.disabled=true;invoiceReportExportState=null;
 try{
  const requests=[];
  if(status==='approved'||status==='both')requests.push(api('/api/invoices?limit=1000').then(data=>({kind:'approved',items:Array.isArray(data.items)?data.items:[]})));
  if(status==='pending'||status==='both')requests.push(api('/api/uploads?limit=1000').then(data=>({kind:'pending',items:Array.isArray(data.items)?data.items:[]})));
  const responses=await Promise.all(requests);
  const approved=responses.find(x=>x.kind==='approved')?.items||[];
  const pending=(responses.find(x=>x.kind==='pending')?.items||[])
    .filter(x=>String(x.processing_status||'').toUpperCase()==='PENDING_REVIEW')
    .map(x=>{
      const f=x.extracted_fields||{};
      return {...x,_reportStatus:'Pending',_reportDate:f.invoice_date_candidate||f.transaction_date_candidate||x.uploaded_at||x.batch_uploaded_at||'',
       invoice_date:f.invoice_date_candidate||f.transaction_date_candidate||'',supplier_name:f.supplier_name_candidate||'Supplier extraction pending',
       invoice_number:f.invoice_number_candidate||'Invoice number pending',
       additional_reference_number:f.additional_reference_number_candidate||f.reference_invoice_number_candidate||f.reference_inv_no_candidate||f.original_invoice_number_candidate||'',
       currency:f.currency_candidate||f.currency||'AED',document_type:String(f.document_type_candidate||f.document_type||'').toUpperCase(),
       subtotal:f.net_amount_candidate??f.subtotal_candidate??f.subtotal??null,net_amount:f.net_amount_candidate??f.subtotal_candidate??f.subtotal??null,
       vat_amount:f.vat_amount_candidate??f.vat_amount??null,total_amount:f.total_amount_candidate??f.total_amount??null};
    });
  const approvedRows=approved.map(x=>({...x,_reportStatus:'Approved',_reportDate:x.invoice_date||x.transaction_date||x.uploaded_at||''}));
  let all=status==='pending'?pending:(status==='approved'?approvedRows:[...approvedRows,...pending]);
  // Avoid showing the same invoice twice if an intake record is also present in the registered response.
  const seen=new Set();
  all=all.filter(x=>{const key=String(x.invoice_id||x.intake_id||((x.invoice_number||'')+'|'+(x.supplier_name||'')+'|'+(x.invoice_date||x._reportDate||''))).toLowerCase();if(seen.has(key))return false;seen.add(key);return true;});
  // Normalize invoice dates from the API before comparing them with the date inputs.
  // Supports ISO dates, ISO timestamps, and dashboard display dates such as "23 Nov 2026".
  const invoiceReportDateISO=value=>{
    if(value===null||value===undefined||value==='')return '';
    const raw=String(value).trim();
    let m=raw.match(/^(\\d{4})-(\\d{1,2})-(\\d{1,2})/);
    if(m)return m[1]+'-'+m[2].padStart(2,'0')+'-'+m[3].padStart(2,'0');
    m=raw.match(/^(\\d{1,2})[\\s/-]+([A-Za-z]{3,})[\\s/-]+(\\d{4})$/);
    if(m){
      const months={jan:'01',feb:'02',mar:'03',apr:'04',may:'05',jun:'06',jul:'07',aug:'08',sep:'09',oct:'10',nov:'11',dec:'12'};
      const month=months[m[2].slice(0,3).toLowerCase()];
      if(month)return m[3]+'-'+month+'-'+m[1].padStart(2,'0');
    }
    const parsed=new Date(raw);
    if(!Number.isNaN(parsed.getTime())){
      const y=parsed.getFullYear(),mo=String(parsed.getMonth()+1).padStart(2,'0'),d=String(parsed.getDate()).padStart(2,'0');
      return y+'-'+mo+'-'+d;
    }
    return '';
  };
  const rows=all.filter(x=>{
    const d=invoiceReportDateISO(x._reportDate||x.invoice_date||x.transaction_date);
    x._reportDateISO=d;
    return d&&d>=from&&d<=to;
  }).sort((a,b)=>a._reportDateISO.localeCompare(b._reportDateISO));
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const money=v=>{const n=Number(v);return v===null||v===undefined||v===''||!Number.isFinite(n)?'—':Math.abs(n).toLocaleString('en-AE',{minimumFractionDigits:2,maximumFractionDigits:2});};
  const cols=[
   ['Date',x=>x.invoice_date||x.transaction_date||x._reportDate||''],['Supplier',x=>x.supplier_name||'—'],['Invoice No.',x=>x.invoice_number||'—'],
   ['Addl. Ref. No.',x=>x.additional_reference_number||'—'],['Currency',x=>x.currency||'AED'],
   ['Invoice Amount (Excl. VAT)',x=>String(x.document_type||'').toUpperCase()==='TAX_CREDIT_NOTE'?'—':money(x.display_subtotal??x.subtotal??x.net_amount??x.net_amount_candidate)],
   ['Invoice VAT',x=>String(x.document_type||'').toUpperCase()==='TAX_CREDIT_NOTE'?'—':money(x.display_vat_amount??x.vat_amount??x.vat_amount_candidate)],
   ['Return Amount',x=>String(x.document_type||'').toUpperCase()==='TAX_CREDIT_NOTE'?money(x.display_subtotal??x.subtotal??x.net_amount??x.net_amount_candidate):'—'],
   ['Return VAT',x=>String(x.document_type||'').toUpperCase()==='TAX_CREDIT_NOTE'?money(x.display_vat_amount??x.vat_amount??x.vat_amount_candidate):'—'],
   ['Total',x=>money(x.display_total_amount??x.total_amount??x.total_amount_candidate)],['Status',x=>x._reportStatus||'Approved']
  ];
  const reportHeading='AI VRYX E-Invoicing AP — Invoice Register | Period: '+from+' to '+to+' | '+(status==='both'?'Both Invoices':status==='pending'?'Pending Invoice':'Approved Invoice');
  invoiceReportExportState={rows,cols,heading:reportHeading};
  let html='<div class="report-heading" style="display:none;font-weight:700;margin:0 0 10px">AI VRYX E-Invoicing AP — Invoice Register<br>Period: '+esc(from)+' to '+esc(to)+' · '+esc(status==='both'?'Both Invoices':status==='pending'?'Pending Invoice':'Approved Invoice')+'</div>';
  html+='<table><thead><tr>'+cols.map(c=>'<th>'+c[0]+'</th>').join('')+'</tr></thead><tbody>';
  if(rows.length)html+=rows.map(x=>'<tr>'+cols.map(c=>'<td>'+esc(c[1](x))+'</td>').join('')+'</tr>').join('');
  else html+='<tr><td colspan="11">No '+esc(status==='both'?'invoices':status+' invoices')+' found for this date range.</td></tr>';
  html+='</tbody></table>';results.innerHTML=html;count.textContent=rows.length+' invoice(s) · '+(status==='both'?'Both':status==='pending'?'Pending':'Approved')+' · '+from+' to '+to;print.disabled=rows.length===0;excel.disabled=rows.length===0;csv.disabled=rows.length===0;
 }catch(err){invoiceReportExportState=null;excel.disabled=true;csv.disabled=true;results.innerHTML='<div class="file-meta">Unable to load invoice register: '+String(err.message||err).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))+'</div>';count.textContent='Report could not be loaded.';}
});
document.getElementById('printInvoiceDateReport')?.addEventListener('click',()=>{
 const results=document.getElementById('invoiceReportResults');
 if(!invoiceReportExportState||!invoiceReportExportState.rows.length||!results?.querySelector('table'))return;
 document.body.classList.add('invoice-report-print');
 requestAnimationFrame(()=>requestAnimationFrame(()=>window.print()));
});
window.addEventListener('afterprint',()=>document.body.classList.remove('invoice-report-print'));
(()=>{
  const exitButton=document.getElementById('vryxExitButton');
  const overlay=document.getElementById('vryxExitOverlay');
  const cancel=document.getElementById('vryxExitCancel');
  const confirmExit=document.getElementById('vryxExitConfirm');
  const exitScreen=document.getElementById('vryxExitScreen');
  const closeTab=document.getElementById('vryxCloseTab');
  if(!exitButton||!overlay||!cancel||!confirmExit||!exitScreen)return;
  const openDialog=()=>{overlay.hidden=false;cancel.focus();};
  const closeDialog=()=>{overlay.hidden=true;exitButton.focus();};
  exitButton.addEventListener('click',openDialog);
  cancel.addEventListener('click',closeDialog);
  overlay.addEventListener('click',event=>{if(event.target===overlay)closeDialog();});
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!overlay.hidden){event.preventDefault();closeDialog();}});
  const attemptClose=()=>{try{window.open('','_self');window.close();}catch(_){/* Browser may block closing a tab it did not open. */}};
  confirmExit.addEventListener('click',()=>{overlay.hidden=true;document.querySelector('.app')?.setAttribute('aria-hidden','true');exitScreen.hidden=false;document.title='Exited · AI VRYX E-Invoicing AP';attemptClose();});
  closeTab?.addEventListener('click',attemptClose);
})();
