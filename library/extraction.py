"""Reading the text out of an uploaded file and splitting it into chunks (LIB-2, #22).

ADR-0006 chose one seam, `extract_text(file_kind, data)`, so a parser can be replaced without
touching a caller, and ADR-0010 replaced its TypeScript libraries with the Python ones used here:
pypdf, python-docx and python-pptx. Each format's reader is a small private function behind that
seam; nothing outside this module imports a parser.

The text becomes ordered `MaterialChunk` rows, which is what retrieval scores (ADR-0004) and what
the tutor is answered from. A material with no chunks is invisible to the tutor, so extraction is
the difference between a file being *stored* and a file being *useful*.

**Hostile input is the normal case.** These parsers read files a student uploaded, so every one of
them is wrapped: any failure becomes `ExtractionFailed` with a sentence a person can read, and the
material is marked `failed` rather than taking down the request. The caps below bound how much work
a single file can cause.

What is deliberately not here: OCR. A scanned PDF is images, so it yields no text and is marked
failed with that explanation (ADR-0006). There is also no wall-clock timeout - see `MAX_PAGES`.
"""

import io
import logging

from django.db import transaction

from library.models import ExtractionStatus, FileKind, MaterialChunk

log = logging.getLogger(__name__)

# How many pages, slides or paragraphs are read from one file.
#
# ADR-0006 asked for "a size limit and a timeout so a malformed file cannot stall the server". The
# size limit is upstream, in uploads.MAX_BYTES. These caps stand in for the timeout, which is the
# honest position rather than a pretend one: a parser stuck inside a C extension cannot be
# interrupted by a signal on Windows, and a thread blocked in C code cannot be killed, so an
# in-process timeout would leak the thread it was meant to abandon. Bounding the work instead means
# a 25 MB file with a million tiny pages cannot ask for a million page reads.
MAX_PAGES = 400

# The most text taken from one file. A 25 MB file of dense text is far more than a tutor needs, and
# every character of it would otherwise become chunks that retrieval scans on every question.
MAX_CHARS = 400_000

# Target size of one chunk. Big enough to hold an idea with its context, small enough that six of
# them (retrieval.MAX_PASSAGES) leave room for the conversation in the prompt.
CHUNK_CHARS = 1200


class ExtractionFailed(Exception):
    """The file's text could not be read, with a reason written for a person."""


def _truncate(parts: list[str]) -> str:
    """Join the pieces read so far, stopping at MAX_CHARS."""
    text = "\n\n".join(part.strip() for part in parts if part and part.strip())
    return text[:MAX_CHARS]


def _text_from_pdf(data: bytes) -> str:
    """Every page's text, in order.

    There is a second PDF reader in tutor_chat/attachments.py, deliberately not shared: that module
    belongs to the Streamlit service, which must not import Django (ADR-0011). Both are a dozen
    lines around pypdf, and one import would couple the two services together to save them.
    """
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(data))
    return _truncate([page.extract_text() or "" for page in reader.pages[:MAX_PAGES]])


def _text_from_docx(data: bytes) -> str:
    """Paragraphs and table cells, in document order.

    Tables are read, not skipped, and that is load-bearing rather than thorough: the kind of
    document students share - a cheat sheet, a formula table, a comparison of complexities - keeps
    its content in a table, and a paragraphs-only reader returns almost nothing for it.
    """
    import docx

    document = docx.Document(io.BytesIO(data))

    parts = [paragraph.text for paragraph in document.paragraphs[:MAX_PAGES]]
    for table in document.tables:
        for row in table.rows:
            # One row per line, cells separated, so a table reads as a table rather than as a
            # column of loose words.
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))

    return _truncate(parts)


def _text_from_pptx(data: bytes) -> str:
    """Every slide's text, slide by slide, including the speaker notes.

    Notes are included because that is often where the explanation lives: a slide says
    "O(n log n)" and the note says why.
    """
    import pptx

    presentation = pptx.Presentation(io.BytesIO(data))

    parts = []
    for slide in list(presentation.slides)[:MAX_PAGES]:
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame
            if notes is not None and notes.text.strip():
                parts.append(notes.text)

    return _truncate(parts)


_READERS = {
    FileKind.PDF: _text_from_pdf,
    FileKind.DOCX: _text_from_docx,
    FileKind.PPTX: _text_from_pptx,
}

# What to say when a format yielded nothing. A PDF of scanned pages is the common case and deserves
# its own sentence; the others are more likely to be genuinely empty.
_NO_TEXT = {
    FileKind.PDF: (
        "No text could be read from that PDF. Scanned pages are images, so the words cannot be "
        "read yet - a PDF with selectable text works."
    ),
    FileKind.DOCX: "That Word document has no text in it.",
    FileKind.PPTX: "That presentation has no text on its slides.",
}


