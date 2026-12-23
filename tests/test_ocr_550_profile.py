from PIL import Image
from backend.ap_document_processor import _prepare_ocr_image


def test_camera_image_is_upscaled_four_times_for_ocr():
    source = Image.new("RGB", (200, 300), "white")
    prepared = _prepare_ocr_image(source, target_scale=4.0)
    assert prepared.size == (800, 1200)
    assert source.size == (200, 300)


def test_pdf_550_dpi_scale_is_about_7_64():
    assert round(550.0 / 72.0, 2) == 7.64
