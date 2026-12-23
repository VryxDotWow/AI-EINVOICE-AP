"""Read-only Journal Entry register and PDF endpoints for VRYX AP.

Reads posted AP_JOURNAL_HEADERS/AP_JOURNAL_LINES and their separate JE reference mapping.
JE references are allocated atomically during the original JV posting; report/PDF routes are read-only.
"""
from __future__ import annotations
from io import BytesIO
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from flask import Blueprint, jsonify, request, send_file
from backend.ap_db import get_connection

journal_entries_bp = Blueprint("journal_entries", __name__)


def _clean(rows):
    def cv(v):
        if isinstance(v, (date, datetime)): return v.isoformat()
        if isinstance(v, (Decimal, UUID)): return str(v)
        return v
    return [{k: cv(v) for k, v in dict(row).items()} for row in rows]


def _date_filter():
    raw_from=(request.args.get("date_from") or "").strip()
    raw_to=(request.args.get("date_to") or "").strip()
    try:
        dfrom=date.fromisoformat(raw_from) if raw_from else None
        dto=date.fromisoformat(raw_to) if raw_to else None
    except ValueError:
        raise ValueError("Invalid date range. Use YYYY-MM-DD.")
    if dfrom and dto and dfrom > dto: raise ValueError("Date From cannot be later than Date To.")
    return raw_from, raw_to, dfrom, dto


def _header(conn, journal_id):
    # JE numbering is derived independently from posted AP journals. This avoids
    # making the JE register depend on an optional mapping table/migration.
    rows=conn.execute("""
        WITH numbered AS (
            SELECT h.*,
                   'JE-' || TO_CHAR(h.posting_date, 'YYYY') || '-' ||
                   LPAD(ROW_NUMBER() OVER (
                       PARTITION BY EXTRACT(YEAR FROM h.posting_date)
                       ORDER BY h.posting_date, h.created_at, h.journal_id
                   )::TEXT, 6, '0') AS je_number
            FROM public.AP_JOURNAL_HEADERS h
            WHERE h.journal_status='POSTED'
        )
        SELECT h.journal_id,h.je_number,h.journal_number AS source_jv_number,h.posting_date,
            h.source_invoice_number AS invoice_number,h.supplier_name,h.currency,h.total_debit,h.total_credit,
            h.journal_status,h.posted_by,h.posted_at
        FROM numbered h
        WHERE h.journal_id=%s
    """,(journal_id,)).fetchall()
    return dict(rows[0]) if rows else None

def _lines(conn, journal_id):
    return [dict(x) for x in conn.execute("""SELECT line_number,account_code,
        account_name_snapshot AS account_name,line_description,debit,credit,vat_code,vat_amount
        FROM public.AP_JOURNAL_LINES WHERE journal_id=%s ORDER BY line_number""",(journal_id,)).fetchall()]


@journal_entries_bp.get("/api/accounting/entries")
def list_entries():
    try:
        rf,rt,df,dt=_date_filter()
        sql="""WITH numbered AS (
            SELECT h.*,
                   'JE-' || TO_CHAR(h.posting_date, 'YYYY') || '-' ||
                   LPAD(ROW_NUMBER() OVER (
                       PARTITION BY EXTRACT(YEAR FROM h.posting_date)
                       ORDER BY h.posting_date, h.created_at, h.journal_id
                   )::TEXT, 6, '0') AS je_number
            FROM public.AP_JOURNAL_HEADERS h
            WHERE h.journal_status='POSTED'
        )
        SELECT h.journal_id,h.je_number,h.journal_number AS source_jv_number,h.posting_date,
            h.source_invoice_number AS invoice_number,h.supplier_name,h.currency,h.total_debit,h.total_credit,
            h.journal_status,h.posted_by,h.posted_at
        FROM numbered h
        WHERE h.journal_status='POSTED'"""
        params=[]
        if df is not None: sql += " AND h.posting_date >= %s"; params.append(df)
        if dt is not None: sql += " AND h.posting_date <= %s"; params.append(dt)
        sql += " ORDER BY h.posting_date DESC,h.created_at DESC LIMIT 1000"
        with get_connection() as conn: rows=conn.execute(sql,tuple(params)).fetchall()
        return jsonify({"items":_clean(rows),"date_from":rf or None,"date_to":rt or None})
    except ValueError as e: return jsonify({"error":str(e)}),400
    except Exception:
        return jsonify({"error":"Could not load posted Journal Entries. Check the backend log."}),503

