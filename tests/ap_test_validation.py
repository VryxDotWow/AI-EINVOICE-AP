from __future__ import annotations
import unittest
from backend.ap_validation import safe_upload_name, validate_upload, sha256_bytes

class UploadValidationTests(unittest.TestCase):
    def test_accepts_pdf(self):
        self.assertTrue(validate_upload('invoice.pdf', 'application/pdf')[0])
    def test_accepts_jpg_and_png(self):
        self.assertTrue(validate_upload('invoice.jpg', 'image/jpeg')[0])
        self.assertTrue(validate_upload('invoice.png', 'image/png')[0])
    def test_rejects_unsupported_file(self):
        self.assertFalse(validate_upload('invoice.exe', 'application/octet-stream')[0])
    def test_rejects_mime_mismatch(self):
        self.assertFalse(validate_upload('invoice.pdf', 'image/png')[0])
    def test_sanitizes_filename(self):
        self.assertNotIn('..', safe_upload_name('../../invoice.pdf'))
    def test_sha256_stable(self):
        self.assertEqual(sha256_bytes(b'abc'), sha256_bytes(b'abc'))

if __name__ == '__main__':
    unittest.main()
