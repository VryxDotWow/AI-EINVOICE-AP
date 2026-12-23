-- SEQ358: Additive category coverage for local LLM batch expense classification.
-- Does not alter OCR, invoice amounts, VAT, GL mappings, approvals, or posting.
BEGIN;
INSERT INTO public.AP_EXPENSE_CATEGORY_MASTER (category_name, category_description)
VALUES
 ('Hardware Supplies','Tools, fasteners, electrical and plumbing hardware'),
 ('Maintenance Supplies','Repair, replacement and maintenance consumables'),
 ('Personal Care','Personal hygiene and oral care products'),
 ('Pet Supplies','Animal feed, pet food and pet care supplies'),
 ('Packaging Supplies','Boxes, wrapping, labels and packing materials'),
 ('Safety Supplies','Personal protective equipment and workplace safety consumables')
ON CONFLICT (category_name) DO NOTHING;
COMMIT;
