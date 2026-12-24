from __future__ import annotations
import json
import os
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID
from backend.ap_db import get_connection
from backend.ap_excel_register import mark_pending_again


def undo_approval(invoice_id: str, reason: str, actor: str = 'Administrator'):
    """Return an approved, unposted invoice to the pending intake queue.

    Resolve the original intake by its approval audit reference first, then by
    the exact SHA-256 fingerprint. The operation is allowed only when exactly
    one matching intake row can be proven.
    """
    invoice_uuid = UUID(str(invoice_id))
    reason = str(reason or '').strip()
    if len(reason) < 5:
        raise ValueError('Enter a correction reason of at least 5 characters.')

    intake_id = None
    with get_connection() as conn:
        row = conn.execute(
            """SELECT invoice_id,supplier_name,invoice_number,invoice_date,total_amount,vat_amount,
                      subtotal,processing_status,is_posted,posting_reference,approval_status,
                      deleted_flag,file_sha256
               FROM public.AP_INVOICE_SUMMARY
               WHERE invoice_id=%s
               FOR UPDATE""",
            (invoice_uuid,)
        ).fetchone()

        if not row:
            raise ValueError('Invoice not found.')
        if row.get('is_posted') or row.get('posting_reference'):
            raise ValueError('This invoice has a posting reference. Use Reverse Posting; it cannot be undone as an unposted approval.')
        if row.get('approval_status') != 'APPROVED' or row.get('deleted_flag') == 'X':
            raise ValueError('This invoice is not in an active approved state.')

        # Collect only exact, verifiable intake references.
        candidate_ids = set()
        audit_rows = conn.execute(
            """SELECT event_details->>'intake_id' AS intake_id
               FROM public.AP_INVOICE_AUDIT_LOG
               WHERE invoice_id=%s
                 AND event_type='INVOICE_APPROVED_AND_SAVED'
                 AND COALESCE(event_details->>'intake_id','') <> ''
               ORDER BY created_at DESC""",
            (invoice_uuid,)
        ).fetchall()
        for audit_row in audit_rows:
            raw_id = audit_row.get('intake_id')
            if not raw_id:
                continue
            try:
                parsed_id = UUID(str(raw_id))
            except (TypeError, ValueError):
                continue
            linked = conn.execute(
                """SELECT intake_id
                   FROM public.AP_UPLOAD_INTAKE_QUEUE
                   WHERE intake_id=%s
                     AND file_sha256=%s
                   LIMIT 1""",
                (parsed_id, row.get('file_sha256'))
            ).fetchone()
            if linked:
                candidate_ids.add(str(linked['intake_id']))

        # Legacy invoices may have no intake_id in their approval audit JSON.
        # Match the unique source fingerprint, never supplier/name/amount alone.
        if not candidate_ids and row.get('file_sha256'):
            hash_matches = conn.execute(
                """SELECT intake_id
                   FROM public.AP_UPLOAD_INTAKE_QUEUE
                   WHERE file_sha256=%s
                   ORDER BY uploaded_at DESC
                   LIMIT 2""",
                (row['file_sha256'],)
            ).fetchall()
            for match in hash_matches:
                candidate_ids.add(str(match['intake_id']))

        if len(candidate_ids) != 1:
            if not candidate_ids:
                raise ValueError(
                    'Undo Approval stopped safely: no original upload matches this invoice audit reference or exact file fingerprint.'
                )
            raise ValueError(
                'Undo Approval stopped safely: multiple original uploads match this invoice. No records were changed.'
            )

        intake_id = next(iter(candidate_ids))
        intake = conn.execute(
            """SELECT intake_id,processing_status
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE intake_id=%s
                 AND file_sha256=%s
               FOR UPDATE""",
            (UUID(intake_id), row.get('file_sha256'))
        ).fetchone()
        if not intake:
            raise ValueError('The matched original upload is no longer available. No records were changed.')

        snapshot = {
            k: (str(v) if isinstance(v, Decimal) else
                (v.isoformat() if hasattr(v, 'isoformat') else v))
            for k, v in dict(row).items()
        }
        now = datetime.now(timezone.utc)

        # Put the original upload back into the existing pending-review workflow.
        queue_update = conn.execute(
            """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
               SET processing_status='PENDING_REVIEW',
                   failure_reason=NULL,
                   updated_at=NOW()
               WHERE intake_id=%s
                 AND file_sha256=%s
               RETURNING intake_id""",
            (UUID(intake_id), row.get('file_sha256'))
        ).fetchone()
        if not queue_update:
            raise RuntimeError('The original upload could not be returned to Pending Review.')

        # Hide the approved register row so the pending intake appears once,
        # rather than showing both a registered invoice and a pending upload.
        conn.execute(
            """UPDATE public.AP_INVOICE_SUMMARY
               SET deleted_flag='X',
                   approval_status='REVERSED',
                   reversed_at=%s,
                   reversal_reason=%s,
                   pending=TRUE,
                   posted=FALSE,
                   is_posted=FALSE,
                   is_verified=FALSE,
                   is_processed=FALSE,
                   updated_at=NOW()
               WHERE invoice_id=%s
                 AND approval_status='APPROVED'
                 AND COALESCE(is_posted,FALSE)=FALSE
                 AND COALESCE(posting_reference,'')=''""",
            (now, reason, invoice_uuid)
        )

        details = {
            'intake_id': str(intake_id),
            'reason': reason,
            'actor': actor,
            'reversed_at': now.isoformat(),
            'match_method': 'APPROVAL_AUDIT_AND_SHA256' if audit_rows else 'EXACT_SHA256',
            'invoice_snapshot': snapshot,
        }
        conn.execute(
            """INSERT INTO public.AP_INVOICE_AUDIT_LOG
               (invoice_id,event_type,event_status,event_details)
               VALUES(%s,'APPROVAL_REVERSED','SUCCESS',%s::jsonb)""",
            (invoice_uuid, json.dumps(details))
        )
        conn.execute(
            """INSERT INTO public.AP_SYSTEM_AUDIT_LOG
               (event_type,event_status,actor,event_details)
               VALUES('APPROVAL_REVERSED','SUCCESS',%s,%s::jsonb)""",
            (actor, json.dumps({
                'invoice_id': str(invoice_uuid),
                'intake_id': str(intake_id),
                'reason': reason,
                'invoice_number': row.get('invoice_number'),
                'supplier_name': row.get('supplier_name'),
            }))
        )

    result = {
        'invoice_id': str(invoice_uuid),
        'intake_id': str(intake_id),
        'approval_status': 'REVERSED',
        'processing_status': 'PENDING_REVIEW',
    }
    try:
        mark_pending_again(str(intake_id))
    except Exception as exc:
        result['excel_sync_warning'] = str(exc)
    return result

