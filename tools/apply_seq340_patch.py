from __future__ import annotations
from pathlib import Path
from datetime import datetime
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "backend" / "ap_app.py"
FRONTEND = ROOT / "frontend" / "index.html"

IMPORT_MARK = "from backend.ap_payment_terms_engine import parse_payment_terms, calculate_discount"
IMPORT_BLOCK = IMPORT_MARK + "\nfrom backend.ap_invoice_lines import (\n    InvoiceLineError, get_invoice_line_editor_data, recover_invoice_lines, save_invoice_lines,\n)"
ROUTE_MARK = '@app.post("/api/invoices/<invoice_id>/post-to-jv")'
ROUTES = r'''@app.get("/api/invoices/<invoice_id>/line-items")
def invoice_line_items_editor_data(invoice_id):
    """Read invoice lines, approved expense GL accounts and OCR recovery availability."""
    try:
        return jsonify(get_invoice_line_editor_data(invoice_id))
    except InvoiceLineError as exc:
        return jsonify({"error": str(exc)}), 409
    except Exception:
        app.logger.exception("Could not load invoice line editor for %s", invoice_id)
        return jsonify({"error": "Could not load invoice lines and GL accounts."}), 503


def _invoice_line_change_actor():
    user = ap_auth.current_user()
    if user:
        if not user.get("is_admin") or int(user.get("user_level") or 0) < 3:
            raise InvoiceLineError("Administrator permission is required to change invoice lines or GL allocations.")
        actor = str(user.get("display_name") or user.get("username") or "").strip()
        if actor:
            return actor
        raise InvoiceLineError("A valid signed-in Administrator could not be identified.")
    setup = ap_auth.setup_status()
    if setup.get("setup_required"):
        return "Local Administrator"
    raise InvoiceLineError("Please sign in as Administrator before changing invoice lines or GL allocations.")


@app.post("/api/invoices/<invoice_id>/line-items/recover")
def recover_invoice_line_items(invoice_id):
    """Recover saved OCR lines only; this never invents or posts invoice values."""
    if not ap_action_security.consume("financial_correction"):
        return jsonify({"error": "Administrator authorization is required."}), 403
    try:
        actor = _invoice_line_change_actor()
        return jsonify(recover_invoice_lines(invoice_id, actor)), 200
    except InvoiceLineError as exc:
        return jsonify({"error": str(exc)}), 409
    except Exception:
        app.logger.exception("OCR line recovery failed for invoice %s", invoice_id)
        return jsonify({"error": "Could not recover invoice lines from the saved OCR record."}), 503


@app.put("/api/invoices/<invoice_id>/line-items")
def save_invoice_line_items(invoice_id):
    """Save reviewed line details and approved expense GL allocations."""
    if not ap_action_security.consume("financial_correction"):
        return jsonify({"error": "Administrator authorization is required."}), 403
    try:
        actor = _invoice_line_change_actor()
        data = request.get_json(silent=True) or {}
        return jsonify(save_invoice_lines(invoice_id, data.get("items"), actor)), 200
    except InvoiceLineError as exc:
        return jsonify({"error": str(exc)}), 409
    except Exception:
        app.logger.exception("Invoice line/GL allocation save failed for %s", invoice_id)
        return jsonify({"error": "Could not save invoice lines and GL allocations."}), 503


'''

MODAL_MARK = '<div id="vryxConfirmOverlay"'
MODAL = r'''<!-- SEQ340_INVOICE_LINES_EDITOR: controlled line-item and expense-GL editor -->
<div id="invoiceLineEditor" class="activity-dialog" hidden role="dialog" aria-modal="true" aria-labelledby="invoiceLineEditorTitle" style="z-index:18000">
  <div class="activity-dialog-card" style="width:min(1250px,98vw);max-height:94vh;overflow:auto;background:#08090a;border:1px solid #b88a2d;padding:16px">
    <div class="activity-dialog-head"><h2 id="invoiceLineEditorTitle" class="title" style="color:#ffdc70">INVOICE LINE ITEMS &amp; GL ALLOCATION</h2><button type="button" id="closeInvoiceLineEditor" class="detail-btn">CLOSE</button></div>
    <div id="invoiceLineEditorInvoice" class="file-meta" style="margin:8px 0"></div>
    <div id="invoiceLineEditorStatus" role="status" style="margin:8px 0;padding:9px;border:1px solid #66501f;border-radius:7px;color:#f4d77a;background:#100d06">Loading invoice lines…</div>
    <div id="invoiceLineEditorRecovery" style="margin:8px 0"></div>
    <div style="overflow:auto;max-width:100%"><div id="invoiceLineEditorRows" style="display:grid;gap:7px;min-width:1050px"></div></div>
    <div id="invoiceLineEditorTotals" style="margin:10px 0;padding:10px;border:1px solid #80601d;border-radius:7px;color:#f5d77e;font-size:12px">Line totals will appear here.</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:space-between;margin-top:12px"><button type="button" id="addInvoiceEditorLine" class="detail-btn">+ ADD LINE</button><div style="display:flex;gap:8px;flex-wrap:wrap"><button type="button" id="viewInvoiceEditorPdf" class="detail-btn">VIEW ORIGINAL PDF</button><button type="button" id="saveInvoiceEditorLines" class="goldbtn">SAVE LINES &amp; GL ALLOCATIONS</button></div></div>
    <p class="file-meta" style="margin-top:10px">Only active, approved EXPENSE accounts are selectable. Line net, VAT and total must reconcile exactly to the approved invoice header. Saving requires Administrator authorization and is recorded in the audit trail. This action does not post the invoice.</p>
  </div>
</div>
'''

