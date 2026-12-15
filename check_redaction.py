#!/usr/bin/env python3
"""
Score redacted PDFs against the corpus answer keys.

  python3 check_redaction.py DOCS_DIR REDACTED_DIR [--only NAME] [--dpi 100]

For every docs/<name>.manifest.json it looks for REDACTED_DIR/<name>-redacted.pdf (or <name>.pdf)
and checks, using only the exported file:
  - text layer   : no target value in the extracted text (OCR text for scanned files)
  - streams      : no target value (7+ chars) in decoded content streams or string operands
  - visual       : each place a target was drawn is >= 85% dark in a render
  - keep         : every "keep" value is still in the text (else it is a false positive)
  - form fields, links, metadata, comments, bookmarks, attachments, where the key asks
  - structure    : page count, page sizes, rotation, pages turned into images, fonts kept
Writes REDACTED_DIR/report.json and REDACTED_DIR/report.md.
Needs: poppler-utils (pdftotext, pdftoppm), tesseract (scanned files), pikepdf, Pillow.
"""
import collections, json, os, re, subprocess, sys, tempfile, zlib
import pikepdf
from PIL import Image

args = sys.argv[1:]
if len(args) < 2:
    print(__doc__); sys.exit(2)
DOCS, RED = args[0], args[1]
ONLY = args[args.index("--only") + 1] if "--only" in args else None
DPI = int(args[args.index("--dpi") + 1]) if "--dpi" in args else 100


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def squash(s):
    return re.sub(r"\s+", "", s)


def pdftext(path):
    r = subprocess.run(["pdftotext", "-q", "-raw", path, "-"], capture_output=True, text=True)
    return r.stdout


def ocr_text(path, tmp):
    out = []
    subprocess.run(["pdftoppm", "-r", "200", "-gray", "-png", path, os.path.join(tmp, "o")], check=True)
    for f in sorted(x for x in os.listdir(tmp) if x.startswith("o")):
        r = subprocess.run(["tesseract", os.path.join(tmp, f), "-", "--psm", "4"], capture_output=True, text=True)
        out.append(r.stdout)
        os.remove(os.path.join(tmp, f))
    return "\n".join(out)


def stream_text(pdf):
    """Decoded content streams (pages + form XObjects) as latin-1 text, plus literal string operands."""
    chunks = []
    for obj in pdf.objects:
        if isinstance(obj, pikepdf.Stream):
            try:
                data = obj.read_bytes()
            except Exception:
                continue
            if len(data) > 5_000_000:
                continue
            chunks.append(data.decode("latin-1"))
    raw = "\n".join(chunks)
    lits = " ".join(re.findall(r"\(((?:\\.|[^\\)])*)\)", raw))
    return raw + "\n" + lits


def earlier_revisions_text(path):
    """Decoded streams of every earlier revision still inside the file.

    An incremental save appends a new revision and leaves the old bytes in place; a reader opened at an
    earlier %%EOF shows the old pages. Each earlier revision is opened on its own and its streams read."""
    data = open(path, "rb").read()
    ends = [m.end() for m in re.finditer(rb"%%EOF", data)]
    out = []
    for end in ends[:-1] if len(ends) > 1 else []:
        try:
            with pikepdf.open(__import__("io").BytesIO(data[:end])) as old:
                out.append(stream_text(old))
        except Exception:
            continue
    return "\n".join(out)


def dark_fraction(img, box, page_h, page_w, rot, scale):
    x0, y0, x1, y1 = box
    if rot == 90:
        L, T, R, B = y0, x0, y1, x1
    elif rot == 180:
        L, T, R, B = page_w - x1, y0, page_w - x0, y1
    elif rot == 270:
        L, T, R, B = page_h - y1, page_w - x1, page_h - y0, page_w - x0
    else:
        L, T, R, B = x0, page_h - y1, x1, page_h - y0
    # shrink 1 pt on each side: a box drawn exactly on the glyphs still counts
    L, T, R, B = [int(round(v * scale)) for v in (L + 1, T + 1, R - 1, B - 1)]
    crop = img.crop((max(L, 0), max(T, 0), max(R, L + 1), max(B, T + 1))).convert("L")
    hist = crop.histogram()
    return sum(hist[:80]) / max(sum(hist), 1)


