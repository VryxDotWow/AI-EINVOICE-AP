
let toastTimer=null;const toast=m=>{const t=document.getElementById('toast');const message=document.getElementById('toastMessage');if(message)message.textContent=String(m);else t.textContent=String(m);t.style.display='flex';clearTimeout(toastTimer);toastTimer=setTimeout(()=>{t.style.display='none';},4500);};document.getElementById('toastDismiss')?.addEventListener('click',()=>{document.getElementById('toast').style.display='none';});
const navButtons=[...document.querySelectorAll('.nav button')];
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
input.addEventListener('change',()=>{addFiles(input.files);if(input.files.length===1)showPreview(input.files[0]);input.value='';});
zone.addEventListener('dragover',e=>{e.preventDefault();zone.classList.add('drag');});
zone.addEventListener('dragleave',()=>zone.classList.remove('drag'));
zone.addEventListener('drop',e=>{e.preventDefault();zone.classList.remove('drag');addFiles(e.dataTransfer.files);if(e.dataTransfer.files.length===1)showPreview(e.dataTransfer.files[0]);});
clearBtn.addEventListener('click',()=>{selected=[];checkedFiles.clear();releasePreview();renderQueue();toast('File selection cleared');});
document.getElementById('selectAllFiles').addEventListener('click',()=>{selected.forEach(file=>checkedFiles.add(file));renderQueue();});
document.getElementById('deselectAllFiles').addEventListener('click',()=>{checkedFiles.clear();renderQueue();});
const apiStatus=null;
async function api(path,options={}){
  const response=await fetch(path,options);
  const data=await response.json().catch(()=>({}));
  if(!response.ok) {
    const message=[data.error,data.detail].filter(Boolean).join(' — ');
    throw new Error(message||('HTTP '+response.status));
  }
  return data;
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
  if(registered)return {label:'Registered',cls:'registered'};
  const s=String(item.processing_status||'').toUpperCase();
  const map={PENDING_AGENT:['Uploaded · Queued','pending'],PROCESSING:['TXT Extraction','pending'],TEXT_READY:['TXT Ready · CSV Queued','pending'],CSV_PROCESSING:['Generating CSV','pending'],PENDING_REVIEW:['Pending Review','pending'],FAILED:['Extraction Failed','failed'],REJECTED:['Rejected','failed']};
  return map[s]||[s.replaceAll('_',' ')||'Uploaded','pending'];
}
async function openDarkPdf(url,title){
  // Open synchronously from the click handler so the browser does not block the tab.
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
  const note=doc.createElement('span');note.textContent='Loading original document…';note.style.cssText='color:#bdb7aa;font-size:11px;';
  bar.append(label,note,toggle);
  const frame=doc.createElement('iframe');frame.title=title||'Invoice PDF';frame.style.cssText='display:block;width:100%;height:calc(100% - 48px);border:0;background:#050607;filter:invert(.88) hue-rotate(180deg);';
  doc.body.append(bar,frame);
  let dark=true;
  toggle.addEventListener('click',()=>{dark=!dark;frame.style.filter=dark?'invert(.88) hue-rotate(180deg)':'none';toggle.textContent=dark?'Original Colors':'Dark Mode';});
  try{
    // Fetch through the same-origin API first. This avoids embedding an error/JSON
    // response in the PDF viewer, which Chromium reports as an invalid response.
    const response=await fetch(url,{method:'GET',credentials:'same-origin',cache:'no-store'});
    if(!response.ok){
      let detail='HTTP '+response.status;
      try{const payload=await response.clone().json();detail=payload.detail||payload.error||detail;}catch(_){try{const body=(await response.text()).trim();if(body)detail=body.slice(0,240);}catch(__){}}
      throw new Error(detail);
    }
    const blob=await response.blob();
    if(!blob.size)throw new Error('The server returned an empty document.');
    const signature=new Uint8Array(await blob.slice(0,5).arrayBuffer());
    const isPdf=signature.length===5&&String.fromCharCode(...signature)==='%PDF-';
    const contentType=(response.headers.get('content-type')||blob.type||'').toLowerCase();
    if(!isPdf && !contentType.startsWith('image/')){
      throw new Error('The server response is not a PDF or supported image. Check that the original upload is present and the backend file route is running.');
    }
    const viewBlob=isPdf?new Blob([blob],{type:'application/pdf'}):blob;
    const objectUrl=URL.createObjectURL(viewBlob);
    frame.src=objectUrl;
    note.textContent='Original file · '+(isPdf?'PDF':'Image');
    win.addEventListener('beforeunload',()=>URL.revokeObjectURL(objectUrl),{once:true});
  }catch(error){
    note.textContent='Unable to open original file';
    const message=doc.createElement('div');
    message.style.cssText='padding:22px;color:#ffb6a8;white-space:pre-wrap;';
    message.textContent='The original document could not be loaded.\n\n'+String(error.message||error);
    frame.replaceWith(message);
  }
}
async function loadRecentInvoices(){
  const body=document.getElementById('recentInvoicesBody');
  if(!body)return;
  try{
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
          invoice_date:f.invoice_date_candidate||f.transaction_date_candidate||x.uploaded_at,
          supplier_name:f.supplier_name_candidate||'Supplier extraction pending',
          invoice_number:f.invoice_number_candidate||x.original_filename||'Invoice number pending',
          original_invoice_reference_number:f.original_invoice_reference_number_candidate||'',
          document_type:f.document_type_candidate||'INVOICE',
          total_amount:f.total_amount_candidate??null,
          vat_amount:f.vat_amount_candidate??null
        };
      });
    const combined=[...registered,...pending].sort((a,b)=>new Date(b._sort||0)-new Date(a._sort||0)).slice(0,12);
    body.replaceChildren();
    if(!combined.length){const tr=document.createElement('tr');const td=document.createElement('td');td.colSpan=7;td.className='file-meta';td.textContent='No invoices uploaded yet.';tr.append(td);body.append(tr);return;}
    combined.forEach(item=>{
      const tr=document.createElement('tr');
      const st=statusLabel(item,item._registered);
      const values=[invoiceDateLabel(item.invoice_date),item.supplier_name||'—',item.invoice_number||'—',item.original_invoice_reference_number||'—',amountLabel(item.total_amount),amountLabel(item.vat_amount)];
      values.forEach(v=>{const td=document.createElement('td');td.textContent=String(v);tr.append(td);});
      const td=document.createElement('td');
      const badge=document.createElement('span');badge.className='status '+st.cls;badge.textContent=st.label;td.append(badge);
      const actions=document.createElement('div');actions.className='recent-invoice-actions';
      const del=document.createElement('button');del.type='button';del.className='recent-action-btn';del.textContent='Delete';
      del.title='Delete only this invoice and its directly linked records/files';
      del.style.cssText='border-color:#a33a32;background:#250d0b;color:#ffaaa3;margin-right:4px';
      del.addEventListener('click',async event=>{
        event.stopPropagation();
        const label=[item.supplier_name||'this supplier',item.invoice_number||'invoice',amountLabel(item.total_amount)].join(' · ');
        const prompt=item._registered
          ? 'PERMANENTLY DELETE ONLY THIS REGISTERED INVOICE?\n'+label+'\nIts directly linked database records and original/extraction files will be removed. This cannot be undone.'
          : 'DELETE ONLY THIS UNREGISTERED UPLOAD?\n'+label+'\nIts intake record and directly linked files will be removed. This cannot be undone.';
        if(!confirm(prompt))return;
        del.disabled=true;del.textContent='Deleting…';
        try{
          const endpoint=item._registered
            ? '/api/invoices/'+encodeURIComponent(item.invoice_id)+'/delete'
            : '/api/uploads/'+encodeURIComponent(item.intake_id)+'/clear';
          const result=await api(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason:'Deleted individually from Recent Invoices'})});
          if(item._registered && result.deleted!==true)throw new Error(result.error||'Server did not confirm deletion.');
          if(!item._registered && !result.upload)throw new Error(result.error||'Server did not confirm deletion.');
          toast('Deleted selected invoice: '+(item.invoice_number||item.invoice_id||item.original_filename));
          await Promise.all([loadRecentInvoices(),loadDashboardSummary()]);
        }catch(error){toast('DELETE FAILED: '+error.message);del.disabled=false;del.textContent='Delete';}
      });
      actions.append(del);
      const base=item._registered?('/api/invoices/'+encodeURIComponent(item.invoice_id)):('/api/uploads/'+encodeURIComponent(item.intake_id));
      const pdfOpen=document.createElement('button');pdfOpen.type='button';pdfOpen.className='recent-action-btn';pdfOpen.textContent='View PDF';pdfOpen.title='Open the original uploaded invoice PDF in a new browser tab.';
      pdfOpen.addEventListener('click',event=>{event.stopPropagation();openDarkPdf(base+'/file',item.original_filename||'Invoice PDF');});
      actions.append(pdfOpen);td.append(actions);tr.append(td);
      tr.title='Double-click this invoice row or select View PDF to open the original uploaded invoice. Use the PDF viewer’s download control if you need a copy.';
      tr.style.cursor='pointer';
      tr.addEventListener('dblclick',()=>{openDarkPdf(base+'/file',item.original_filename||'Invoice PDF');});
      body.append(tr);
    });
  }catch(error){
    body.replaceChildren();const tr=document.createElement('tr');const td=document.createElement('td');td.colSpan=7;td.className='file-meta';td.textContent='Recent invoices unavailable: '+error.message;tr.append(td);body.append(tr);
  }
}
async function loadIntakeQueue(){
  const target=document.getElementById('agentQueueStatus');
  try{
    const data=await api('/api/uploads?limit=200');
    // Preserve expanded batch/invoice panels across the 5-second queue refresh.
    const openBatchIds=new Set([...target.querySelectorAll('.intake-batch[open]')]
      .map(node=>node.dataset.batchId).filter(Boolean));
    const openInvoiceIds=new Set([...target.querySelectorAll('.intake-detail[open]')]
      .map(node=>node.dataset.intakeId).filter(Boolean));
    target.replaceChildren();
    if(!data.items.length){target.textContent='No server-side uploads yet.';return;}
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
        const fields=[
          ['supplier_name','Supplier',f.supplier_name_candidate||'','text'],
          ['supplier_trn','Supplier TRN',f.supplier_trn_candidate||'','text'],
          ['invoice_number','Invoice Number',f.invoice_number_candidate||'','text'],
          ['original_invoice_reference_number','Original Invoice Reference No.',f.original_invoice_reference_number_candidate||'','text'],
          ['document_type','Document Type',f.document_type_candidate||'INVOICE','text'],
          ['invoice_date','Invoice Date',normalizeReviewDate(f.invoice_date_candidate||''),'date'],
          ['transaction_date','Transaction Date',normalizeReviewDate(f.transaction_date_candidate||f.invoice_date_candidate||''),'date'],
          ['net_amount','Net Amount (AED)',f.net_amount_candidate??'','number'],
          ['total_amount','Total Amount (AED)',f.total_amount_candidate??'','number'],
          ['vat_amount','VAT Amount (AED)',f.vat_amount_candidate??'','number'],
          ['currency','Currency',f.currency_candidate||'AED','text']
        ];
        fields.forEach(([key,label,value,type])=>{
          const wrap=document.createElement('label');wrap.textContent=label;
          const input=document.createElement('input');input.name=key;input.type=type;input.value=value;
          if(type==='number'){input.step='0.01';if(!(key==='net_amount'||key==='vat_amount'||key==='total_amount')||String(f.document_type_candidate||'').toUpperCase()!=='TAX_CREDIT_NOTE')input.min='0';}
          wrap.append(input);form.append(wrap);
        });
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
        approve.addEventListener('click',async()=>{const payload={};form.querySelectorAll('input[name]').forEach(input=>payload[input.name]=input.value.trim());payload.items=(form._apItemRows||[]).map(group=>{const row={};group.querySelectorAll('[data-field]').forEach(input=>row[input.dataset.field]=input.value.trim());return row;});approve.disabled=true;try{const result=await api('/api/uploads/'+item.intake_id+'/approve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});toast('Invoice saved to AP Register: '+result.invoice.invoice_id);await loadIntakeQueue();await loadDashboardSummary();}catch(e){toast('Cannot save: '+e.message);approve.disabled=false;}});
        actions.append(reject,approve);form.append(actions);cardContent.append(form);
      }
      batchContent.append(card);
      });
      batchDetails.append(batchContent);
      target.append(batchDetails);
    });
  }catch(e){target.textContent='Upload queue unavailable: '+e.message;}
}
function normalizeReviewDate(value){
  const v=String(value||'').trim();
  let m=v.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if(m)return m[3]+'-'+m[2].padStart(2,'0')+'-'+m[1].padStart(2,'0');
  m=v.match(/^(\d{1,2})[- ]([A-Za-z]{3})[- ](\d{2,4})$/);
  if(m){const months={jan:'01',feb:'02',mar:'03',apr:'04',may:'05',jun:'06',jul:'07',aug:'08',sep:'09',oct:'10',nov:'11',dec:'12'};const mm=months[m[2].toLowerCase()];let yy=m[3];if(yy.length===2)yy='20'+yy;if(mm)return yy+'-'+mm+'-'+m[1].padStart(2,'0');}
  return /^\d{4}-\d{2}-\d{2}$/.test(v)?v:'';
}
async function loadDashboardSummary(){
  try{
    const data=await api('/api/dashboard/summary');
    const money=v=>'AED '+Number(v||0).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
    const set=(id,value)=>{const el=document.getElementById(id);if(el)el.textContent=value;};
    set('fsPendingCount',Number(data.pending_count||0).toLocaleString());
    set('fsPendingNet',money(data.pending_before_vat)); set('fsPendingVat',money(data.pending_input_vat)); set('fsPendingTotal',money(data.pending_total));
    set('fsApprovedCount',Number(data.approved_count||0).toLocaleString());
    set('fsApprovedNet',money(data.approved_before_vat)); set('fsApprovedVat',money(data.approved_input_vat)); set('fsApprovedTotal',money(data.approved_total));
    set('fsAllCount',Number(data.total_invoices||0).toLocaleString());
    set('fsAllNet',money(Number(data.pending_before_vat||0)+Number(data.approved_before_vat||0)));
    set('fsAllVat',money(Number(data.pending_input_vat||0)+Number(data.approved_input_vat||0)));
    set('fsAllTotal',money(Number(data.pending_total||0)+Number(data.approved_total||0)));
    set('financialSummaryError','');
  }catch(error){
    ['fsPendingCount','fsPendingNet','fsPendingVat','fsPendingTotal','fsApprovedCount','fsApprovedNet','fsApprovedVat','fsApprovedTotal','fsAllCount','fsAllNet','fsAllVat','fsAllTotal'].forEach(id=>{const el=document.getElementById(id);if(el)el.textContent='Unavailable';});
    const e=document.getElementById('financialSummaryError');if(e)e.textContent='Live totals unavailable: '+error.message;
    console.error('Dashboard summary failed:',error);
  }
}

