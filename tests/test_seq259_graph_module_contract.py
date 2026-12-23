from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_legacy_repository_entry_point_delegates_to_graph_service():
    source = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
    assert "from backend.graphs.ap_graph_service import dashboard_financial_charts as graph_service" in source


def test_graph_service_owns_database_chart_queries_and_pure_calculations():
    service = (ROOT / "backend" / "graphs" / "ap_graph_service.py").read_text(encoding="utf-8")
    calculations = (ROOT / "backend" / "graphs" / "ap_graph_calculations.py").read_text(encoding="utf-8")
    assert "WITH classified AS" in service
    assert "pending_docs AS" in service
    assert "monthly_spend" in service
    assert "calculate_financial_totals" in service
    assert "get_connection" in service
    assert "get_connection" not in calculations


def test_graph_engine_does_not_write_financial_records():
    service = (ROOT / "backend" / "graphs" / "ap_graph_service.py").read_text(encoding="utf-8").upper()
    calculations = (ROOT / "backend" / "graphs" / "ap_graph_calculations.py").read_text(encoding="utf-8").upper()
    forbidden = ("INSERT INTO", "UPDATE ", "DELETE FROM", "ALTER TABLE", "CREATE TABLE", "DROP TABLE")
    assert not any(token in service for token in forbidden)
    assert not any(token in calculations for token in forbidden)
