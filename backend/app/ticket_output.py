"""Render a single ticket on demand, outside the checkout transaction."""
from io import BytesIO
from zoneinfo import ZoneInfo

from reportlab.graphics import renderPDF, renderSVG
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas


def qr_image(token):
    image = Drawing(160, 160)
    image.add(QrCodeWidget(token, barWidth=160, barHeight=160, barLevel="M"))
    return image


def svg(token):
    return renderSVG.drawToString(qr_image(token))


def printable(ticket, token):
    stream = BytesIO()
    page = Canvas(stream, pagesize=(420, 660))
    page.setTitle("TicketFlow | " + ticket["label"])
    page.setFillColor(HexColor("#282061"))
    page.rect(0, 584, 420, 76, fill=1, stroke=0)
    page.setFillColorRGB(1, 1, 1)
    page.setFont("Helvetica-Bold", 21)
    page.drawString(26, 616, "TicketFlow")
    page.setFont("Helvetica-Bold", 10)
    page.drawRightString(394, 619, "ADMIT ONE   /   DEMO")
    page.setFillColor(HexColor("#282061"))
    local = ticket["starts_at"].astimezone(ZoneInfo(ticket["timezone"]))
    y = 554
    for text, size in [(ticket["title"], 19), (local.strftime("%a, %d %b %Y   %H:%M %Z"), 13),
                       (ticket["venue"] + ", " + ticket["city"], 13),
                       (ticket["section"] + "  /  " + ticket["label"] + "  /  " + ticket["tier"], 16)]:
        font = "Helvetica-Bold" if size > 13 else "Helvetica"
        while True:
            lines = simpleSplit(text, font, size, 368)
            if len(lines) <= 3 and all(page.stringWidth(line, font, size) <= 368 for line in lines):
                break
            size -= 1
            if size <= 9:
                # Also wrap long unbroken names.
                lines = simpleSplit(" ".join(text[i:i+38] for i in range(0, len(text), 38)), font, 9, 368)
                break
        page.setFont(font, size)
        for line in lines:
            page.drawString(26, y, line)
            y -= size + 4
        y -= 10
    page.setDash(4, 4)
    page.setStrokeColor(HexColor("#b4afd4"))
    page.line(26, 272, 394, 272)
    renderPDF.draw(qr_image(token), page, 130, 99)
    page.setFont("Helvetica-Bold", 10)
    page.drawCentredString(210, 84, "Present this code at entry")
    page.setFont("Helvetica", 10)
    page.drawCentredString(210, 54, "Booking   " + ticket["booking_id"])
    page.drawCentredString(210, 36, "Ticket   " + ticket["id"])
    page.save()
    return stream.getvalue()
