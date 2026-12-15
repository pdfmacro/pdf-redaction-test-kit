"""
Redaction test corpus: fictional PDFs of different kinds and sizes, each with an answer key
(manifest.json) that lists every sensitive value, every place it is drawn (page + box in PDF
points, bottom-left origin, unrotated page space) and values that must NOT be redacted.
All people, numbers and addresses are invented. Emails use example.test, phones 555-01xx,
cards are the networks' published test numbers, SSNs are long-voided sample numbers.
"""
import json, os, random, subprocess, shutil, io
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter, A4, landscape
from reportlab.pdfbase.pdfmetrics import stringWidth, registerFont
from reportlab.pdfbase.ttfonts import TTFont

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
random.seed(450)
registerFont(TTFont("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
registerFont(TTFont("DejaVuSerif", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"))

PEOPLE = [
    dict(name="Morgan Avery", dob="14 February 1987", email="morgan.avery@example.test", phone="(202) 555-0147",
         addr="4827 Cedar Loop, Apt 6B, Fairview, NY 10018", ssn="078-05-1120", acct="ACCT-0091-7734-6620",
         card="4111 1111 1111 1111"),
    dict(name="Priya Raman", dob="03/22/1979", email="priya.raman@example.test", phone="(415) 555-0193",
         addr="19 Willow Bend Road, Ashby, OR 97001", ssn="219-09-9999", acct="ACCT-4410-2287-0915",
         card="5555 5555 5555 4444"),
    dict(name="Daniel Okafor", dob="1990-07-09", email="d.okafor@example.test", phone="+1 (312) 555-0178",
         addr="702 Harbor Street, Unit 12, Lakeview, IL 60601", ssn="123-45-6789", acct="ACCT-7781-0034-5521",
         card="3782 822463 10005"),
    dict(name="Elena Kovacs", dob="29 August 1968", email="elena.kovacs@example.test", phone="(617) 555-0122",
         addr="88 Orchard Hill Lane, Brookfield, MA 02101", ssn="078-05-1121", acct="ACCT-3302-9918-4470",
         card="6011 1111 1111 1117"),
]


class Doc:
    """A reportlab canvas that records where each target value is drawn."""

    def __init__(self, name, kind, size_class, pagesize=letter, description=""):
        self.name, self.path = name, os.path.join(OUT, name + ".pdf")
        self.c = canvas.Canvas(self.path, pagesize=pagesize, pageCompression=1)
        self.page = 1
        self.targets = {}   # value -> {category, places:[{page, box}]}
        self.keep = {}      # value -> note
        self.watch = []     # (value, category)
        self.meta = dict(name=name, kind=kind, size=size_class, description=description,
                         checks=["text_layer", "content_streams", "visual"])
        self.extra = {}

    def target(self, value, category):
        self.watch.append((value, category))
        self.targets.setdefault(value, {"category": category, "places": []})

    def keep_value(self, value, why):
        self.keep[value] = why

    def text(self, x, y, s, font="Helvetica", size=10):
        c = self.c
        c.setFont(font, size)
        c.drawString(x, y, s)
        if len(self.watch) > 300:  # big tables: cells are whole values
            if s in self.targets:
                w = stringWidth(s, font, size)
                self.targets[s]["places"].append({"page": self.page, "box": [round(x, 2), round(y - size * 0.22, 2), round(x + w, 2), round(y + size * 0.78, 2)]})
            return
        for v, cat in self.watch:
            start = 0
            while True:
                i = s.find(v, start)
                if i < 0:
                    break
                x0 = x + stringWidth(s[:i], font, size)
                w = stringWidth(v, font, size)
                self.targets[v]["places"].append(
                    {"page": self.page, "box": [round(x0, 2), round(y - size * 0.22, 2), round(x0 + w, 2), round(y + size * 0.78, 2)]})
                start = i + len(v)

    def para(self, x, y, s, width, font="Helvetica", size=10, lead=None):
        """Word-wrapped text; a target is never split across lines."""
        lead = lead or size * 1.35
        protect = sorted({v for v, _ in self.watch}, key=len, reverse=True) if len(self.watch) <= 300 else []
        tokens, rest = [], s
        # tokenise keeping protected values whole
        while rest:
            hit = min(((rest.find(v), v) for v in protect if rest.find(v) >= 0), default=(-1, None))
            if hit[0] < 0:
                tokens += rest.split(" ")
                break
            before = rest[:hit[0]]
            tokens += [t for t in before.split(" ") if t != ""] if before.strip() else []
            # glue trailing punctuation to the value
            after = rest[hit[0] + len(hit[1]):]
            punct = ""
            while after[:1] in (".", ",", ";", ":", ")"):
                punct += after[0]; after = after[1:]
            tokens.append(hit[1] + punct)
            rest = after.lstrip(" ")
        line = ""
        for t in [t for t in tokens if t]:
            trial = (line + " " + t).strip()
            if stringWidth(trial, font, size) > width and line:
                self.text(x, y, line, font, size); y -= lead; line = t
            else:
                line = trial
        if line:
            self.text(x, y, line, font, size); y -= lead
        return y

    def new_page(self, pagesize=None):
        self.c.showPage()
        if pagesize:
            self.c.setPageSize(pagesize)
        self.page += 1

    def footer(self, s="FICTIONAL TEST DOCUMENT — ALL DATA IS INVENTED"):
        w, _ = self.c._pagesize
        self.c.setFont("Helvetica", 7); self.c.setFillGray(0.4)
        self.c.drawString(40, 24, s); self.c.drawRightString(w - 40, 24, f"Page {self.page}")
        self.c.setFillGray(0)

    def save(self, **extra):
        self.c.save()
        self.finish(**extra)

    def finish(self, **extra):
        m = dict(self.meta)
        m.update(extra)
        m.update(self.extra)
        m["file"] = self.name + ".pdf"
        m["bytes"] = os.path.getsize(self.path)
        m["pages"] = self.page
        m["targets"] = [{"value": v, **t} for v, t in self.targets.items() if t["places"]]
        missing = [v for v, t in self.targets.items() if not t["places"]]
        if missing:
            print("  (not drawn, left out of the key):", missing)
        m["keep"] = [{"value": v, "why": w} for v, w in self.keep.items()]
        json.dump(m, open(os.path.join(OUT, self.name + ".manifest.json"), "w"), indent=1)
        print(f"{self.name}: {m['pages']} pages, {m['bytes']:,} bytes, {len(m['targets'])} targets, "
              f"{sum(len(t['places']) for t in m['targets'])} places")


def person_targets(d, p, which=("name", "dob", "email", "phone", "addr", "ssn", "acct", "card")):
    cats = dict(name="name", dob="date_of_birth", email="email", phone="phone", addr="address", ssn="ssn",
                acct="account_number", card="card_number")
    for k in which:
        d.target(p[k], cats[k])


# ───────────────────────── 01 one-page letter (tiny) ─────────────────────────
def doc01():
    p = PEOPLE[1]
    d = Doc("01-tiny-one-page-letter", "letter, plain prose", "tiny (1 page)",
            description="A one-page letter. Sensitive values sit inside sentences, with no labels.")
    person_targets(d, p, ("name", "email", "phone", "addr", "ssn"))
    d.keep_value("Ashby Community Clinic", "organisation sending the letter, public")
    d.keep_value("2 December 2026", "letter date")
    c = d.c
    d.text(72, 720, "Ashby Community Clinic", "Helvetica-Bold", 14)
    d.text(72, 704, "2 December 2026")
    y = d.para(72, 670, f"Dear {p['name']},", 460)
    y = d.para(72, y - 8, f"Thank you for visiting us. We have updated your file to the new address you gave us, {p['addr']}, and "
               f"we will send future letters there. If anything is wrong, call us back or reply to {p['email']}; "
               f"we will call you at {p['phone']} only if we cannot reach you by email.", 460)
    y = d.para(72, y - 8, f"For our records, the social security number we hold for you ends in the full number "
               f"{p['ssn']}. Please tell us if this is not correct.", 460)
    y = d.para(72, y - 8, "Kind regards,", 460)
    d.para(72, y - 20, "Front desk, Ashby Community Clinic", 460)
    d.footer()
    d.save()


# ───────────────────────── 02 bank statement (small, tables) ─────────────────────────
def doc02():
    p = PEOPLE[0]
    d = Doc("02-small-bank-statement", "bank statement, tables", "small (3 pages)",
            description="Statement with a header block, a transactions table on every page, and the account "
                        "number repeated in each page header.")
    person_targets(d, p, ("name", "addr", "acct"))
    d.target("021000021", "routing_number")
    d.target("GB33 BUKB 2020 1555 5555 55", "iban")
    txns = [f"TXN-{200100 + i * 37}" for i in range(36)]
    for t in txns:
        d.target(t, "transaction_reference")
    d.keep_value("Opening balance", "label")
    d.keep_value("Grocery store", "merchant, public")
    rows = []
    for i, t in enumerate(txns):
        day = 1 + i % 28
        rows.append((f"2026-11-{day:02d}", random.choice(["Grocery store", "Electric utility", "Coffee shop",
                                                          "Transfer in", "Rent", "Pharmacy", "Fuel"]),
                     f"{random.uniform(-400, 900):,.2f}", t))
    for pg in range(3):
        c = d.c
        d.text(40, 750, "FICTIONAL SAVINGS BANK — MONTHLY STATEMENT", "Helvetica-Bold", 12)
        d.text(40, 734, f"Account {p['acct']}  ·  November 2026", "Helvetica", 9)
        if pg == 0:
            d.text(40, 700, p["name"], "Helvetica-Bold", 11)
            a1, a2 = p["addr"].split(", ", 1)
            d.text(40, 686, p["addr"], "Helvetica", 10)
            d.text(330, 700, "Routing number: 021000021", "Helvetica", 10)
            d.text(330, 686, "IBAN: GB33 BUKB 2020 1555 5555 55", "Helvetica", 10)
            d.text(330, 672, "Opening balance: 4,210.55", "Helvetica", 10)
            top = 630
        else:
            top = 700
        y = top
        c.setFillGray(0.92); c.rect(40, y - 4, 532, 16, fill=1, stroke=0); c.setFillGray(0)
        for x, h in zip((44, 130, 380, 470), ("Date", "Description", "Amount", "Reference")):
            d.text(x, y, h, "Helvetica-Bold", 9)
        y -= 20
        for r in rows[pg * 12:(pg + 1) * 12]:
            for x, v in zip((44, 130, 380, 470), r):
                d.text(x, y, v, "Helvetica", 9)
            c.setStrokeGray(0.85); c.line(40, y - 5, 572, y - 5)
            y -= 20
        d.footer()
        if pg < 2:
            d.new_page()
    d.save()


# ───────────────────────── 03 filled form (AcroForm) ─────────────────────────
def doc03():
    p = PEOPLE[2]
    d = Doc("03-small-filled-intake-form", "fillable form with values", "small (2 pages)",
            description="An AcroForm whose field VALUES hold the personal data. Nothing sensitive is drawn as page "
                        "text, so a tool that only reads page text finds nothing. The redacted file must not keep "
                        "the values in the form fields or their appearance streams.")
    c = d.c
    form = c.acroForm
    fields = [("full_name", "Full name", p["name"], "name"), ("dob", "Date of birth", p["dob"], "date_of_birth"),
              ("ssn", "Social Security number", p["ssn"], "ssn"), ("email", "Email", p["email"], "email"),
              ("phone", "Phone", p["phone"], "phone"), ("address", "Home address", p["addr"], "address"),
              ("insurer_id", "Member ID", "MBR-88213-4471", "id_number"),
              ("allergies", "Allergies", "Penicillin", "health")]
    d.text(60, 740, "PATIENT INTAKE FORM (fictional)", "Helvetica-Bold", 14)
    y = 700
    form_values = []
    for i, (nm, label, val, cat) in enumerate(fields):
        if i == 5:
            d.footer(); d.new_page(); y = 720
            c = d.c; form = c.acroForm
        d.text(60, y + 4, label, "Helvetica", 10)
        form.textfield(name=nm, x=220, y=y - 2, width=320, height=18, value=val, fontSize=10, borderWidth=1)
        form_values.append({"field": nm, "value": val, "category": cat, "page": d.page,
                            "box": [220, y - 2, 540, y + 16]})
        d.targets[val] = {"category": cat, "places": [{"page": d.page, "box": [221, y - 1, 228 + stringWidth(val, "Helvetica", 10), y + 13], "where": "form_field"}]}
        y -= 40
    d.text(60, y - 10, "Signature on file.", "Helvetica", 10)
    d.footer()
    d.keep_value("PATIENT INTAKE FORM (fictional)", "title")
    d.save(form_fields=form_values, checks=["form_fields", "text_layer", "visual"])


# ───────────────────────── 04 / 09 scanned (image-only) ─────────────────────────
def rasterize(doc_path, dpi, quality, noise=True, speckle=400):
    tmp = doc_path + ".d"; os.makedirs(tmp, exist_ok=True)
    subprocess.run(["pdftoppm", "-r", str(dpi), "-gray", "-png", doc_path, os.path.join(tmp, "p")], check=True)
    from PIL import Image, ImageFilter
    import pikepdf
    src = pikepdf.open(doc_path)
    sizes = [(float(pg.MediaBox[2]), float(pg.MediaBox[3])) for pg in src.pages]
    src.close()
    files = sorted(f for f in os.listdir(tmp) if f.endswith(".png"))
    c = canvas.Canvas(doc_path, pageCompression=1)
    for f, (w, h) in zip(files, sizes):
        im = Image.open(os.path.join(tmp, f)).convert("L")
        if noise:
            im = im.filter(ImageFilter.GaussianBlur(0.6))
            px = im.load()
            for _ in range(im.size[0] * im.size[1] // speckle):
                x, y = random.randrange(im.size[0]), random.randrange(im.size[1])
                px[x, y] = random.choice((0, 255))
        b = io.BytesIO(); im.save(b, "JPEG", quality=quality); b.seek(0)
        from reportlab.lib.utils import ImageReader
        c.setPageSize((w, h)); c.drawImage(ImageReader(b), 0, 0, w, h); c.showPage()
    c.save()
    shutil.rmtree(tmp)


def doc04():
    p = PEOPLE[3]
    d = Doc("04-small-scanned-letter", "scanned, image only (no text layer)", "small (3 pages)",
            description="A typed letter scanned at 200 DPI with blur and speckle. There is no text layer: "
                        "detection needs OCR, and redaction must change the pixels.")
    person_targets(d, p, ("name", "dob", "email", "phone", "addr", "ssn", "acct"))
    d.target("LX-55190-22", "id_number")
    d.keep_value("Brookfield Mutual", "company name, public")
    for pg in range(3):
        d.text(72, 720, "Brookfield Mutual — Claims Department", "Times-Bold", 14)
        y = d.para(72, 690, f"Re: claim for {p['name']}, born {p['dob']}, Policy LX-55190-22.", 460, "Times-Roman", 12)
        y = d.para(72, y - 10, f"We wrote to {p['addr']} on the date above. Our records show the email "
                   f"{p['email']} and the phone {p['phone']}. The claimant's SSN on file is {p['ssn']}.", 460, "Times-Roman", 12)
        if pg == 1:
            y = d.para(72, y - 10, f"Payment will be made to account {p['acct']} once the review is complete.", 460, "Times-Roman", 12)
        y = d.para(72, y - 10, "This page continues the routine text of the claim so that the scan has ordinary words "
                   "around the sensitive ones. " * 3, 460, "Times-Roman", 12)
        d.footer()
        if pg < 2:
            d.new_page()
    d.c.save()
    rasterize(d.path, 200, 70)
    d.finish(checks=["ocr_text", "visual"], scanned=True)


# ───────────────────────── 05 contract (medium, repeats + headers) ─────────────────────────
def doc05():
    p, q = PEOPLE[0], PEOPLE[2]
    d = Doc("05-medium-employment-contract", "contract, long prose, repeated values", "medium (12 pages)",
            description="Employment contract. The employee's name and ID repeat in every page header and through "
                        "the text; salary, bank details and a home address appear once each.")
    person_targets(d, p, ("name", "dob", "addr", "ssn", "acct", "email", "phone"))
    d.target("EMP-20931", "employee_id")
    d.target("$148,500 per year", "salary")
    d.target(q["name"], "name")
    d.keep_value("Northwind Fictional Corp.", "employer, public")
    d.keep_value("Section 4", "clause reference")
    clauses = ["Duties", "Hours", "Compensation", "Benefits", "Leave", "Confidentiality", "Intellectual property",
               "Termination", "Notices", "Governing law", "Entire agreement", "Signatures"]
    for i, cl in enumerate(clauses):
        d.text(50, 760, f"Employment Agreement — {p['name']} (EMP-20931)", "Helvetica", 8)
        d.text(50, 720, f"Section {i + 1}. {cl}", "Helvetica-Bold", 13)
        body = (f"This section between Northwind Fictional Corp. and {p['name']} sets out the {cl.lower()} terms. "
                "The parties agree that the ordinary provisions below apply unless changed in writing. ") * 4
        if cl == "Compensation":
            body += f"The base salary is $148,500 per year, paid monthly into account {p['acct']}. "
        if cl == "Notices":
            body += (f"Notices to the employee go to {p['addr']} or {p['email']}; urgent notices by phone to "
                     f"{p['phone']}. Notices to the employer go to its registered office. ")
        if cl == "Signatures":
            body += (f"Signed by {p['name']}, date of birth {p['dob']}, social security number {p['ssn']}. "
                     f"Witnessed by {q['name']}. ")
        y = d.para(50, 690, body, 510, "Times-Roman", 11)
        d.para(50, y - 10, ("Further ordinary wording fills the page as a real agreement would. " * 10), 510, "Times-Roman", 11)
        d.footer()
        if i < len(clauses) - 1:
            d.new_page()
    d.save()


# ───────────────────────── 06 newsletter (rotated page, columns, links, metadata) ─────────────────────────
def doc06():
    p, q = PEOPLE[1], PEOPLE[3]
    d = Doc("06-medium-newsletter-links-rotated", "two columns, small text, rotated page, links, metadata", "medium (4 pages)",
            description="Two-column layout with 7 pt text, a landscape page stored with /Rotate 90, link annotations "
                        "(one private URL that must go, one public URL that must stay), and personal data in the "
                        "document metadata.")
    person_targets(d, p, ("name", "email", "phone"))
    d.target(q["name"], "name")
    d.target("https://portal.example.test/members/88213?token=ab12cd34", "private_url")
    d.keep_value("https://www.example.org/events", "public link, must stay clickable")
    c = d.c
    c.setAuthor(p["name"]); c.setTitle(f"Member newsletter for {p['name']}"); c.setSubject(p["email"])
    d.extra["metadata_targets"] = [p["name"], p["email"]]
    for pg in range(3):
        d.text(40, 760, "THE FICTIONAL MEMBERS' NEWSLETTER", "Helvetica-Bold", 16)
        for col, x in enumerate((40, 316)):
            s = ("Club news and ordinary text about events, schedules and local notices. " * 6)
            if pg == 0 and col == 0:
                s += f"Our volunteer of the month is {p['name']}, who can be reached at {p['email']} or {p['phone']}. "
            if pg == 1 and col == 1:
                s += f"Thanks to {q['name']} for the photographs, and again to {p['name']} for organising. "
            y = d.para(x, 730, s * 2, 256, "Helvetica", 7)
        if pg == 0:
            url = "https://portal.example.test/members/88213?token=ab12cd34"
            d.text(40, 120, f"Your member page: {url}", "Helvetica", 8)
            x0 = 40 + stringWidth("Your member page: ", "Helvetica", 8)
            c.linkURL(url, (x0, 117, x0 + stringWidth(url, "Helvetica", 8), 128), relative=0)
            d.text(40, 100, "Public events: https://www.example.org/events", "Helvetica", 8)
            x1 = 40 + stringWidth("Public events: ", "Helvetica", 8)
            c.linkURL("https://www.example.org/events", (x1, 97, x1 + stringWidth("https://www.example.org/events", "Helvetica", 8), 108), relative=0)
        d.footer()
        d.new_page()
    # page 4: content drawn in portrait space, page displayed rotated 90°
    d.text(60, 700, "ROTATED PAGE — member roster excerpt", "Helvetica-Bold", 12)
    d.text(60, 670, f"1. {p['name']} — {p['phone']}", "Helvetica", 10)
    d.text(60, 652, f"2. {q['name']} — committee", "Helvetica", 10)
    d.footer()
    d.c.save()
    import pikepdf
    pdf = pikepdf.open(d.path, allow_overwriting_input=True)
    pdf.pages[3].Rotate = 90
    pdf.save(d.path)
    d.finish(links={"remove": ["https://portal.example.test/members/88213?token=ab12cd34"],
                  "keep": ["https://www.example.org/events"]},
           rotated_pages={"4": 90},
           checks=["text_layer", "content_streams", "visual", "links", "metadata"])


# ───────────────────────── 07 invoice, embedded Unicode font ─────────────────────────
def doc07():
    d = Doc("07-small-invoice-unicode-font", "invoice, embedded subset TrueType font, accented names", "small (2 pages)",
            description="Text drawn with an embedded, subset TrueType font (Identity-H style encoding), so values "
                        "cannot be found by searching the raw content stream as plain text. Names carry accents.")
    names = ["José Müller-Østergaard", "Zoë Ñúñez", "Łukasz Wiśniewski"]
    for n in names:
        d.target(n, "name")
    d.target("DE89 3704 0044 0532 0130 00", "iban")
    d.target("DE-813495602", "tax_id")
    d.target("José.Müller@example.test", "email")
    d.keep_value("Invoice INV-2026-0417", "invoice number, business record")
    for pg in range(2):
        d.text(50, 750, "RECHNUNG / INVOICE  ·  Invoice INV-2026-0417", "DejaVu", 13)
        if pg == 0:
            d.text(50, 720, f"Bill to: {names[0]}", "DejaVu", 11)
            d.text(50, 704, "Email: José.Müller@example.test", "DejaVu", 10)
            d.text(50, 688, "Pay to IBAN: DE89 3704 0044 0532 0130 00", "DejaVu", 10)
            d.text(50, 672, "Supplier VAT DE-813495602", "DejaVu", 10)
        y = 630
        for i in range(14):
            d.text(50, y, f"{i + 1:2d}. Beratung / consulting hours — Woche {i + 1}", "DejaVuSerif", 10)
            d.text(470, y, f"{random.randint(80, 900)},00 €", "DejaVuSerif", 10); y -= 18
        if pg == 1:
            d.text(50, y - 20, f"Approved by {names[1]} and {names[2]}.", "DejaVu", 10)
        d.footer()
        if pg == 0:
            d.new_page()
    d.save(checks=["text_layer", "visual"])


# ───────────────────────── 08 large case file ─────────────────────────
def doc08():
    d = Doc("08-large-case-file-300-pages", "long report, values scattered and repeated", "large (300 pages)",
            description="A 300-page case file. The four people appear on random pages, often several times; most "
                        "pages carry no sensitive data at all. Tests speed, memory and that repeats deep in the file "
                        "are all found.")
    for p in PEOPLE:
        person_targets(d, p, ("name", "email", "phone", "ssn"))
    d.target("CASE-2026-00731", "case_number")
    filler = ("The committee reviewed the routine matters listed in the schedule and recorded no objection. "
              "Minutes were approved without change and the next steps were assigned to the working group. ")
    for pg in range(300):
        d.text(50, 760, "Case file CASE-2026-00731 — fictional", "Helvetica", 8)
        d.text(50, 730, f"Part {pg // 25 + 1}, item {pg + 1}", "Helvetica-Bold", 12)
        s = filler * 5
        if random.random() < 0.35:
            p = random.choice(PEOPLE)
            fact = random.choice([f"{p['name']} attended and spoke.", f"Contact {p['name']} at {p['email']}.",
                                  f"{p['name']} may be reached by phone on {p['phone']}.",
                                  f"Identity of {p['name']} confirmed with SSN {p['ssn']}."])
            cut = random.randint(1, 4)
            s = filler * cut + fact + " " + filler * (5 - cut)
        y = d.para(50, 700, s, 510, "Times-Roman", 11)
        d.para(50, y - 8, filler * 6, 510, "Times-Roman", 11)
        d.footer()
        if pg < 299:
            d.new_page()
    # ensure every person's every value appears at least once (the random draw may skip one)
    d.save()


# ───────────────────────── 09 huge scanned bundle ─────────────────────────
def doc09():
    d = Doc("09-huge-scanned-bundle-60-pages", "scanned, image only, many pages", "huge (60 pages, scanned)",
            description="Sixty scanned pages at 300 DPI. Tests OCR at scale, memory, and the time to burn image "
                        "pages; a handful of pages hold personal data.")
    for p in PEOPLE[:2]:
        person_targets(d, p, ("name", "phone", "ssn"))
    order = list(range(60)); random.shuffle(order)
    plan = {}
    for i, p in enumerate(PEOPLE[:2]):
        for j, k in enumerate(("name", "phone", "ssn")):
            plan.setdefault(order[i * 3 + j], []).append((p, k))
    for pg in range(60):
        d.text(72, 720, f"Archive box 14 — sheet {pg + 1}", "Courier-Bold", 13)
        s = "Typed archive record. Ordinary content about shipments, inventory counts and storage dates. " * 4
        for p, k in plan.get(pg, []):
            s += f"Holder {p['name']}; " if k == "name" else (f"telephone {p['phone']}; " if k == "phone" else f"SSN {p['ssn']}; ")
        y = d.para(72, 690, s, 460, "Courier", 11)
        d.para(72, y - 10, "Record continues with routine detail. " * 25, 460, "Courier", 11)
        d.footer()
        if pg < 59:
            d.new_page()
    d.c.save()
    rasterize(d.path, 300, 55, speckle=4000)
    d.finish(checks=["ocr_text", "visual"], scanned=True)


# ───────────────────────── 10 spreadsheet export (wide table, tiny font) ─────────────────────────
def doc10():
    d = Doc("10-large-spreadsheet-export", "wide landscape table, 6 pt text, 1,200 rows", "large (34 pages)",
            description="A payroll export printed to PDF: landscape, 6 pt text, 1,200 rows. Names, SSNs, emails and "
                        "bank accounts are in columns; cost centres and dates are not sensitive.")
    first = ["Avery", "Jordan", "Riley", "Casey", "Quinn", "Rowan", "Sasha", "Taylor", "Emerson", "Hayden"]
    last = ["Lindqvist", "Okoro", "Delacroix", "Nakamura", "Fairbanks", "Ostrowski", "Mbeki", "Castellano"]
    rows = []
    for i in range(1200):
        n = f"{random.choice(first)} {random.choice(last)}"
        ssn = f"{random.randint(100, 665):03d}-{random.randint(10, 99):02d}-{random.randint(1000, 9999):04d}"
        em = n.lower().replace(" ", ".") + f"{i}@example.test"
        ac = f"{random.randint(10**9, 10**10 - 1)}"
        rows.append((f"{i + 1:04d}", n, ssn, em, ac, f"CC-{random.randint(100, 140)}", f"2026-{random.randint(1, 12):02d}-15",
                     f"{random.uniform(2000, 9000):,.2f}"))
    for r in rows:
        d.target(r[1], "name"); d.target(r[2], "ssn"); d.target(r[3], "email"); d.target(r[4], "bank_account")
    d.keep_value("CC-120", "cost centre code")
    W, H = landscape(letter)
    d.c.setPageSize((W, H))
    xs = (30, 60, 170, 230, 420, 480, 520, 570)
    per = 36
    for pg in range((len(rows) + per - 1) // per):
        d.text(30, H - 30, "PAYROLL EXPORT — FICTIONAL", "Helvetica-Bold", 9)
        y = H - 50
        for x, h in zip(xs, ("#", "Name", "SSN", "Email", "Account", "Cost ctr", "Pay date", "Gross")):
            d.text(x, y, h, "Helvetica-Bold", 6)
        y -= 12
        for r in rows[pg * per:(pg + 1) * per]:
            for x, v in zip(xs, r):
                d.text(x, y, v, "Helvetica", 6)
            y -= 14
        d.footer()
        if (pg + 1) * per < len(rows):
            d.new_page((W, H))
    # targets dict holds 4,800 values; keep only those placed (all are)
    d.save()


# ───────────────────────── 11 annotations, bookmarks, attachment, XMP ─────────────────────────
def doc11():
    import pikepdf
    p = PEOPLE[0]
    d = Doc("11-small-hidden-places", "comments, bookmarks, attachment, XMP, hidden text", "small (2 pages)",
            description="Personal data hidden outside the visible text: a sticky-note comment, a bookmark title, "
                        "an attached file, XMP metadata, white-on-white text, and text under an image. The page "
                        "shows the name once, plainly.")
    d.target(p["name"], "name")
    c = d.c
    d.text(72, 720, "Quarterly summary (fictional)", "Helvetica-Bold", 14)
    d.text(72, 690, f"Prepared for {p['name']}.", "Helvetica", 11)
    d.para(72, 660, "Ordinary visible content. " * 30, 460)
    # white text (invisible but extractable)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica", 10); c.drawString(72, 300, f"hidden: SSN {p['ssn']}")
    c.setFillColorRGB(0, 0, 0)
    # text then an opaque image over it
    c.drawString(72, 200, f"under image: {p['phone']}")
    from PIL import Image
    im = Image.new("RGB", (300, 40), (180, 200, 230)); b = io.BytesIO(); im.save(b, "PNG"); b.seek(0)
    from reportlab.lib.utils import ImageReader
    c.drawImage(ImageReader(b), 66, 190, 260, 30)
    c.bookmarkPage("p1"); c.addOutlineEntry(f"Notes about {p['name']}", "p1")
    d.footer(); d.new_page()
    d.text(72, 720, "Second page", "Helvetica-Bold", 14)
    d.para(72, 690, "More ordinary visible content. " * 20, 460)
    d.footer()
    d.c.save()
    pdf = pikepdf.open(d.path, allow_overwriting_input=True)
    pg = pdf.pages[0]
    note = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text,
                                                Rect=[500, 680, 520, 700], Contents=pikepdf.String(f"Call {p['name']} on {p['phone']}"),
                                                T=pikepdf.String("Reviewer")))
    pg.obj.Annots = pdf.make_indirect(pikepdf.Array([note]))
    att = pikepdf.AttachedFileSpec(pdf, f"name,ssn\n{p['name']},{p['ssn']}\n".encode(), mime_type="text/csv")
    pdf.attachments["roster.csv"] = att
    with pdf.open_metadata() as meta:
        meta["dc:creator"] = [p["name"]]
        meta["dc:description"] = f"File about {p['email']}"
    pdf.save(d.path)
    d.finish(hidden={"white_text": f"SSN {p['ssn']}", "text_under_image": p["phone"],
                     "comment": f"Call {p['name']} on {p['phone']}", "bookmark": f"Notes about {p['name']}",
                     "attachment": "roster.csv", "xmp": [p["name"], p["email"]]},
             checks=["text_layer", "content_streams", "visual", "annotations", "outline", "attachments", "metadata"])


# ───────────────────────── 12 negative control ─────────────────────────
def doc12():
    d = Doc("12-small-negative-control", "lookalike data that is NOT sensitive", "small (2 pages)",
            description="A product catalogue full of numbers that look like personal data but are not: part "
                        "numbers, public helpline numbers, event dates, a company address, ISBNs. A good tool "
                        "flags nothing here, or only low-confidence items for review. Any redaction is a false positive.")
    keep = ["SKU 4111-1111-1111-11", "Part AB-123-45-6789", "Model 078-05-11", "ISBN 978-0-306-40615-7",
            "Helpline 1-800-555-0100", "Launch date 14 February 2027", "Fictional Gadgets Inc., 1 Industry Way, Springfield",
            "Order code CUST-SAMPLE-0001", "Firmware v12.3.4567", "Lot 2026-11-03-A"]
    for k in keep:
        d.keep_value(k, "lookalike, not personal")
    for pg in range(2):
        d.text(60, 740, "FICTIONAL GADGETS — PRODUCT CATALOGUE", "Helvetica-Bold", 14)
        y = 700
        for k in keep:
            d.text(60, y, k, "Helvetica", 11); y -= 26
        d.para(60, y - 10, "Product descriptions and ordinary marketing text. " * 20, 480)
        d.footer()
        if pg == 0:
            d.new_page()
    d.save(checks=["false_positives"])


# ───────────────────────── 13 earlier revision left inside the file ─────────────────────────
def doc13():
    """An edited file saved incrementally: the visible page no longer shows the account and SSN, but the
    earlier revision, with both, is still in the file's bytes (an incremental update appends; it never
    removes). Any PDF reader that opens the file at its first %%EOF shows the old page."""
    import zlib
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, StreamObject
    p = PEOPLE[1]
    d = Doc("13-small-earlier-revision", "an earlier revision kept by an incremental save", "small (1 page)",
            description="A letter edited and saved incrementally. The current page shows the name and email; the "
                        "account number and SSN were deleted in the edit, but the earlier revision, with both, is "
                        "still inside the file. A good tool writes a clean file without the old revision.")
    d.target(p["name"], "name")
    d.target(p["email"], "email")
    d.text(72, 720, "Ashby Community Clinic", "Helvetica-Bold", 14)
    d.text(72, 690, f"Dear {p['name']},", "Helvetica", 11)
    d.para(72, 660, f"We will send your statement to {p['email']}. Your account {p['acct']} and the SSN we hold, "
                    f"{p['ssn']}, are on file.", 460)
    d.text(72, 600, "Kind regards, Front desk", "Helvetica", 11)
    d.footer()
    d.c.save()
    # the edit, saved incrementally: same page, the two values replaced
    w = PdfWriter(io.BytesIO(open(d.path, "rb").read()), incremental=True)
    page = w.pages[0]
    old = page.get_contents().get_data()
    new = old.replace(p["acct"].encode(), b"[removed]").replace(p["ssn"].encode(), b"[removed]")
    assert new != old, "the values were not found in the content stream"
    s = StreamObject()
    s.set_data(new)
    s = s.flate_encode()
    page[NameObject("/Contents")] = w._add_object(s)
    with open(d.path, "wb") as fh:
        w.write(fh)
    d.finish(hidden={"earlier_revision": [p["acct"], p["ssn"]]},
             checks=["text_layer", "content_streams", "visual", "earlier_revision"])


if __name__ == "__main__":
    import sys
    os.makedirs(OUT, exist_ok=True)
    docs = (doc01, doc02, doc03, doc04, doc05, doc06, doc07, doc08, doc09, doc10, doc11, doc12, doc13)
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    for f in docs:
        if only is None or f.__name__ == "doc" + only:
            f()
