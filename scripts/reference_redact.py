"""
Two reference outputs that prove the checker tells good from bad:
  good/  true redaction from the answer key (PyMuPDF apply_redactions, metadata, comments,
         bookmarks, attachments, form values and private links removed)  -> should PASS
  cover/ black rectangles drawn over the same places, nothing removed       -> should FAIL
"""
import json, os, sys
import pymupdf

DOCS, OUT = sys.argv[1], sys.argv[2]
os.makedirs(os.path.join(OUT, "good"), exist_ok=True)
os.makedirs(os.path.join(OUT, "cover"), exist_ok=True)

for f in sorted(os.listdir(DOCS)):
    if not f.endswith(".manifest.json"):
        continue
    m = json.load(open(os.path.join(DOCS, f)))
    name = m["file"][:-4]
    for mode in ("good", "cover"):
        doc = pymupdf.open(os.path.join(DOCS, m["file"]))
        by_page = {}
        for t in m["targets"]:
            for p in t["places"]:
                by_page.setdefault(p["page"], []).append(p["box"])
        for pno, boxes in by_page.items():
            page = doc[pno - 1]
            h = page.mediabox.height
            for x0, y0, x1, y1 in boxes:
                r = pymupdf.Rect(x0 - 1, h - y1 - 1, x1 + 1, h - y0 + 1)  # unrotated, top-left origin
                if mode == "good":
                    page.add_redact_annot(r, fill=(0, 0, 0))
                else:
                    page.draw_rect(r, color=(0, 0, 0), fill=(0, 0, 0))
            if mode == "good":
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)
        if mode == "good":
            remove_uris = set(m.get("links", {}).get("remove", []))
            for page in doc:
                for l in page.get_links():
                    if l.get("uri") in remove_uris:
                        page.delete_link(l)
                for a in list(page.annots() or []):
                    if a.type[1] == "Text":
                        page.delete_annot(a)
                for w in list(page.widgets() or []):
                    page.delete_widget(w)
            doc.set_metadata({})
            doc.del_xml_metadata()
            doc.set_toc([])
            for n in doc.embfile_names():
                doc.embfile_del(n)
            hid = m.get("hidden")
            if hid and "white_text" in hid:  # white text and text under an image: remove the whole line
                page = doc[0]
                for s in (hid["white_text"], hid["text_under_image"]):
                    for r in page.search_for(s):
                        page.add_redact_annot(r, fill=False)
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
        dst = os.path.join(OUT, mode, name + "-redacted.pdf")
        doc.save(dst, garbage=4, deflate=True)
        if mode == "good":
            import pikepdf
            p = pikepdf.open(dst, allow_overwriting_input=True)
            if "/AF" in p.Root:  # the attachment list PyMuPDF leaves behind
                del p.Root.AF
            p.remove_unreferenced_resources(); p.save(dst)
    print("done", name)
