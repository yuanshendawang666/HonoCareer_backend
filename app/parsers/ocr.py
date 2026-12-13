"""Bound local CPU work. PDFium and model inference run in an isolated child."""
import json
from pathlib import Path
import subprocess
import sys
from threading import Lock

_slot = Lock()
MAX_PAGES = 5
MAX_PIXELS = 16_000_000


def recognize(data, pages):
    # Page indices are zero based. None denotes a standalone image.
    if not _slot.acquire(timeout=10):
        raise TimeoutError('OCR busy')
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), json.dumps(pages)],
            input=data, capture_output=True, timeout=45, check=True,
        )
    finally:
        _slot.release()
    return json.loads(result.stdout)


def _run(data, pages):
    from io import BytesIO
    import numpy as np
    from PIL import Image, ImageOps
    from rapidocr_onnxruntime import RapidOCR

    engine = RapidOCR()

    def read(image):
        if image.width * image.height > MAX_PIXELS or max(image.size) > 16000:
            raise ValueError('Image too large')
        image = ImageOps.exif_transpose(image).convert('RGB')
        image.thumbnail((2200, 2200))
        rows, _ = engine(np.asarray(image))
        return '\n'.join(row[1] for row in rows or [])[:20000]

    if pages is None:
        with Image.open(BytesIO(data), formats=['JPEG', 'PNG']) as image:
            return [read(image)]

    import pypdfium2 as pdfium
    result = []
    with pdfium.PdfDocument(data) as document:
        for index in pages[:MAX_PAGES]:
            page = document[index]
            scale = min(3, 2200 / max(page.get_size()))
            bitmap = page.render(scale=scale)
            result.append(read(bitmap.to_pil()))
            bitmap.close()
            page.close()
    return result


if __name__ == '__main__':
    print(json.dumps(_run(sys.stdin.buffer.read(), json.loads(sys.argv[1]))))
