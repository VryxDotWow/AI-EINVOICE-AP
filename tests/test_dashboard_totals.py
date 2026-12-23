from decimal import Decimal

def summarize(rows):
    result={"pending":[0,Decimal("0"),Decimal("0"),Decimal("0")],
            "approved":[0,Decimal("0"),Decimal("0"),Decimal("0")]}
    for row in rows:
        net, vat, total, approved, duplicate, rejected = row
        if duplicate or rejected or net is None:
            continue
        net,vat,total=map(Decimal,map(str,(net,vat,total)))
        if min(net,vat,total)<0 or abs(net+vat-total)>Decimal("0.01"):
            continue
        bucket=result["approved" if approved else "pending"]
        bucket[0]+=1
        bucket[1]+=abs(net); bucket[2]+=abs(vat); bucket[3]+=abs(total)
    return result

def test_user_screenshot_totals_exclude_invalid_lulu_record():
    rows=[
      ("46.57","2.33","48.90",False,False,False),
      (None,"57.00","9.75",False,False,False),
      ("16.90","0.85","17.75",False,False,False),
    ]
    r=summarize(rows)
    assert r["pending"]==[2,Decimal("63.47"),Decimal("3.18"),Decimal("66.65")]
    assert r["approved"]==[0,Decimal("0"),Decimal("0"),Decimal("0")]

def test_approved_is_separate_from_pending():
    r=summarize([("10","0.5","10.5",True,False,False)])
    assert r["approved"][0]==1 and r["pending"][0]==0

def test_duplicates_and_rejected_are_excluded():
    r=summarize([
      ("10","0.5","10.5",False,True,False),
      ("10","0.5","10.5",False,False,True),
    ])
    assert r["pending"][0]==0

def test_mismatch_is_excluded():
    r=summarize([("0","57","9.75",False,False,False)])
    assert r["pending"][0]==0
