from __future__ import annotations
import csv, io, logging
from pathlib import Path
from datetime import datetime, timezone
from uuid import UUID
from flask import Blueprint, jsonify, request, send_file, Response
from psycopg import sql
from backend.config import settings
from backend.db import get_connection
from backend.validation import safe_upload_name, validate_upload, sha256_bytes

bp = Blueprint("ap_intake_api", __name__)
log = logging.getLogger(__name__)
BUILD = "AP_INTAKE_API_INTEGRATED_20261125_01"

def paths(uid):
    u=str(UUID(str(uid)))
    return {"text":settings.DATA_DIR/"Extracted-Text"/f"{u}.txt",
            "header_csv":settings.DATA_DIR/"Extracted-CSV"/f"{u}_header.csv",
            "items_csv":settings.DATA_DIR/"Extracted-CSV"/f"{u}_items.csv"}

def pack(row):
    d=dict(row)
    for k,v in list(d.items()):
        if isinstance(v,UUID): d[k]=str(v)
        elif isinstance(v,datetime): d[k]=v.isoformat()
    x=d.pop("extraction_result",None) or {}
    d.pop("extracted_text",None)
    d["extracted_fields"]=x.get("fields",{}) if isinstance(x,dict) else {}
    d["extracted_items"]=x.get("items",[]) if isinstance(x,dict) else []
    return d

@bp.get("/api/system/build")
def build():
    return jsonify({"build":BUILD,"backend_file":str(Path(__file__).resolve()),"status":"running"})

@bp.get("/api/uploads")
def list_uploads():
    try:
        with get_connection() as c:
            rows=c.execute("""SELECT intake_id,batch_id,batch_uploaded_at,uploaded_at,
                original_filename,mime_type,file_size_bytes,processing_status,
                extraction_method,extraction_confidence,failure_reason,extraction_result
                FROM public.AP_UPLOAD_INTAKE_QUEUE
                WHERE upper(coalesce(processing_status,'')) NOT IN ('CLEARED','DELETED')
                ORDER BY coalesce(batch_uploaded_at,uploaded_at) DESC,uploaded_at DESC
                LIMIT %s""",(max(1,min(request.args.get("limit",100,type=int),250)),)).fetchall()
        r=jsonify({"items":[pack(x) for x in rows]})
        r.headers["Cache-Control"]="no-store"
        return r
    except Exception as e:
        log.exception("Queue read failed")
        return jsonify({"error":"Could not read upload intake queue","detail":str(e)}),503

@bp.post("/api/uploads")
@bp.post("/api/uploads/batch")
def upload_batch():
    fs=[f for f in request.files.getlist("files") if f and f.filename]
    if not fs: fs=[f for f in request.files.getlist("file") if f and f.filename]
    if not fs: return jsonify({"error":"Select at least one invoice file."}),400
    now=datetime.now(timezone.utc); batch="APB-"+now.strftime("%Y%m%d-%H%M%S-%fZ")
    accepted=[]; duplicates=[]; errors=[]
    for f in fs:
        name=safe_upload_name(f.filename); ok,msg=validate_upload(name,f.mimetype or "")
        if not ok: errors.append({"filename":name,"error":msg}); continue
        data=f.read()
        if not data: errors.append({"filename":name,"error":"Empty file"}); continue
        if len(data)>settings.MAX_UPLOAD_MB*1024*1024:
            errors.append({"filename":name,"error":f"Exceeds {settings.MAX_UPLOAD_MB} MB"}); continue
        digest=sha256_bytes(data); target=settings.UPLOAD_DIR/f"{digest[:12]}_{name}"
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists(): target.write_bytes(data)
        try:
            with get_connection() as c:
                old=c.execute("""SELECT intake_id,processing_status FROM public.AP_UPLOAD_INTAKE_QUEUE
                                 WHERE file_sha256=%s LIMIT 1""",(digest,)).fetchone()
                saved=c.execute("SELECT invoice_id FROM public.AP_INVOICE_SUMMARY WHERE file_sha256=%s LIMIT 1",(digest,)).fetchone()
                if old:
                    duplicates.append({"filename":name,"intake_id":str(old["intake_id"]),
                                       "processing_status":old["processing_status"],"is_duplicate_upload":True})
                    continue
                if saved:
                    duplicates.append({"filename":name,"processing_status":"ALREADY_REGISTERED","is_duplicate_upload":True})
                    continue
                row=c.execute("""INSERT INTO public.AP_UPLOAD_INTAKE_QUEUE
                    (original_filename,mime_type,file_size_bytes,file_sha256,local_storage_path,
                     batch_id,batch_uploaded_at,processing_status)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,'PENDING_AGENT')
                    RETURNING intake_id,processing_status,uploaded_at,batch_id,batch_uploaded_at""",
                    (name,f.mimetype or "application/octet-stream",len(data),digest,str(target),batch,now)).fetchone()
            accepted.append({"filename":name,"intake_id":str(row["intake_id"]),
                "processing_status":row["processing_status"],"uploaded_at":row["uploaded_at"].isoformat(),
                "batch_id":row["batch_id"],"batch_uploaded_at":row["batch_uploaded_at"].isoformat(),
                "is_duplicate_upload":False})
        except Exception as e:
            log.exception("Queue insert failed"); errors.append({"filename":name,"error":str(e)})
    if not accepted and not duplicates: return jsonify({"error":"No files accepted","errors":errors}),400
    return jsonify({"message":f"{len(accepted)} file(s) added to temporary queue",
        "batch":{"batch_id":batch,"batch_uploaded_at":now.isoformat(),"uploaded_count":len(accepted),
                 "duplicate_count":len(duplicates),"error_count":len(errors)},
        "uploads":accepted,"duplicates":duplicates,"errors":errors,"invoice_created":False}),202 if accepted else 200

