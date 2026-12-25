"""Local extraction only. Never cache documents or user text."""
from functools import lru_cache
from io import BytesIO
from threading import Lock
from PIL import Image, ImageOps

lock=Lock()


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)


def ocr(image):
    import numpy as np
    image.thumbnail((1800,1800))
    pixels=np.asarray(image.convert("RGB"))[:,:,::-1].copy()
    lines,_=engine()(pixels)
    return "\n".join(line[1] for line in lines or [])


def extract_text(raw,mime):
    with lock:
        if mime=="application/pdf":
            import pypdfium2 as pdf
            doc=pdf.PdfDocument(raw)
            try:
                if not 1<=len(doc)<=5:
                    raise ValueError("Page limit")
                pages=[]
                for page in doc:
                    text=page.get_textpage().get_text_bounded().strip()
                    if not text:
                        scale=min(3,1800/max(page.get_size()))
                        text=ocr(page.render(scale=scale).to_pil())
                    if not text.strip():
                        raise ValueError("Unreadable page")
                    pages.append(text)
                text="\n\n".join(pages)
            finally:
                doc.close()
        else:
            with Image.open(BytesIO(raw),formats=["JPEG","PNG"]) as image:
                text=ocr(ImageOps.exif_transpose(image))
        if not text.strip():
            raise ValueError("No text found")
        return text.strip()