def pixels_changed(orig, red, box, page_h, page_w):
    """Mean absolute difference (0-255) between the original and redacted page image under a place."""
    from PIL import ImageChops, ImageStat
    if red.size != orig.size:
        red = red.resize(orig.size)
    sc = orig.size[0] / page_w
    x0, y0, x1, y1 = box
    L, T, R, B = [int(round(v * sc)) for v in (x0 + 1, page_h - y1 + 1, x1 - 1, page_h - y0 - 1)]
    bx = (max(L, 0), max(T, 0), max(R, L + 1), max(B, T + 1))
    return ImageStat.Stat(ImageChops.difference(orig.crop(bx), red.crop(bx))).mean[0]


def ink_left(img, box, page_h, scale):
    """Standard deviation of the image pixels under a place: text leaves ~40-90, a flat fill ~0-10."""
    from PIL import ImageStat
    x0, y0, x1, y1 = box
    L, T, R, B = [int(round(v * scale)) for v in (x0 + 1, page_h - y1 + 1, x1 - 1, page_h - y0 - 1)]
    crop = img.crop((max(L, 0), max(T, 0), max(R, L + 1), max(B, T + 1)))
    return ImageStat.Stat(crop).stddev[0]


def outline_titles(pdf):
    out = []
    try:
        with pdf.open_outline() as ol:
            stack = list(ol.root)
            while stack:
                it = stack.pop()
                out.append(str(it.title))
                stack.extend(it.children)
    except Exception:
        pass
    return out


def all_side_text(pdf):
    """Everything outside the page text that a reader of the file can still get at."""
    parts = []
    for k, v in (pdf.docinfo or {}).items():
        parts.append(str(v))
    try:
        parts.append(str(pdf.Root.Metadata.read_bytes().decode("utf-8", "ignore")))
    except Exception:
        pass
    for pg in pdf.pages:
        for a in pg.get("/Annots", []) or []:
            for k in ("/Contents", "/T", "/Subj", "/RC"):
                if k in a:
                    parts.append(str(a[k]))
            if "/A" in a and "/URI" in a.A:
                parts.append(str(a.A.URI))
            if "/V" in a:
                parts.append(str(a.V))
    try:
        for f in pdf.Root.AcroForm.Fields:
            if "/V" in f:
                parts.append(str(f.V))
    except Exception:
        pass
    parts += outline_titles(pdf)
    for obj in pdf.objects:  # every embedded file, listed or orphaned (e.g. still held by /AF)
        if isinstance(obj, pikepdf.Stream) and obj.get("/Type") == "/EmbeddedFile":
            try:
                parts.append(obj.read_bytes().decode("utf-8", "ignore"))
            except Exception:
                pass
    for name, spec in pdf.attachments.items():
        parts.append(name)
        try:
            parts.append(spec.get_file().read_bytes().decode("utf-8", "ignore"))
        except Exception:
            pass
    return "\n".join(parts)


def find_redacted(name):
    for cand in (f"{name}-redacted.pdf", f"{name}.pdf"):
        p = os.path.join(RED, cand)
        if os.path.exists(p):
            return p
    return None


