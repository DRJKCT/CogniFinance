import io
import reportlab
import pdfplumber
from reportlab.pdfgen import canvas

buf = io.BytesIO()
c = canvas.Canvas(buf, pagesize=(612, 792))
c.setFont("Helvetica", 9)
rows = [
    "Date        Description                  Amount     Balance",
    "05 Nov 2025  COFFEE SHOP                   20.00      980.00",
    "06 Nov 2025  GROCERY STORE                 45.20      934.80",
]
y = 750
for row in rows:
    c.drawString(40, y, row)
    y -= 12
c.showPage()
c.save()
with pdfplumber.open(io.BytesIO(buf.getvalue())) as pdf:
    page = pdf.pages[0]
    print("text:", repr(page.extract_text()))
    words = page.extract_words()
    print("words:", len(words))
    print("first:", [(w["text"], round(w["x0"]), round(w["top"])) for w in words[:4]])
print("reportlab", reportlab.Version, "pdfplumber", pdfplumber.__version__)