@bp.post("/api/uploads/<uid>/clear")
def clear_upload(uid):
    staged=[]
    try:
        key=str(UUID(str(uid)))
        with get_connection() as c:
            row=c.execute("""SELECT intake_id,original_filename,processing_status,file_sha256,local_storage_path
                FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s FOR UPDATE""",(key,)).fetchone()
            if not row: return jsonify({"message":"Already removed","upload":{"intake_id":key,"already_deleted":True}})
            if str(row["processing_status"]).upper() in ("COMPLETED","APPROVED","REGISTERED"):
                return jsonify({"error":"Registered/approved invoice is protected"}),409
            if c.execute("SELECT 1 FROM public.AP_INVOICE_SUMMARY WHERE file_sha256=%s LIMIT 1",(row["file_sha256"],)).fetchone():
                return jsonify({"error":"Matching registered invoice is protected"}),409
            original=Path(row["local_storage_path"]).resolve()
            root=settings.UPLOAD_DIR.resolve()
            if root not in original.parents: return jsonify({"error":"Source path outside Uploaded-Doc"}),400
            candidates=[original,*paths(key).values()]
            approved=[root,(settings.DATA_DIR/"Extracted-Text").resolve(),(settings.DATA_DIR/"Extracted-CSV").resolve()]
            for p in candidates[1:]:
                rp=p.resolve()
                if not any(a==rp or a in rp.parents for a in approved[1:]):
                    return jsonify({"error":"Artifact path outside approved data folders"}),400
            for p in candidates:
                if p.exists():
                    q=p.with_name(p.name+".deletepending-"+key); p.replace(q); staged.append((p,q))
            fks=c.execute("""SELECT n.nspname child_schema,cl.relname child_table,
                ca.attname child_column,pa.attname parent_column,cardinality(fk.conkey) key_count
                FROM pg_constraint fk JOIN pg_class cl ON cl.oid=fk.conrelid
                JOIN pg_namespace n ON n.oid=cl.relnamespace JOIN pg_class par ON par.oid=fk.confrelid
                JOIN pg_namespace pn ON pn.oid=par.relnamespace
                JOIN LATERAL unnest(fk.conkey) WITH ORDINALITY ck(attnum,ord) ON true
                JOIN LATERAL unnest(fk.confkey) WITH ORDINALITY pk(attnum,ord) ON pk.ord=ck.ord
                JOIN pg_attribute ca ON ca.attrelid=cl.oid AND ca.attnum=ck.attnum
                JOIN pg_attribute pa ON pa.attrelid=par.oid AND pa.attnum=pk.attnum
                WHERE fk.contype='f' AND pn.nspname='public' AND par.relname='ap_upload_intake_queue'""").fetchall()
            for fk in fks:
                if int(fk["key_count"])!=1 or fk["parent_column"]!="intake_id":
                    raise RuntimeError("Unsupported FK child table; deletion stopped safely")
                c.execute(sql.SQL("DELETE FROM {} WHERE {}=%s").format(
                    sql.Identifier(fk["child_schema"],fk["child_table"]),
                    sql.Identifier(fk["child_column"])),(key,))
            c.execute("DELETE FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s",(key,))
        errors=[]
        for _,q in staged:
            try: q.unlink(missing_ok=True)
            except OSError as e: errors.append(str(e))
        if errors: return jsonify({"error":"DB row deleted; file cleanup failed","cleanup_errors":errors}),500
        return jsonify({"message":"Temporary upload, TXT, CSV and intake history removed",
            "upload":{"intake_id":key,"original_file_deleted":True,"txt_deleted":True,
                      "csv_deleted":True,"audit_history_deleted":True,"database_record_deleted":True}})
    except Exception as e:
        for p,q in reversed(staged):
            try:
                if q.exists() and not p.exists(): q.replace(p)
            except OSError: log.exception("Rollback restore failed")
        log.exception("Intake deletion failed")
        return jsonify({"error":"Could not remove upload","detail":str(e)}),503

