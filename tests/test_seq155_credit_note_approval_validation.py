from decimal import Decimal
import ast
from pathlib import Path


def _load_validator():
    source = Path("backend/ap_review.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_validate_approval_amounts")
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {"Decimal": Decimal, "ValueError": ValueError}
    exec(compile(module, "backend/ap_review.py", "exec"), namespace)
    return namespace["_validate_approval_amounts"]


def test_signed_credit_note_amounts_pass_approval_validation():
    _load_validator()(Decimal("-31.43"), Decimal("-1.57"), Decimal("-33.00"), "TAX_CREDIT_NOTE")


def test_positive_return_magnitudes_are_also_accepted_for_legacy_normalized_credit_notes():
    _load_validator()(Decimal("31.43"), Decimal("1.57"), Decimal("33.00"), "TAX_CREDIT_NOTE")


def test_credit_note_rejects_mixed_source_signs():
    import pytest
    with pytest.raises(ValueError, match="consistent source signs"):
        _load_validator()(Decimal("31.43"), Decimal("-1.57"), Decimal("33.00"), "TAX_CREDIT_NOTE")


def test_credit_note_rejects_vat_greater_than_total():
    import pytest
    with pytest.raises(ValueError, match="VAT cannot exceed"):
        _load_validator()(Decimal("-1.00"), Decimal("-34.00"), Decimal("-33.00"), "TAX_CREDIT_NOTE")


def test_credit_note_rejects_unbalanced_amounts():
    import pytest
    with pytest.raises(ValueError, match="do not balance"):
        _load_validator()(Decimal("-31.40"), Decimal("-1.57"), Decimal("-33.00"), "TAX_CREDIT_NOTE")


def test_ordinary_invoice_validation_remains_unchanged():
    import pytest
    validate = _load_validator()
    validate(Decimal("31.43"), Decimal("1.57"), Decimal("33.00"), "TAX_INVOICE")
    with pytest.raises(ValueError, match="VAT cannot be negative"):
        validate(Decimal("-31.43"), Decimal("-1.57"), Decimal("-33.00"), "TAX_INVOICE")