JS_MARK = 'function vryxConfirm(options={}){'
JS = r'''/* SEQ340_INVOICE_LINES_EDITOR */
let vryxInvoiceLineEditorState=null;
function vryxLineMoney(value){const n=Number(value);return Number.isFinite(n)?n.toFixed(2):'0.00';}
function vryxLineInput(value,type='number',step='0.01',placeholder=''){
  const input=document.createElement('input');input.type=type;input.value=value??'';input.placeholder=placeholder;
  if(type==='number'){input.step=step;input.min='0';}
  input.style.cssText='box-sizing:border-box;width:100%;min-width:90px;background:#101214;color:#f7e8c0;border:1px solid #80601d;border-radius:5px;padding:7px;font-size:11px;';
  return input;
}
function vryxAddInvoiceLineEditorRow(line={}){
  const host=document.getElementById('invoiceLineEditorRows');if(!host)return;
  const row=document.createElement('div');row.dataset.invoiceItemId=String(line.invoice_item_id||'');
  row.style.cssText='display:grid;grid-template-columns:minmax(190px,2fr) 85px 115px 85px 105px 115px minmax(210px,1.6fr);gap:6px;align-items:center;';
  const desc=vryxLineInput(line.item_description||'','text','','Description from invoice');
  const qty=vryxLineInput(line.quantity??'','number','0.0001');
  const unit=vryxLineInput(line.unit_price??'','number','0.0001');
  const rate=vryxLineInput(line.vat_rate??'','number','0.01');
  const vat=vryxLineInput(line.vat_amount??'','number','0.01');
  const total=vryxLineInput(line.line_total??'','number','0.01');
  const gl=document.createElement('select');gl.style.cssText='box-sizing:border-box;width:100%;min-width:200px;background:#101214;color:#f7e8c0;border:1px solid #80601d;border-radius:5px;padding:7px;font-size:11px;';
  const choose=document.createElement('option');choose.value='';choose.textContent='Select approved expense GL';gl.append(choose);
  (vryxInvoiceLineEditorState?.accounts||[]).forEach(a=>{const o=document.createElement('option');o.value=String(a.account_code);o.textContent=String(a.account_code)+' — '+String(a.account_name);gl.append(o);});
  gl.value=String(line.gl_code||'');
  [desc,qty,unit,rate,vat,total,gl].forEach(el=>row.append(el));
  row._fields={desc,qty,unit,rate,vat,total,gl};
  [qty,unit,rate,vat,total].forEach(el=>el.addEventListener('input',vryxUpdateInvoiceLineEditorTotals));
  host.append(row);vryxUpdateInvoiceLineEditorTotals();
}
function vryxUpdateInvoiceLineEditorTotals(){
  const rows=[...document.querySelectorAll('#invoiceLineEditorRows>div')].filter(r=>r._fields);let net=0,vat=0,total=0;
  rows.forEach(r=>{const f=r._fields;const t=Number(f.total.value),v=Number(f.vat.value);if(Number.isFinite(t))total+=t;if(Number.isFinite(v))vat+=v;if(Number.isFinite(t)&&Number.isFinite(v))net+=t-v;});
  const inv=vryxInvoiceLineEditorState?.invoice||{};const expectedNet=Number(inv.subtotal||0),expectedVat=Number(inv.vat_amount||0),expectedTotal=Number(inv.total_amount||0);
  const ok=Math.abs(net-expectedNet)<=0.01&&Math.abs(vat-expectedVat)<=0.01&&Math.abs(total-expectedTotal)<=0.01;
  const el=document.getElementById('invoiceLineEditorTotals');if(el){el.textContent='Lines: '+rows.length+' | Net: AED '+vryxLineMoney(net)+' / '+vryxLineMoney(expectedNet)+' | VAT: AED '+vryxLineMoney(vat)+' / '+vryxLineMoney(expectedVat)+' | Total: AED '+vryxLineMoney(total)+' / '+vryxLineMoney(expectedTotal)+' | '+(ok?'HEADER RECONCILIATION PASSED':'NOT RECONCILED');el.style.borderColor=ok?'#218b4b':'#a33a32';el.style.color=ok?'#9af0b0':'#ffaaa3';}
}
function vryxRenderInvoiceLineEditor(data){
  vryxInvoiceLineEditorState=data;const host=document.getElementById('invoiceLineEditorRows');host.replaceChildren();
  const inv=data.invoice||{};document.getElementById('invoiceLineEditorInvoice').textContent='Invoice: '+(inv.invoice_id||'')+' | Supplier: '+(inv.supplier_name||'—')+' | Net: AED '+vryxLineMoney(inv.subtotal)+' | VAT: AED '+vryxLineMoney(inv.vat_amount)+' | Total: AED '+vryxLineMoney(inv.total_amount);
  const status=document.getElementById('invoiceLineEditorStatus');status.textContent=(data.items?.length||0)+' saved line item(s). '+(data.accounts?.length||0)+' active approved EXPENSE GL account(s) available.';
  const recovery=document.getElementById('invoiceLineEditorRecovery');recovery.replaceChildren();
  if(data.recovery_available){const b=document.createElement('button');b.type='button';b.className='detail-btn';b.textContent='RECOVER '+data.recovery_item_count+' SAVED OCR LINE(S)';b.addEventListener('click',async()=>{const ok=await requestActionAuthorization('financial_correction');if(!ok)return;b.disabled=true;try{const result=await api('/api/invoices/'+encodeURIComponent(inv.invoice_id)+'/line-items/recover',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});toast(result.message||'OCR lines recovered.');const fresh=await api('/api/invoices/'+encodeURIComponent(inv.invoice_id)+'/line-items');vryxRenderInvoiceLineEditor(fresh);}catch(e){toast('LINE RECOVERY BLOCKED: '+e.message);b.disabled=false;}});recovery.append(b);}
  else if(!data.items?.length){const note=document.createElement('div');note.className='file-meta';note.textContent='No saved OCR line items are available for recovery. Use the original invoice PDF and enter each actual invoice line below. Do not enter a single balancing line unless the source invoice itself contains only one line.';recovery.append(note);}
  const headings=document.createElement('div');headings.style.cssText='display:grid;grid-template-columns:minmax(190px,2fr) 85px 115px 85px 105px 115px minmax(210px,1.6fr);gap:6px;color:#ffdc70;font-size:10px;font-weight:800;';
  ['DESCRIPTION','QTY','UNIT PRICE EX VAT','VAT %','VAT AMOUNT','LINE TOTAL INC VAT','APPROVED EXPENSE GL'].forEach(t=>{const s=document.createElement('span');s.textContent=t;headings.append(s);});host.append(headings);
  if(data.items?.length)data.items.forEach(x=>vryxAddInvoiceLineEditorRow(x));else vryxAddInvoiceLineEditorRow({});
  vryxUpdateInvoiceLineEditorTotals();
}
async function openInvoiceLineEditor(item){
  const modal=document.getElementById('invoiceLineEditor');if(!modal)return;const id=item.invoice_id||item.id;if(!id){toast('Invoice ID is missing.');return;}
  modal.hidden=false;document.getElementById('invoiceLineEditorStatus').textContent='Loading saved invoice lines and approved expense GL accounts…';
  document.getElementById('invoiceLineEditorRows').replaceChildren();vryxInvoiceLineEditorState=null;
  try{const data=await api('/api/invoices/'+encodeURIComponent(id)+'/line-items');vryxRenderInvoiceLineEditor(data);}
  catch(e){document.getElementById('invoiceLineEditorStatus').textContent='Could not load editor: '+e.message;}
}
function closeInvoiceLineEditor(){const modal=document.getElementById('invoiceLineEditor');if(modal)modal.hidden=true;vryxInvoiceLineEditorState=null;}
document.getElementById('closeInvoiceLineEditor')?.addEventListener('click',closeInvoiceLineEditor);
document.getElementById('invoiceLineEditor')?.addEventListener('click',e=>{if(e.target.id==='invoiceLineEditor')closeInvoiceLineEditor();});
document.getElementById('addInvoiceEditorLine')?.addEventListener('click',()=>vryxAddInvoiceLineEditorRow({}));
document.getElementById('viewInvoiceEditorPdf')?.addEventListener('click',()=>{const id=vryxInvoiceLineEditorState?.invoice?.invoice_id;if(id)openDarkPdf('/api/invoices/'+encodeURIComponent(id)+'/file','Original Invoice PDF');});
document.getElementById('saveInvoiceEditorLines')?.addEventListener('click',async()=>{
  const state=vryxInvoiceLineEditorState;if(!state?.invoice?.invoice_id)return;
  const items=[...document.querySelectorAll('#invoiceLineEditorRows>div')].filter(r=>r._fields).map(r=>({invoice_item_id:r.dataset.invoiceItemId||null,description:r._fields.desc.value.trim(),quantity:r._fields.qty.value,unit_price:r._fields.unit.value,vat_rate:r._fields.rate.value,vat_amount:r._fields.vat.value,line_total:r._fields.total.value,gl_code:r._fields.gl.value}));
  if(!items.length){toast('Add at least one invoice line.');return;}
  const ok=await requestActionAuthorization('financial_correction');if(!ok)return;
  const save=document.getElementById('saveInvoiceEditorLines');save.disabled=true;save.textContent='SAVING…';
  try{const result=await api('/api/invoices/'+encodeURIComponent(state.invoice.invoice_id)+'/line-items',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({items})});toast(result.message||'Invoice lines and GL allocations saved.');closeInvoiceLineEditor();await loadRecentInvoices();}
  catch(e){toast('SAVE BLOCKED: '+e.message);save.disabled=false;save.textContent='SAVE LINES & GL ALLOCATIONS';}
});
'''

