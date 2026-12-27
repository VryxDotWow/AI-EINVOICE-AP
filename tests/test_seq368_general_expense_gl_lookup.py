from backend.ap_expense_classification_library import _with_gl_mapping


class FakeCursor:
    def __init__(self):
        self.query = ""
        self.mapping_query = ""

    def execute(self, query, params=None):
        self.query = query
        if "SELECT m.account_code, a.account_name" in query:
            self.mapping_query = query
        return self

    def fetchone(self):
        if "SELECT m.account_code, a.account_name" in self.query:
            return {
                "account_code": "6000-020",
                "account_name": "General Administrative Expenses",
            }
        return None


def test_approved_gl_mapping_lookup_uses_current_coa_schema():
    conn = FakeCursor()
    result = _with_gl_mapping(
        conn,
        {"expense_category_id": "category-general-expense"},
        "NEEDS_REVIEW",
    )

    assert "a.company_code" not in conn.mapping_query
    assert "a.account_type='EXPENSE'" in conn.mapping_query
    assert result["gl_code"] == "6000-020"
    assert result["gl_description"] == "General Administrative Expenses"
    assert result["gl_approval_status"] == "APPROVED"