def analyze_financial_impact(invoice_id: str, reason: str, actor: str = 'Administrator'):
    invoice_uuid=UUID(str(invoice_id)); reason=str(reason or '').strip()
    if len(reason)<5: raise ValueError('Enter a correction reason of at least 5 characters.')
    with get_connection() as conn:
        row=conn.execute("""SELECT invoice_id,supplier_name,invoice_number,invoice_date,transaction_date,
                            subtotal,vat_amount,total_amount,currency,is_posted,posting_reference,
                            posted_at,approval_status,report,cashflow,retained_earnings
                     FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s""",(invoice_uuid,)).fetchone()
        if not row: raise ValueError('Invoice not found.')
        items=conn.execute("""SELECT item_description,quantity,unit_price,vat_rate,vat_amount,line_total,
                                  gl_code,gl_description,gl_approval_status
                           FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s ORDER BY created_at""",(invoice_uuid,)).fetchall()
        audit=conn.execute("""SELECT event_type,event_status,event_details,created_at
                              FROM public.AP_INVOICE_AUDIT_LOG WHERE invoice_id=%s ORDER BY created_at""",(invoice_uuid,)).fetchall()
        snap={k:(str(v) if isinstance(v,Decimal) else (v.isoformat() if hasattr(v,'isoformat') else v)) for k,v in dict(row).items()}
        is_posted=bool(row.get('is_posted') or row.get('posting_reference'))
        analysis={
            'invoice_id':str(invoice_uuid),'invoice_number':row.get('invoice_number'),
            'supplier_name':row.get('supplier_name'),'reason':reason,
            'posting_confirmed':is_posted,'posting_reference':row.get('posting_reference'),
            'reporting_period':str(row.get('transaction_date') or row.get('invoice_date') or ''),
            'amounts':{'net':str(row.get('subtotal') or 0),'vat':str(row.get('vat_amount') or 0),'gross':str(row.get('total_amount') or 0),'currency':row.get('currency') or 'AED'},
            'possible_impacts':['Accounts Payable','Input VAT','Expense / Purchase','Trial Balance','Profit & Loss','Balance Sheet','Cash Flow Statement'],
            'gl_assignment_present':all(bool(x.get('gl_code')) for x in items) if items else False,
            'historical_statement_warning':'Do not overwrite an issued or closed-period statement; assess a prior-period adjustment under the applicable accounting policy.',
            'execution_status':'ANALYSIS_ONLY_NO_LEDGER_POSTING_ENGINE',
            'llm_status':'NOT_CONFIGURED_IN_THIS_BUILD',
        }
        llm_base=os.getenv('VRYX_LLM_BASE_URL','').strip()
        llm_key=os.getenv('VRYX_LLM_API_KEY','').strip()
        llm_model=os.getenv('VRYX_LLM_MODEL','').strip()
        if llm_base and llm_key and llm_model:
            try:
                payload={'model':llm_model,'temperature':0.1,'messages':[
                    {'role':'system','content':'You are an AP accounting control assistant. Analyze only the supplied invoice evidence. Do not invent account codes, VAT treatment, ledger entries, or claim a posting occurred. Return concise JSON with findings, affected_reports, required_human_checks, and safe_next_step.'},
                    {'role':'user','content':json.dumps({'invoice':analysis,'line_items':[dict(x) for x in items]},default=str)}]}
                req=urllib.request.Request(llm_base.rstrip('/')+'/chat/completions',data=json.dumps(payload).encode('utf-8'),
                    headers={'Authorization':'Bearer '+llm_key,'Content-Type':'application/json'},method='POST')
                with urllib.request.urlopen(req,timeout=25) as response:
                    llm_data=json.loads(response.read().decode('utf-8'))
                content=llm_data.get('choices',[{}])[0].get('message',{}).get('content','')
                analysis['llm_recommendation']=content[:12000]
                analysis['llm_status']='COMPLETED'
            except Exception as llm_exc:
                analysis['llm_status']='FAILED_RULE_BASED_FALLBACK'
                analysis['llm_error']=type(llm_exc).__name__
        cur=conn.execute("""INSERT INTO public.AP_REVERSAL_CASES(invoice_id,invoice_snapshot,reason,case_status,analysis,analysis_source,created_by)
                            VALUES(%s,%s::jsonb,%s,'ANALYZED',%s::jsonb,%s,%s) RETURNING reversal_case_id""",
                         (invoice_uuid,json.dumps(snap),reason,json.dumps(analysis),('LLM:'+llm_model if analysis.get('llm_status')=='COMPLETED' else 'RULE_BASED'),actor)).fetchone()
        conn.execute("""INSERT INTO public.AP_INVOICE_AUDIT_LOG(invoice_id,event_type,event_status,event_details)
                        VALUES(%s,'REVERSAL_IMPACT_ANALYZED','SUCCESS',%s::jsonb)""",
                     (invoice_uuid,json.dumps({'reversal_case_id':str(cur['reversal_case_id']),'reason':reason,'analysis':analysis,'actor':actor})))
    analysis['reversal_case_id']=str(cur['reversal_case_id'])
    return analysis