ACTION_MARK = "      if(item._registered && String(item.approval_status||'').toUpperCase()==='APPROVED'){"
ACTION = r'''      if(item._registered && String(item.approval_status||'').toUpperCase()==='APPROVED' && !invoiceIsPosted(item)){
        const editLines=document.createElement('button');editLines.type='button';editLines.className='recent-action-btn';
        editLines.textContent='LINE ITEMS / GL';editLines.title='Review invoice line items and assign approved expense GL accounts before JV posting';
        editLines.addEventListener('click',event=>{event.stopPropagation();openInvoiceLineEditor(item);});
        actions.append(editLines);
      }
'''


def backup(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(path.name + f".SEQ340-{stamp}.bak")
    shutil.copy2(path, target)
    return target


def main() -> int:
    if not APP.is_file() or not FRONTEND.is_file():
        print("ERROR: Run this patch from the ai-vryx-einvoice project root. Expected backend/ap_app.py and frontend/index.html.")
        return 2
    app_text = APP.read_text(encoding="utf-8")
    html_text = FRONTEND.read_text(encoding="utf-8")
    needs_app_import = "from backend.ap_invoice_lines import" not in app_text
    needs_app_routes = '@app.get("/api/invoices/<invoice_id>/line-items")' not in app_text
    if needs_app_import and IMPORT_MARK not in app_text:
        print("ERROR: Could not locate the expected backend import anchor. No files changed.")
        return 3
    if needs_app_routes and ROUTE_MARK not in app_text:
        print("ERROR: Could not locate the existing POST TO JV route. No files changed.")
        return 3
    if "SEQ340_INVOICE_LINES_EDITOR" not in html_text:
        if MODAL_MARK not in html_text or JS_MARK not in html_text or ACTION_MARK not in html_text:
            print("ERROR: Could not locate the expected dashboard anchors. No files changed.")
            return 4
    backups = []
    if needs_app_import or needs_app_routes:
        backups.append(backup(APP))
        if needs_app_import:
            app_text = app_text.replace(IMPORT_MARK, IMPORT_BLOCK, 1)
        if needs_app_routes:
            app_text = app_text.replace(ROUTE_MARK, ROUTES + ROUTE_MARK, 1)
        APP.write_text(app_text, encoding="utf-8")
    if "SEQ340_INVOICE_LINES_EDITOR" not in html_text:
        backups.append(backup(FRONTEND))
        html_text = html_text.replace(MODAL_MARK, MODAL + MODAL_MARK, 1)
        html_text = html_text.replace(JS_MARK, JS + "\n" + JS_MARK, 1)
        html_text = html_text.replace(ACTION_MARK, ACTION + ACTION_MARK, 1)
        FRONTEND.write_text(html_text, encoding="utf-8")
    print("SEQ340 patch applied.")
    print("Changed: backend/ap_app.py and frontend/index.html; backend/ap_invoice_lines.py is supplied separately in this package.")
    print("Backups:")
    for b in backups:
        print(" -", b.name)
    print("No SQL files, database schema, OCR pipeline, or ap_post_to_jv.py were changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
