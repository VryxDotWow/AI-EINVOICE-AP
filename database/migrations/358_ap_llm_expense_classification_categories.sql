-- SEQ358: Additive category coverage for local LLM batch expense classification.
-- Does not alter OCR, invoice amounts, VAT, GL mappings, approvals, or posting.
BEGIN;
INSERT INTO public.AP_EXPENSE_CATEGORY_MASTER (category_name, category_description)
SELECT seed.category_name, seed.category_description
FROM (VALUES
 ('Hardware Supplies','Tools, fasteners, electrical and plumbing hardware'),
 ('Maintenance Supplies','Repair, replacement and maintenance consumables'),
 ('Personal Care','Personal hygiene and oral care products'),
 ('Pet Supplies','Animal feed, pet food and pet care supplies'),
 ('Packaging Supplies','Boxes, wrapping, labels and packing materials'),
 ('Safety Supplies','Personal protective equipment and workplace safety consumables')
) AS seed(category_name, category_description)
WHERE NOT EXISTS (
  SELECT 1 FROM public.AP_EXPENSE_CATEGORY_MASTER existing
  WHERE existing.category_name = seed.category_name
);
COMMIT;
