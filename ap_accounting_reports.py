from __future__ import annotations


def trial_balance():
    from backend.ap_db import get_connection
    with get_connection() as conn:
        rows=conn.execute("""SELECT * FROM public.V_AP_TRIAL_BALANCE ORDER BY account_code""").fetchall()
        totals=conn.execute("""SELECT COALESCE(SUM(total_debit),0) AS debit,
                                      COALESCE(SUM(total_credit),0) AS credit
                               FROM public.V_AP_TRIAL_BALANCE""").fetchone()
    return {"items":[dict(r) for r in rows],"total_debit":str(totals["debit"]),
            "total_credit":str(totals["credit"]),"balanced":totals["debit"]==totals["credit"]}


def general_ledger(account_code: str | None=None, date_from: str | None=None, date_to: str | None=None):
    from backend.ap_db import get_connection
    clauses=["1=1"]; params=[]
    if account_code:
        clauses.append("account_code=%s");params.append(account_code)
    if date_from:
        clauses.append("posting_date >= %s");params.append(date_from)
    if date_to:
        clauses.append("posting_date <= %s");params.append(date_to)
    with get_connection() as conn:
        rows=conn.execute("SELECT * FROM public.V_AP_GENERAL_LEDGER WHERE "+" AND ".join(clauses)+
                          " ORDER BY posting_date,journal_number,line_number",tuple(params)).fetchall()
    return {"items":[dict(r) for r in rows]}


def financial_statements():
    from backend.ap_db import get_connection
    with get_connection() as conn:
        rows=conn.execute("""SELECT financial_statement,statement_section,account_type,
                                    SUM(balance) AS balance
                             FROM public.V_AP_FINANCIAL_STATEMENT_SUMMARY
                             GROUP BY financial_statement,statement_section,account_type
                             ORDER BY financial_statement,statement_section,account_type""").fetchall()
    return {"items":[dict(r) for r in rows],
            "scope_note":"AP-scope financial summary only. Full company Balance Sheet and Income Statement require complete company GL, opening balances, AR and period-close entries."}


def posted_input_vat(date_from: str | None=None,date_to: str | None=None):
    from backend.ap_db import get_connection
    clauses=["1=1"];params=[]
    if date_from: clauses.append("posting_date >= %s");params.append(date_from)
    if date_to: clauses.append("posting_date <= %s");params.append(date_to)
    with get_connection() as conn:
        rows=conn.execute("SELECT * FROM public.V_AP_INPUT_VAT_POSTED WHERE "+" AND ".join(clauses)+
                          " ORDER BY posting_date,journal_number,invoice_number",tuple(params)).fetchall()
    return {"items":[dict(r) for r in rows]}