async function checkBackend(){
  try{
    const h=await api('/api/health');
    /* Health check runs silently; data-query errors appear in the summary. */
  }catch(e){console.warn('Backend health check failed:',e.message);}
}
processBtn.addEventListener('click',async()=>{
  const filesToUpload=selected.filter(file=>checkedFiles.has(file));
  if(!filesToUpload.length){toast('Please tick at least one invoice to upload.');return;}
  processBtn.disabled=true;const original=processBtn.textContent;processBtn.textContent='Uploading…';
  try{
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
    if(duplicates)message+=(message?' ':'')+duplicates+' duplicate file(s) were already registered and were not uploaded again.';
    if(failed)message+=(message?' ':'')+failed+' file(s) failed and remain selected so you can retry: '+result.errors.map(x=>x.filename+': '+x.error).join(' | ');
    if(!message)message='No new files were uploaded. Check the selected files and try again.';
    if(uploaded)message+=' These invoices are not posted to the accounting ledger until human review and approval.';
    toast(message);
    await Promise.all([checkBackend(),loadIntakeQueue(),loadRecentInvoices(),loadDashboardSummary()]);
  }catch(e){toast('Batch upload failed: '+e.message+' Your selected files have been kept for retry.');}
  finally{processBtn.disabled=false;processBtn.textContent=original;renderQueue();}
});
renderQueue();
checkBackend();
loadIntakeQueue();
loadRecentInvoices();
loadDashboardSummary();
setInterval(loadIntakeQueue,5000);
setInterval(loadRecentInvoices,5000);
setInterval(loadDashboardSummary,15000);
