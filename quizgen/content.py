"""Text extraction, cleaning and topic splitting."""
import io, re

def extract(name, data):
    ext = name.lower().rsplit(".", 1)[-1]
    try:
        if ext == "txt":
            return data.decode("utf-8", errors="replace")
        if ext == "pdf":
            from pypdf import PdfReader
            return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
        if ext == "docx":
            from docx import Document
            return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
        if ext == "pptx":
            from pptx import Presentation
            return "\n".join(sh.text_frame.text for sl in Presentation(io.BytesIO(data)).slides
                             for sh in sl.shapes if sh.has_text_frame)
    except Exception:
        raise ValueError("This file could not be read. It may be damaged or password-protected.")
    raise ValueError("Unsupported file type. Upload PDF, DOCX, PPTX or TXT.")

def split(text, limit=3000):
    sections, topic, buf = [], "Introduction", []
    def flush():
        body = re.sub(r"\s+", " ", " ".join(buf)).strip()
        if body:
            sections.append({"topic": topic, "text": body})
        buf.clear()
    for line in map(str.strip, text.splitlines()):
        words = line.split()
        heading = line.startswith("#") or (0 < len(words) <= 8 and line[0].isupper()
                                           and line[-1] not in ".,;?!")
        if heading:
            flush()
            topic = line.lstrip("# ").rstrip(":")
        elif line:
            buf.append(line)
            if sum(map(len, buf)) > limit and line[-1] in ".?!":
                flush()
    flush()
    return sections

def load(file, pasted):
    if file and file.filename:
        text = extract(file.filename, file.read())
        if not text.strip():
            raise ValueError("No text found. Scanned PDFs need OCR first.")
    else:
        text = pasted
    sections = split(text)
    if sum(len(s["text"].split()) for s in sections) < 40:
        raise ValueError("Add more material: at least 40 words of full sentences are needed.")
    return sections
