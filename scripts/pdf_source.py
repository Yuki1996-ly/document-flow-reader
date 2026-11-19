"""Optional PDF operations. Text-only workflows do not load a PDF runtime."""

from base64 import b64encode
from contextlib import contextmanager
from io import BytesIO


@contextmanager
def open_pdf(content):
    try:
        import pypdfium2 as pdfium
    except ImportError as error:
        raise ValueError("PDF input requires the optional Python package pypdfium2") from error
    try:
        document = pdfium.PdfDocument(content)
        try:
            yield document
        finally:
            document.close()
    except pdfium.PdfiumError as error:
        raise ValueError(f"could not read PDF: {error}") from error


def pdf_passages(content):
    with open_pdf(content) as document:
        for number in range(1, len(document) + 1):
            page = document[number - 1]
            try:
                textpage = page.get_textpage()
                try:
                    excerpt = textpage.get_text_bounded().strip()
                finally:
                    textpage.close()
            finally:
                page.close()
            yield {"locator": f"PDF 第 {number} 页", "page": number,
                   "text": excerpt or "〔本页无可提取的文字〕"}


def page_image(document, number):
    try:
        import PIL.Image
    except ImportError as error:
        raise ValueError("PDF images require the optional Python package Pillow") from error
    page = document[number - 1]
    try:
        width, height = page.get_size()
        if min(width, height) <= 0:
            raise ValueError(f"PDF page {number} has invalid dimensions")
        bitmap = page.render(scale=min(2.5, 1700 / max(width, height)))
        try:
            with bitmap.to_pil().convert("RGB") as image, BytesIO() as buffer:
                image.save(buffer, "JPEG", quality=87, optimize=True)
                return "data:image/jpeg;base64," + b64encode(buffer.getvalue()).decode("ascii")
        finally:
            bitmap.close()
    finally:
        page.close()
