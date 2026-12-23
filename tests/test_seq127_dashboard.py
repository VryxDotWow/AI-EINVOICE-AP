import pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
APP = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")

class DashboardMiscAndChartTests(unittest.TestCase):
    def test_activity_removed_from_dashboard_card(self):
        bottom = HTML.split('<section class="bottom">',1)[1].split('</section>',1)[0]
        self.assertNotIn('AI Agent Activity', bottom)
        self.assertIn('AI Agent Activity', HTML.split('id="miscellaneousPanel"',1)[1])

    def test_miscellaneous_navigation_exists(self):
        self.assertIn('data-page="Miscellaneous"', HTML)
        self.assertIn('id="miscellaneousPanel"', HTML)

    def test_pie_chart_has_amount_and_returns_labels(self):
        self.assertIn('Total Amount vs Total Returns', HTML)
        self.assertIn('id="totalAmountValue"', HTML)
        self.assertIn('id="totalReturnsValue"', HTML)
        self.assertIn('conic-gradient(#d6a52b', HTML)

    def test_chart_uses_backend_live_aggregate(self):
        self.assertIn("/api/dashboard/amount-returns", HTML)
        self.assertIn('loadAmountReturnsChart()', HTML)
        self.assertIn('setInterval(loadAmountReturnsChart,15000)', HTML)

    def test_backend_sums_positive_and_negative_separately(self):
        self.assertIn('WHERE total_amount > 0 AND NOT is_duplicate AND NOT is_rejected', APP)
        self.assertIn('WHERE total_amount < 0 AND NOT is_duplicate AND NOT is_rejected', APP)
        self.assertIn('ABS(SUM(total_amount)', APP)

    def test_no_ocr_or_dpi_changes(self):
        self.assertNotIn('575', APP)

if __name__ == '__main__': unittest.main()
