from __future__ import annotations

from pathlib import Path
from threading import RLock
from typing import Any
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from backend.ap_config import PROJECT_ROOT

ROOT=PROJECT_ROOT / "Accounting_Reports"
LOCK=RLock()
GOLD="D6B15E"
BLACK="171717"


def _write(name: str, title: str, headers: list[str], rows: list[list[Any]]) -> str:
    ROOT.mkdir(parents=True,exist_ok=True)
    wb=Workbook();ws=wb.active;ws.title=title[:31]
    ws.append(headers)
    for row in rows:ws.append(row)
    ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions
    for c in ws[1]:
        c.font=Font(bold=True,color=GOLD);c.fill=PatternFill("solid",fgColor=BLACK)
        c.alignment=Alignment(wrap_text=True,vertical="center")
    ws.row_dimensions[1].height=30
    for col in ws.columns:
        vals=[len(str(c.value or "")) for c in col]
        ws.column_dimensions[get_column_letter(col[0].column)].width=min(max(max(vals,default=10)+2,12),42)
    path=ROOT/name
    tmp=path.with_suffix(".tmp.xlsx")
    wb.save(tmp);tmp.replace(path)
    return str(path)


def refresh_accounting_report_workbooks() -> dict[str,str]:
    from backend.ap_db import get_connection
    with LOCK:
        with get_connection() as conn:
            gl=conn.execute("""SELECT posting_date,journal_number,invoice_number,supplier_name,source_currency,
                                      exchange_rate,exchange_rate_date,source_total_amount,
                                      account_code,gl_description,line_description,debit,credit,vat_code,vat_amount
                               FROM public.V_AP_GENERAL_LEDGER
                               ORDER BY posting_date,journal_number,line_number""").fetchall()
            tb=conn.execute("""SELECT account_code,account_name,account_type,normal_balance,
                                      financial_statement,statement_section,total_debit,total_credit,balance
                               FROM public.V_AP_TRIAL_BALANCE ORDER BY account_code""").fetchall()
            vat=conn.execute("""SELECT posting_date,journal_number,invoice_id,invoice_number,supplier_name,
                                       account_code,gl_description,vat_code,vat_amount,input_vat_debit
                                FROM public.V_AP_INPUT_VAT_POSTED
                                ORDER BY posting_date,journal_number,invoice_number""").fetchall()
            fs=conn.execute("""SELECT financial_statement,statement_section,account_type,balance
                               FROM public.V_AP_FINANCIAL_STATEMENT_SUMMARY
                               ORDER BY financial_statement,statement_section,account_type""").fetchall()
        return {
            "general_ledger":_write("General_Ledger.xlsx","General Ledger",
                ["Posting Date","Journal No.","Invoice No.","Supplier","Source Currency","FX Rate",
                 "FX Rate Date","Source Invoice Total","GL Code","GL Description","Narration",
                 "Debit (AED)","Credit (AED)","VAT Code","VAT Amount (AED)"],
                [[r["posting_date"],r["journal_number"],r["invoice_number"],r["supplier_name"],
                  r["source_currency"],float(r["exchange_rate"] or 1),r["exchange_rate_date"],
                  float(r["source_total_amount"] or 0),r["account_code"],r["gl_description"],
                  r["line_description"],float(r["debit"] or 0),float(r["credit"] or 0),
                  r["vat_code"],float(r["vat_amount"] or 0)] for r in gl]),
            "trial_balance":_write("Trial_Balance.xlsx","Trial Balance",
                ["GL Code","GL Description","Account Type","Normal Balance","Financial Statement",
                 "Statement Section","Total Debit (AED)","Total Credit (AED)","Balance (AED)"],
                [[r["account_code"],r["account_name"],r["account_type"],r["normal_balance"],
                  r["financial_statement"],r["statement_section"],float(r["total_debit"] or 0),
                  float(r["total_credit"] or 0),float(r["balance"] or 0)] for r in tb]),
            "input_vat":_write("Input_VAT_Register.xlsx","Input VAT",
                ["Posting Date","Journal No.","Invoice ID","Invoice No.","Supplier","GL Code",
                 "GL Description","VAT Code","Input VAT (AED)","Debit (AED)"],
                [[r["posting_date"],r["journal_number"],str(r["invoice_id"]),r["invoice_number"],
                  r["supplier_name"],r["account_code"],r["gl_description"],r["vat_code"],
                  float(r["vat_amount"] or 0),float(r["input_vat_debit"] or 0)] for r in vat]),
            "financial_statements":_write("AP_Financial_Statement_Summary.xlsx","AP FS Summary",
                ["Statement","Section","Account Type","Balance (AED)"],
                [[r["financial_statement"],r["statement_section"],r["account_type"],float(r["balance"] or 0)] for r in fs]),
        }