@bp.get("/api/uploads/<uid>/file")
def original_file(uid):
    try:
        with get_connection() as c:
            r=c.execute("SELECT local_storage_path,mime_type FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s",(str(UUID(uid)),)).fetchone()
        if not r: return jsonify({"error":"Upload not found"}),404
        p=Path(r["local_storage_path"]).resolve()
        if settings.UPLOAD_DIR.resolve() not in p.parents or not p.is_file(): return jsonify({"error":"File missing"}),404
        return send_file(p,mimetype=r["mime_type"],as_attachment=False)
    except Exception as e: return jsonify({"error":str(e)}),400

@bp.get("/api/uploads/<uid>/artifact/<kind>")
def artifact(uid,kind):
    try:
        key={"text":"text","header-csv":"header_csv","items-csv":"items_csv"}.get(kind)
        if not key: return jsonify({"error":"Unknown artifact"}),404
        p=paths(uid)[key].resolve()
        root=(settings.DATA_DIR/("Extracted-Text" if key=="text" else "Extracted-CSV")).resolve()
        if root not in p.parents or not p.is_file(): return jsonify({"error":"Artifact not found"}),404
        return send_file(p,as_attachment=True)
    except Exception as e: return jsonify({"error":str(e)}),400

@bp.get("/api/batches/<batch>/csv/<kind>")
def batch_csv(batch,kind):
    if kind not in ("headers","items"): return jsonify({"error":"Invalid CSV type"}),404
    try:
        with get_connection() as c:
            rows=c.execute("""SELECT intake_id,original_filename,processing_status,extraction_method,extraction_result
                FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE batch_id=%s
                AND upper(coalesce(processing_status,'')) NOT IN ('CLEARED','DELETED') ORDER BY uploaded_at""",(batch,)).fetchall()
        if not rows: return jsonify({"error":"No batch records"}),404
        out=io.StringIO(newline="")
        if kind=="headers":
            cols=["batch_id","intake_id","original_filename","processing_status","supplier_name","supplier_trn","invoice_number","invoice_date","currency","net_amount","vat_amount","total_amount","extraction_method"]
            w=csv.DictWriter(out,fieldnames=cols); w.writeheader()
            for r in rows:
                x=r["extraction_result"] or {}; f=x.get("fields",{}) if isinstance(x,dict) else {}
                w.writerow({"batch_id":batch,"intake_id":r["intake_id"],"original_filename":r["original_filename"],
                    "processing_status":r["processing_status"],"supplier_name":f.get("supplier_name_candidate",""),
                    "supplier_trn":f.get("supplier_trn_candidate",""),"invoice_number":f.get("invoice_number_candidate",""),
                    "invoice_date":f.get("invoice_date_candidate",""),"currency":f.get("currency_candidate",""),
                    "net_amount":f.get("net_amount_candidate",""),"vat_amount":f.get("vat_amount_candidate",""),
                    "total_amount":f.get("total_amount_candidate",""),"extraction_method":r["extraction_method"] or ""})
            filename=batch+"_invoice_headers.csv"
        else:
            cols=["batch_id","intake_id","original_filename","line_number","description","quantity","unit_price_incl_vat","unit_price_excl_vat","line_net_amount","vat_rate_percent","vat_amount","line_total_incl_vat","raw_line"]
            w=csv.DictWriter(out,fieldnames=cols); w.writeheader()
            for r in rows:
                x=r["extraction_result"] or {}; items=x.get("items",[]) if isinstance(x,dict) else []
                for i,item in enumerate(items,1): w.writerow({"batch_id":batch,"intake_id":r["intake_id"],"original_filename":r["original_filename"],"line_number":i,**item})
            filename=batch+"_invoice_items.csv"
        return Response("\\ufeff"+out.getvalue(),mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition":f'attachment; filename="{filename}"'})
    except Exception as e:
        log.exception("Batch CSV export failed"); return jsonify({"error":str(e)}),503

@bp.post("/api/uploads/<uid>/approve")
def approve_not_yet_enabled(uid):
    return jsonify({"error":"Approval-to-register is not enabled yet. No permanent invoice was created."}),501

@bp.post("/api/uploads/<uid>/reject")
def reject_not_yet_enabled(uid):
    return jsonify({"error":"Reject workflow is not enabled yet."}),501