def extract_text(file_kind: str, data: bytes) -> str:
    """The file's text. Raises `ExtractionFailed` with a reason if there is none to read.

    Raising rather than returning an empty string is the point: "this file is scanned images" and
    "this file is blank" need different messages, and a silently empty document would leave a
    material marked indexed with nothing in it.
    """
    reader = _READERS.get(file_kind)
    if reader is None:
        raise ExtractionFailed(f"There is no reader for {file_kind} files.")

    if not data:
        raise ExtractionFailed("That file is empty.")

    try:
        text = reader(data)
    except Exception as exc:  # noqa: BLE001 - a student's file failing to parse is not our crash
        raise ExtractionFailed(f"That file could not be read ({type(exc).__name__}).") from exc

    if not text.strip():
        raise ExtractionFailed(_NO_TEXT.get(file_kind, "No text could be read from that file."))

    return text


def chunk_text(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Split text into ordered chunks of about `size` characters, on paragraph boundaries.

    Paragraphs are kept whole wherever they fit, so a chunk is a passage someone could read rather
    than an arbitrary slice. A single paragraph longer than `size` - a wall of text with no blank
    lines, which a PDF often produces - is split on whitespace so no chunk is unbounded.

    No overlap between chunks. Overlap exists to stop an embedding losing the sentence that
    straddles a boundary; keyword scoring (ADR-0004) matches whole words anywhere in a chunk, so it
    would only duplicate text and inflate what retrieval scans.
    """
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

    chunks: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current.strip():
            chunks.append(current.strip())
        current = ""

    for paragraph in paragraphs:
        while len(paragraph) > size:
            # Break at the last space inside the budget, so a word is not cut in half. A paragraph
            # with no spaces at all (a base64 blob, say) falls back to a hard cut.
            head, _, tail = paragraph[:size].rpartition(" ")
            if not head:
                head, tail = paragraph[:size], paragraph[size:]
            else:
                tail = paragraph[len(head) + 1 :]
            flush()
            chunks.append(head.strip())
            paragraph = tail.strip()

        if not paragraph:
            continue
        if len(current) + len(paragraph) + 2 > size:
            flush()
        current = f"{current}\n\n{paragraph}" if current else paragraph

    flush()
    return chunks


def index_material(material) -> int:
    """Read the material's file, chunk its text, and mark it indexed. Returns the chunk count.

    Raises `ExtractionFailed` if there is no text to index; the material is left as it was, so the
    caller decides whether that is a failure to record or one to retry.

    Safe to run again on a material that already has chunks: the old ones are replaced, so a
    re-index after a parser improvement does not leave two copies to retrieve from.
    """
    from library import uploads

    storage = uploads.material_storage()
    try:
        with storage.open(material.storage_key) as stored:
            data = stored.read()
    except (FileNotFoundError, OSError) as exc:
        raise ExtractionFailed("The stored file is missing, so its text cannot be read.") from exc

    chunks = chunk_text(extract_text(material.file_kind, data))
    if not chunks:
        raise ExtractionFailed("No text could be read from that file.")

    with transaction.atomic():
        MaterialChunk.objects.filter(material=material).delete()
        MaterialChunk.objects.bulk_create(
            [
                MaterialChunk(material=material, ordinal=ordinal, text=text, char_count=len(text))
                for ordinal, text in enumerate(chunks)
            ]
        )
        material.extraction_status = ExtractionStatus.INDEXED
        material.extraction_error = ""
        material.save(update_fields=["extraction_status", "extraction_error"])

    return len(chunks)


def try_index(material) -> bool:
    """Index the material, recording a failure rather than raising it. True if it was indexed.

    This is what an upload calls: a file that cannot be parsed must not fail the upload. The file is
    kept and listed, the material is marked `failed`, and the library shows that badge - the student
    can see their file arrived and that the tutor cannot read it.

    The reason goes to the log and to the row: the material's page (LIB-4) shows it to the student,
    with a request for a version the tutor can read.
    """
    try:
        count = index_material(material)
    except ExtractionFailed as exc:
        log.warning("Extraction failed for material %s (%s): %s", material.pk, material.title, exc)
        material.extraction_status = ExtractionStatus.FAILED
        material.extraction_error = str(exc)
        material.save(update_fields=["extraction_status", "extraction_error"])
        return False

    log.info("Indexed material %s (%s) into %s chunk(s)", material.pk, material.title, count)
    return True