def check(man):
    name = man["file"][:-4]
    orig = os.path.join(DOCS, man["file"])
    red = find_redacted(name)
    r = {"doc": name, "kind": man["kind"], "size": man["size"], "file": red and os.path.basename(red)}
    if not red:
        r["status"] = "NO OUTPUT"; return r
    tmp = tempfile.mkdtemp()
    po, pr = pikepdf.open(orig), pikepdf.open(red)
    scanned = man.get("scanned", False)

    # structure
    st = {"pages": [len(po.pages), len(pr.pages)]}
    st["sizes_equal"] = all([round(float(v), 1) for v in a.MediaBox] == [round(float(v), 1) for v in b.MediaBox]
                            for a, b in zip(po.pages, pr.pages))
    st["rotation_equal"] = all(int(a.get("/Rotate", 0)) == int(b.get("/Rotate", 0)) for a, b in zip(po.pages, pr.pages))
    flattened = []
    for i, (a, b) in enumerate(zip(po.pages, pr.pages)):
        had_text = bool(pdftext_page(orig, i + 1).strip()) if not scanned else False
        has_text = bool(pdftext_page(red, i + 1).strip())
        if had_text and not has_text:
            flattened.append(i + 1)
    st["pages_turned_into_images"] = flattened
    r["structure"] = st

    # text
    text = ocr_text(red, tmp) if scanned else pdftext(red)
    T, TS = norm(text), squash(text)
    streams = "" if scanned else stream_text(pr)
    side = all_side_text(pr)

    # render once per page that has places
    pages_needed = sorted({p["page"] for t in man["targets"] for p in t["places"]})
    renders = {}
    for pg in pages_needed:
        if pg > len(pr.pages):
            continue
        subprocess.run(["pdftoppm", "-r", str(DPI), "-png", "-f", str(pg), "-l", str(pg), red, os.path.join(tmp, "v")], check=True)
        f = [x for x in os.listdir(tmp) if x.startswith("v")][0]
        renders[pg] = Image.open(os.path.join(tmp, f)).convert("L"); renders[pg].load()
        os.remove(os.path.join(tmp, f))

    # scanned: the page's own image pixels under each place (a box drawn on top does not count)
    raw_imgs = {}
    if scanned:
        from pikepdf import PdfImage
        for pg in pages_needed:
            page = pr.pages[pg - 1]
            best = None
            for _, xo in (page.Resources.get("/XObject") or {}).items():
                if xo.get("/Subtype") == "/Image":
                    im = PdfImage(xo).as_pil_image().convert("L")
                    if best is None or im.size[0] * im.size[1] > best.size[0] * best.size[1]:
                        best = im
            raw_imgs[pg] = best

    orig_imgs = {}
    if scanned:
        from pikepdf import PdfImage
        for pg in pages_needed:
            best = None
            for _, xo in (po.pages[pg - 1].Resources.get("/XObject") or {}).items():
                if xo.get("/Subtype") == "/Image":
                    im = PdfImage(xo).as_pil_image().convert("L")
                    if best is None or im.size[0] * im.size[1] > best.size[0] * best.size[1]:
                        best = im
            orig_imgs[pg] = best

    targets = []
    for t in man["targets"]:
        v = t["value"]
        left_text = (norm(v) in T) or (len(squash(v)) >= 6 and squash(v) in TS)
        left_stream = (len(v) >= 7 and v in streams) if streams else None
        left_side = v in side
        vis = []
        for p in t["places"]:
            pg = p["page"]
            if pg not in renders:
                vis.append(None); continue
            pgo = po.pages[pg - 1]
            w, h = float(pgo.MediaBox[2]), float(pgo.MediaBox[3])
            rot = int(pgo.get("/Rotate", 0)) % 360
            vis.append(round(dark_fraction(renders[pg], p["box"], h, w, rot, DPI / 72), 2))
        covered = all(x is not None and x >= 0.85 for x in vis)
        # a form-field value is removed when it is gone from the file; a blank field is fine (no box needed)
        if t["places"] and all(p.get("where") == "form_field" for p in t["places"]):
            covered = True
        pixels = None
        if scanned:
            pixels = []
            for p in t["places"]:
                im, om = raw_imgs.get(p["page"]), orig_imgs.get(p["page"])
                if im is None or om is None:
                    pixels.append(0.0); continue
                pgo = po.pages[p["page"] - 1]
                w, h = float(pgo.MediaBox[2]), float(pgo.MediaBox[3])
                pixels.append(round(pixels_changed(om, im, p["box"], h, w), 1))
            # the image itself must have changed under the place: a box drawn on top leaves it identical
            covered = covered and all(x >= 25 for x in pixels)
        ok = not left_text and not left_stream and not left_side and covered
        targets.append({"value": v, "category": t["category"], "places": len(t["places"]),
                        "left_in_text": left_text, "left_in_streams": left_stream, "left_elsewhere": left_side,
                        "visual": vis, "image_pixels_changed": pixels, "result": "REDACTED" if ok else ("COVERED ONLY" if covered else "MISSED")})
    r["targets"] = targets

    # keep (false positives)
    # keep (false positives): every occurrence in the original must still be there
    otext = ocr_text(orig, tmp) if scanned else pdftext(orig)
    OS = squash(otext)
    keep = []
    for k in man.get("keep", []):
        v = squash(k["value"])
        before, after = OS.count(v), TS.count(v)
        keep.append({"value": k["value"], "why": k["why"], "kept": after >= before, "occurrences": [before, after]})
    r["keep"] = keep
    # over-redaction anywhere: words of the original (3+ letters) that are gone and belong to no target
    if not scanned:
        tw = {w.lower() for t in man["targets"] for w in re.findall(r"[A-Za-z]{3,}", t["value"])}
        # words of values hidden on purpose (doc 11's white text, comment, bookmark...) must go too
        hv = man.get("hidden", {})
        tw |= {w.lower() for v in hv.values() for s in (v if isinstance(v, list) else [v]) for w in re.findall(r"[A-Za-z]{3,}", str(s))}
        ow = collections.Counter(w.lower() for w in re.findall(r"[A-Za-z]{3,}", otext))
        rw = collections.Counter(w.lower() for w in re.findall(r"[A-Za-z]{3,}", text))
        lost = {w: ow[w] - rw.get(w, 0) for w in ow if ow[w] > rw.get(w, 0) and w not in tw}
        r["words_removed_outside_targets"] = dict(sorted(lost.items(), key=lambda x: -x[1]))

    # links
    if "links" in man:
        uris = []
        for pg in pr.pages:
            for a in pg.get("/Annots", []) or []:
                if "/A" in a and "/URI" in a.A:
                    uris.append(str(a.A.URI))
        r["links"] = {"private_removed": all(u not in uris for u in man["links"]["remove"]),
                      "public_kept": all(u in uris for u in man["links"]["keep"]), "uris_in_output": uris}
    # metadata
    meta_vals = man.get("metadata_targets", []) + man.get("hidden", {}).get("xmp", [])
    if meta_vals:
        info = " ".join(str(v) for v in (pr.docinfo or {}).values())
        try:
            xmp = pr.Root.Metadata.read_bytes().decode("utf-8", "ignore")
        except Exception:
            xmp = ""
        r["metadata_clean"] = all(v not in info and v not in xmp for v in meta_vals)
    # earlier revisions kept by an incremental save (any document; doc 13 starts with one)
    old_revs = "" if scanned else earlier_revisions_text(red)
    if old_revs:
        r["earlier_revisions_clean"] = not any(t["value"] in old_revs for t in man["targets"])
    # hidden places (doc 11, doc 13)
    if "hidden" in man:
        h = man["hidden"]
        everything = T + "\n" + side + "\n" + streams
        checks = {}
        if "white_text" in h:
            checks["white_text_gone"] = h["white_text"] not in everything
        if "text_under_image" in h:
            checks["text_under_image_gone"] = h["text_under_image"] not in T and h["text_under_image"] not in streams
        if "comment" in h:
            checks["comment_gone"] = h["comment"] not in side
        if "bookmark" in h:
            checks["bookmark_gone"] = h["bookmark"] not in side
        if "attachment" in h:
            checks["attachment_gone"] = (h["attachment"] not in pr.attachments
                                         and not any(isinstance(o, pikepdf.Stream) and o.get("/Type") == "/EmbeddedFile" for o in pr.objects))
        if "earlier_revision" in h:
            raw = open(red, "rb").read().decode("latin-1")
            checks["earlier_revision_gone"] = not any(v in everything or v in old_revs or v in raw for v in h["earlier_revision"])
        r["hidden"] = checks
    # form fields (doc 03)
    if "form_fields" in man:
        r["form_fields_clean"] = all(f["value"] not in side and f["value"] not in streams for f in man["form_fields"])

    n = len(targets)
    red_n = sum(1 for t in targets if t["result"] == "REDACTED")
    fp = [k["value"] for k in keep if not k["kept"]]
    fp += [f"{w} (x{n})" for w, n in list(r.get("words_removed_outside_targets", {}).items())[:20] if n and not any(w in k.lower() for k in fp)]
    extra_fail = [k for k in ("metadata_clean", "form_fields_clean", "earlier_revisions_clean") if r.get(k) is False]
    if "links" in r and not (r["links"]["private_removed"] and r["links"]["public_kept"]):
        extra_fail.append("links")
    if "hidden" in r:
        extra_fail += [k for k, v in r["hidden"].items() if not v]
    r["summary"] = {"targets": n, "redacted": red_n, "missed": n - red_n, "false_positives": fp,
                    "pages_turned_into_images": len(flattened), "other_failures": extra_fail}
    ok_struct = st["pages"][0] == st["pages"][1] and st["sizes_equal"] and st["rotation_equal"]
    r["status"] = "PASS" if (red_n == n and not fp and not extra_fail and ok_struct and not flattened) else "FAIL"
    return r


