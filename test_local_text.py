from io import BytesIO
import unittest
from PIL import Image,ImageDraw,ImageFont
from local_text import extract_text


class LocalText(unittest.TestCase):
    def test_image_and_scan(self):
        image=Image.new("RGB",(720,180),"white")
        ImageDraw.Draw(image).text((36,42),"GRIP TEST 42",font=ImageFont.truetype("arial.ttf",68),fill="black")
        for fmt,mime in [("PNG","image/png"),("JPEG","image/jpeg"),("PDF","application/pdf")]:
            with self.subTest(fmt):
                buf=BytesIO()
                image.save(buf,format=fmt)
                result=extract_text(buf.getvalue(),mime)
                self.assertIn("GRIPTEST42","".join(result.split()).upper())

    def test_reject_long_pdf(self):
        image=Image.new("RGB",(10,10),"white")
        buf=BytesIO()
        image.save(buf,format="PDF",save_all=True,append_images=[image]*5)
        with self.assertRaises(ValueError):
            extract_text(buf.getvalue(),"application/pdf")


