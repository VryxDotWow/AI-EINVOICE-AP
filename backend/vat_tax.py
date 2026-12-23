"""Read-only VAT and tax-position reports for VRYX AP.

The source is posted AP journal data only. It reports Input VAT and explicitly
labels Output VAT as unavailable in this AP-only system. No DB writes occur.
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal
from io import BytesIO, StringIO
import csv
from flask import Blueprint, jsonify, request, send_file
from backend.ap_db import get_connection

vat_tax_bp=Blueprint("vat_tax",__name__)


def _period():
    raw_from=(request.args.get("date_from") or "").strip();raw_to=(request.args.get("date_to") or "").strip()
    try: df=date.fromisoformat(raw_from) if raw_from else None;dt=date.fromisoformat(raw_to) if raw_to else None
    except ValueError: raise ValueError("Invalid date range. Use YYYY-MM-DD.")
    if df and dt and df>dt:raise ValueError("Date From cannot be later than Date To.")
    if not df or not dt:raise ValueError("Both Date From and Date To are required.")
    return raw_from,raw_to,df,dt


def _report():
    rf,rt,df,dt=_period()
    with get_connection() as conn:
        rows=conn.execute("""SELECT h.journal_id,h.journal_number,h.posting_date,
            h.source_invoice_number AS invoice_number,h.supplier_name,h.currency,
            l.line_number,l.account_code,
            COALESCE(coa.account_name,l.account_name_snapshot) AS account_name,
            l.vat_code,l.vat_amount,l.debit,l.credit
            FROM public.AP_JOURNAL_HEADERS h
            JOIN public.AP_JOURNAL_LINES l ON l.journal_id=h.journal_id
            LEFT JOIN public.AP_GL_ACCOUNT_MASTER coa
              ON coa.account_code=l.account_code AND coa.company_code=1
            WHERE h.journal_status='POSTED' AND h.posting_date >= %s AND h.posting_date <= %s
            AND COALESCE(l.vat_amount,0) <> 0
            ORDER BY h.posting_date,h.journal_number,l.line_number""",(df,dt)).fetchall()
    items=[]
    for row in rows:
        x=dict(row)
        amount = Decimal(str(x.get("vat_amount") or "0"))
        # Transaction Details lists VAT-bearing journal lines only. A VAT code
        # alone does not make a zero-value line a VAT transaction.
        if amount == 0:
            continue
        x["vat_amount"]=str(amount);x["debit"]=str(x.get("debit") or 0);x["credit"]=str(x.get("credit") or 0)
        for k in ("posting_date",):
            if x.get(k) is not None:x[k]=x[k].isoformat()
        for k in ("journal_id",):
            if x.get(k) is not None:x[k]=str(x[k])
        items.append(x)
    total=sum((Decimal(x["vat_amount"]) for x in items),Decimal("0"))
    # AP-only report: display Output VAT as zero while clearly warning that
    # sales / Accounts Receivable VAT is outside this report's data scope.
    output_vat=Decimal("0.00")
    net_vat_position=total-output_vat
    by_code={}
    for x in items:
        code=x.get("vat_code") or "Unclassified"
        by_code[code]=by_code.get(code,Decimal("0"))+Decimal(x["vat_amount"])
    return {"date_from":rf,"date_to":rt,"scope":"POSTED ACCOUNTS PAYABLE ONLY",
        "input_vat":str(total),"output_vat":str(output_vat),"net_vat_position":str(net_vat_position),
        "output_vat_status":"Output VAT is shown as AED 0.00 because this report covers AP only; verify sales / Accounts Receivable VAT separately before relying on the complete VAT position.",
        "items":items,"by_vat_code":[{"vat_code":k,"vat_amount":str(v)} for k,v in sorted(by_code.items())],
        "record_count":len(items)}


@vat_tax_bp.get("/api/accounting/vat-tax/report")
def vat_tax_report():
    try:return jsonify(_report())
    except ValueError as e:return jsonify({"error":str(e)}),400
    except Exception:return jsonify({"error":"Could not calculate the AP VAT report. Check backend log."}),503


@vat_tax_bp.get("/api/accounting/vat-tax/export.csv")
def vat_tax_csv():
    try:
        r=_report();out=StringIO();w=csv.writer(out)
        w.writerow(["VRYX AP VAT Report",r["date_from"],r["date_to"]]);w.writerow(["Scope",r["scope"]]);w.writerow(["Input VAT",r["input_vat"]]);w.writerow(["Output VAT",r["output_vat"]]);w.writerow(["Net VAT Position (Input VAT - Output VAT)",r["net_vat_position"]]);w.writerow(["Note",r["output_vat_status"]]);w.writerow([])
        w.writerow(["Posting Date","JV","Invoice","Supplier","Line","GL Code","GL Description","VAT Code","VAT Amount","Currency"])
        for x in r["items"]:w.writerow([x.get("posting_date"),x.get("journal_number"),x.get("invoice_number"),x.get("supplier_name"),x.get("line_number"),x.get("account_code"),x.get("account_name"),x.get("vat_code"),x.get("vat_amount"),x.get("currency")])
        b=BytesIO(out.getvalue().encode("utf-8-sig"));return send_file(b,mimetype="text/csv; charset=utf-8",as_attachment=True,download_name=f"VRYX-AP-VAT-{r['date_from']}-to-{r['date_to']}.csv")
    except ValueError as e:return jsonify({"error":str(e)}),400
    except Exception:return jsonify({"error":"Could not export the AP VAT report."}),503
