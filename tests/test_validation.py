import unittest
from backend.validation import safe_upload_name, validate_upload, sha256_bytes

class UploadValidationTests(unittest.TestCase):
    def test_accepts_pdf(self):
        self.assertEqual(validate_upload("invoice.pdf", "application/pdf"), (True, "OK"))
    def test_accepts_jpg_and_png(self):
        self.assertTrue(validate_upload("receipt.jpg", "image/jpeg")[0])
        self.assertTrue(validate_upload("receipt.png", "image/png")[0])
    def test_rejects_unsupported_file(self):
        self.assertFalse(validate_upload("invoice.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")[0])
    def test_rejects_mime_mismatch(self):
        self.assertFalse(validate_upload("invoice.pdf", "image/png")[0])
    def test_filename_is_sanitized(self):
        self.assertNotIn("/", safe_upload_name("../../invoice.pdf"))
    def test_sha256_is_stable(self):
        self.assertEqual(sha256_bytes(b"vryx"), sha256_bytes(b"vryx"))

if __name__ == "__main__":
    unittest.main()
