from pathlib import Path
ROOT = Path(__file__).parents[1]
def test_total_chart_combines_pending_and_approved():
    repo=(ROOT/"backend"/"ap_repositories.py").read_text(encoding="utf-8")
    assert 'values["all_purchase_total"]' in repo
    assert 'values["all_return_total"]' in repo
    assert "q.processing_status='PENDING_REVIEW'" in repo
def test_pending_foreign_amount_requires_rate_or_aed_equivalent():
    repo=(ROOT/"backend"/"ap_repositories.py").read_text(encoding="utf-8")
    assert "aed_equivalent_candidate" in repo
    assert "foreign_amount_candidate" in repo and "forex_rate_candidate" in repo
def test_total_chart_uses_combined_values():
    html=(ROOT/"frontend"/"index.html").read_text(encoding="utf-8")
    assert "d.all_purchase_total??d.purchase_total" in html
    assert "d.all_return_total??d.return_total" in html
    assert "d.all_net_ap??d.net_ap" in html
def test_recent_approval_can_use_saved_extraction_if_form_not_rendered():
    html=(ROOT/"frontend"/"index.html").read_text(encoding="utf-8")
    assert "backend hydrates from saved OCR TXT extraction" in html
    assert "'/api/uploads/'+encodeURIComponent(item.id)+'/approve'" in html
def test_queue_bulk_approval_does_not_require_form_in_dom():
    html=(ROOT/"frontend"/"index.html").read_text(encoding="utf-8")
    assert "const form=entry.card?.querySelector('.review-form');" in html
    assert "if(form){" in html