def _pdf_document(header, lines):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
    def s(v): return str(v if v is not None else "").encode("latin-1","replace").decode("latin-1")
    def money(v): return f"{float(v or 0):,.2f}"
    out=BytesIO(); doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=14*mm,rightMargin=14*mm,topMargin=13*mm,bottomMargin=16*mm)
    st=getSampleStyleSheet(); st.add(ParagraphStyle(name="JETitle",parent=st["Title"],fontSize=17,leading=20,alignment=TA_CENTER,textColor=colors.HexColor("#8A6717")))
    st.add(ParagraphStyle(name="JECell",parent=st["Normal"],fontSize=7,leading=9))
    story=[Paragraph("JOURNAL ENTRY",st["JETitle"]),Paragraph("ACCOUNTS PAYABLE | POSTED TRANSACTION",st["Normal"]),Spacer(1,7*mm)]
    meta=[["JE NUMBER","SOURCE JV REFERENCE","POSTING DATE","STATUS"],
          [s(header.get("je_number")),s(header.get("source_jv_number")),s(header.get("posting_date")),s(header.get("journal_status"))],
          ["SUPPLIER","SOURCE INVOICE","CURRENCY","DOCUMENT TYPE"],
          [s(header.get("supplier_name")),s(header.get("invoice_number")),s(header.get("currency") or "AED"),"JOURNAL ENTRY"]]
    t=Table(meta,colWidths=[44*mm,50*mm,44*mm,39*mm]);t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#F7F4EA")),("GRID",(0,0),(-1,-1),.4,colors.HexColor("#B99A4A")),("FONTNAME",(0,0),(-1,-1),"Helvetica"),("FONTSIZE",(0,0),(-1,-1),8),("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6)]));story += [t,Spacer(1,7*mm)]
    data=[["LINE","GL CODE","ACCOUNT","DESCRIPTION","DEBIT","CREDIT"]]
    for x in lines:data.append([s(x.get("line_number")),s(x.get("account_code")),Paragraph(s(x.get("account_name")),st["JECell"]),Paragraph(s(x.get("line_description")),st["JECell"]),money(x.get("debit")),money(x.get("credit"))])
    data.append(["","","","TOTAL",money(header.get("total_debit")),money(header.get("total_credit"))])
    t=Table(data,repeatRows=1,colWidths=[10*mm,22*mm,39*mm,57*mm,25*mm,25*mm]);t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#302918")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("GRID",(0,0),(-1,-1),.35,colors.grey),("ALIGN",(4,1),(-1,-1),"RIGHT"),("BACKGROUND",(0,-1),(-1,-1),colors.HexColor("#F7F4EA")),("FONTNAME",(0,-1),(-1,-1),"Helvetica-Bold"),("VALIGN",(0,0),(-1,-1),"MIDDLE"),("FONTSIZE",(0,0),(-1,-1),7),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]));story += [t,Spacer(1,5*mm)]
    # VAT is already represented in the accounting lines above. Do not repeat
    # the same VAT amounts in a separate redundant VAT DETAILS table.
    story += [Paragraph("Posted by: "+s(header.get("posted_by") or "—")+" | Posted at: "+s(header.get("posted_at") or "—"),st["Normal"]),Spacer(1,12*mm)]
    sig=Table([["Prepared By: ________________________","Reviewed / Approved By: ________________________"]],colWidths=[88*mm,88*mm]);sig.setStyle(TableStyle([("FONTSIZE",(0,0),(-1,-1),8)]));story += [sig,Spacer(1,6*mm),Paragraph("Read-only document of an existing posted AP journal. No accounting records are created or changed.",st["Italic"])]
    def footer(canvas,document):
        canvas.saveState();canvas.setFont("Helvetica",7);canvas.setFillColor(colors.grey);canvas.drawString(14*mm,9*mm,"VRYX Accounts Payable | Journal Entry");canvas.drawRightString(A4[0]-14*mm,9*mm,f"Page {document.page}");canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer);out.seek(0);return out


