from pathlib import Path
ROOT = Path(__file__).parents[1]

def test_recent_invoice_refresh_captures_selected_intake_ids_before_rerender():
    html=(ROOT/"frontend"/"index.html").read_text(encoding="utf-8")
    capture=html.index("const selectedIntakeIds=new Set(")
    rerender=html.index("body.replaceChildren();",capture)
    assert capture < rerender
    assert ".recent-approve-select:checked" in html

def test_recent_invoice_refresh_restores_checkbox_selection():
    html=(ROOT/"frontend"/"index.html").read_text(encoding="utf-8")
    assert "approveBox.checked=selectedIntakeIds.has(String(approveBox.value));" in html

def test_approve_button_count_is_recalculated_after_refresh():
    html=(ROOT/"frontend"/"index.html").read_text(encoding="utf-8")
    assert "updateRecentApproveButton();" in html
