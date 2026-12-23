"""VRYX AP payment-term parsing and invoice/early-payment discount calculations.
Uses Decimal and never mutates invoice header amounts.
"""
from __future__ import annotations
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import re

CENT = Decimal('0.01')
def money(v): return Decimal(str(v or 0)).quantize(CENT, rounding=ROUND_HALF_UP)
def _date(v):
    if isinstance(v, date): return v
    return date.fromisoformat(str(v)[:10])
def parse_payment_terms(text):
    s=(text or '').strip().upper()
    if not s: return {'recognized':False}
    m=re.search(r'(\d+(?:\.\d+)?)\s*/\s*(\d+)\s*,?\s*NET\s*(\d+)',s)
    if m: return {'recognized':True,'discount_rate':Decimal(m.group(1)),'discount_days':int(m.group(2)),'net_days':int(m.group(3)),'payment_terms_type':'STANDARD'}
    m=re.search(r'(\d+(?:\.\d+)?)\s*/\s*(\d+)',s)
    if m: return {'recognized':True,'discount_rate':Decimal(m.group(1)),'discount_days':int(m.group(2)),'net_days':int(m.group(2)),'payment_terms_type':'STANDARD'}
    m=re.search(r'NET\s*(\d+)',s)
    if m: return {'recognized':True,'discount_rate':None,'discount_days':None,'net_days':int(m.group(1)),'payment_terms_type':'STANDARD'}
    if any(x in s for x in ('DUE ON RECEIPT','CASH','COD','CASH ON DELIVERY')):
        return {'recognized':True,'discount_rate':None,'discount_days':0,'net_days':0,'payment_terms_type':'STANDARD'}
    m=re.fullmatch(r'(\d+)\s*DAYS?',s)
    if m: return {'recognized':True,'discount_rate':None,'discount_days':None,'net_days':int(m.group(1)),'payment_terms_type':'CUSTOM'}
    return {'recognized':False}
def find_payment_terms(text):
    if not text: return None
    for line in str(text).splitlines():
        if re.search(r'NET\s*\d+|\d+\s*/\s*\d+|DUE ON RECEIPT|CASH ON DELIVERY|\bCOD\b',line,re.I):
            return line.strip()[:160]
    return None
def calculate_discount(taxable_amount, vat_amount=0, terms='', start_date=None):
    parsed=parse_payment_terms(terms)
    if not parsed['recognized']: raise ValueError('Payment terms were not recognized.')
    base=money(taxable_amount); vat=money(vat_amount)
    start=_date(start_date or date.today())
    rate=parsed.get('discount_rate')
    d_amt=money(base*rate/Decimal('100')) if rate is not None else Decimal('0.00')
    due=start+timedelta(days=parsed['net_days'])
    expiry=start+timedelta(days=parsed['discount_days']) if parsed.get('discount_days') is not None else None
    return {**parsed,'discount_expiry_date':expiry.isoformat() if expiry else None,'final_due_date':due.isoformat(),'discount_amount':str(d_amt),'discount_vat_adjustment':'0.00','potential_net_settlement':str(money(base+vat-d_amt)),'discount_status':'AVAILABLE' if d_amt else 'NOT_OFFERED'}
def calculate_invoice_discount(taxable_base, discount_type, discount_value):
    base=money(taxable_base); typ=(discount_type or 'NONE').upper(); val=Decimal(str(discount_value or 0))
    if base < 0 or val < 0: raise ValueError('Amounts and discount cannot be negative.')
    if typ=='PERCENTAGE':
        if val>100: raise ValueError('Percentage discount cannot exceed 100%.')
        amount=money(base*val/Decimal('100'))
    elif typ=='FIXED': amount=money(val)
    elif typ in ('NONE',''): amount=Decimal('0.00')
    else: raise ValueError('Discount type must be PERCENTAGE, FIXED or NONE.')
    if amount>base: raise ValueError('Discount cannot exceed taxable amount.')
    return {'discount_amount':str(amount),'discounted_taxable_amount':str(money(base-amount))}
def calculate_early_discount(original_taxable_base, invoice_discount_amount, discount_type, discount_value):
    eligible=money(money(original_taxable_base)-money(invoice_discount_amount))
    return calculate_invoice_discount(eligible,discount_type,discount_value)