@journal_entries_bp.get("/api/accounting/entries/<journal_id>/pdf")
def entry_pdf(journal_id):
    try:
        with get_connection() as conn: h=_header(conn,journal_id); lines=_lines(conn,journal_id) if h else []
        if not h:return jsonify({"error":"Posted Journal Entry was not found."}),404
        if not lines:return jsonify({"error":"No journal lines were found."}),404
        pdf=_pdf_document(h,lines); name=(h.get("je_number") or "JE-Entry").replace("/","-")+".pdf"
        return send_file(pdf,mimetype="application/pdf",as_attachment=False,download_name=name,max_age=0)
    except Exception:return jsonify({"error":"Could not generate Journal Entry PDF. Check backend log."}),500


@journal_entries_bp.post("/api/accounting/entries/pdf-batch")
def batch_entry_pdf():
    body=request.get_json(silent=True) or {}; ids=body.get("journal_ids")
    if not isinstance(ids,list) or not ids:return jsonify({"error":"Select at least one posted Journal Entry."}),400
    if len(ids)>100:return jsonify({"error":"Select no more than 100 entries per PDF."}),400
    try:
        from reportlab.platypus import PageBreak
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.enums import TA_CENTER
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        # Build each document's content in order, separated by page breaks.
        out=BytesIO();doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=14*mm,rightMargin=14*mm,topMargin=13*mm,bottomMargin=16*mm)
        styles=getSampleStyleSheet();styles.add(ParagraphStyle(name="BatchTitle",parent=styles["Title"],fontSize=16,alignment=TA_CENTER,textColor=colors.HexColor("#8A6717")))
        styles.add(ParagraphStyle(name="BatchCell",parent=styles["Normal"],fontSize=7,leading=9))
        story=[]
        with get_connection() as conn:
            docs=[]
            for jid in ids:
                h=_header(conn,jid)
                if not h:continue
                ls=_lines(conn,jid)
                if ls:docs.append((h,ls))
        if not docs:return jsonify({"error":"No selected posted Journal Entries were found."}),404
        for idx,(h,ls) in enumerate(docs):
            if idx:story.append(PageBreak())
            story += [Paragraph("JOURNAL ENTRY",styles["BatchTitle"]),Paragraph(f"JE Number: {h.get('je_number','')} | Source JV: {h.get('source_jv_number','')} | Date: {h.get('posting_date','')} | Invoice: {h.get('invoice_number','')}",styles["Normal"]),Paragraph(f"Supplier: {h.get('supplier_name','')} | Currency: {h.get('currency') or 'AED'}",styles["Normal"]),Spacer(1,6*mm)]
            data=[["LINE","GL CODE","ACCOUNT","DESCRIPTION","DEBIT","CREDIT"]]
            for x in ls:data.append([str(x.get("line_number") or ""),str(x.get("account_code") or ""),Paragraph(str(x.get("account_name") or ""),styles["BatchCell"]),Paragraph(str(x.get("line_description") or ""),styles["BatchCell"]),f"{float(x.get('debit') or 0):,.2f}",f"{float(x.get('credit') or 0):,.2f}"])
            data.append(["","","","TOTAL",f"{float(h.get('total_debit') or 0):,.2f}",f"{float(h.get('total_credit') or 0):,.2f}"])
            t=Table(data,repeatRows=1,colWidths=[10*mm,22*mm,39*mm,57*mm,25*mm,25*mm]);t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#302918")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),.35,colors.grey),("ALIGN",(4,1),(-1,-1),"RIGHT"),("FONTSIZE",(0,0),(-1,-1),7),("VALIGN",(0,0),(-1,-1),"MIDDLE")]));story += [t,Spacer(1,7*mm),Paragraph("Posted by: "+str(h.get("posted_by") or "—")+" | Prepared / Reviewed signatures: ______________________________",styles["Normal"])]
        doc.build(story);out.seek(0)
        return send_file(out,mimetype="application/pdf",as_attachment=True,download_name="VRYX-Consolidated-JE-Entries.pdf",max_age=0)
    except Exception:return jsonify({"error":"Could not generate consolidated Journal Entry PDF. Check backend log."}),500
