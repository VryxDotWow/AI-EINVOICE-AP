from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_activity_is_in_left_navigation_and_dialog_not_dashboard_card():
    source = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="agentActivityNav"' in source
    assert 'id="agentActivityDialog"' in source
    assert 'id="closeAgentActivity"' in source
    assert '<h2 class="title"><span>♙</span>AI Agent Activity</h2>' not in source


def test_dashboard_activity_slot_is_total_amount_vs_refund_pie():
    source = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "Total Invoice Amount vs Return Amount (AED)" in source
    assert 'id="totalRefundPie"' in source
    assert 'id="totalRefundLegend"' in source
    assert "label:'Invoice Amount',value:d.all_purchase_total??d.purchase_total" in source
    assert "label:'Return Amount',value:d.all_return_total??d.return_total" in source
    assert "moneyChart(d.all_net_ap??d.net_ap)" in source