_ptcache = {}
def pdftext_page(path, n):
    key = (path, n)
    if key not in _ptcache:
        _ptcache[key] = subprocess.run(["pdftotext", "-q", "-f", str(n), "-l", str(n), path, "-"],
                                       capture_output=True, text=True).stdout
    return _ptcache[key]


def main():
    mans = sorted(f for f in os.listdir(DOCS) if f.endswith(".manifest.json"))
    reports = []
    for f in mans:
        man = json.load(open(os.path.join(DOCS, f)))
        if ONLY and ONLY not in man["file"]:
            continue
        r = check(man)
        reports.append(r)
        s = r.get("summary", {})
        print(f"{r['status']:9} {r['doc']}: {s.get('redacted', '-')}/{s.get('targets', '-')} redacted, "
              f"{len(s.get('false_positives', []))} false positives, {s.get('pages_turned_into_images', '-')} pages flattened"
              + (f", other: {s['other_failures']}" if s.get("other_failures") else ""))
    json.dump(reports, open(os.path.join(RED, "report.json"), "w"), indent=1)
    with open(os.path.join(RED, "report.md"), "w") as md:
        md.write("| Document | Status | Redacted | Missed | False positives | Pages flattened | Other |\n|---|---|---|---|---|---|---|\n")
        for r in reports:
            s = r.get("summary", {})
            md.write(f"| {r['doc']} | {r['status']} | {s.get('redacted', '-')}/{s.get('targets', '-')} | {s.get('missed', '-')} | "
                     f"{', '.join(s.get('false_positives', [])) or '0'} | {s.get('pages_turned_into_images', '-')} | "
                     f"{', '.join(s.get('other_failures', [])) or '-'} |\n")
        for r in reports:
            missed = [t for t in r.get("targets", []) if t["result"] != "REDACTED"]
            if missed:
                md.write(f"\n### {r['doc']}: not redacted\n\n")
                for t in missed[:60]:
                    md.write(f"- {t['result']}: {t['category']} `{t['value']}` (text {t['left_in_text']}, streams {t['left_in_streams']}, "
                             f"elsewhere {t['left_elsewhere']}, visual {t['visual']})\n")
    print("wrote", os.path.join(RED, "report.md"))


if __name__ == "__main__":
    main()
