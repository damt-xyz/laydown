"""
Reading the input: files in, one clean document out.

Imposition wants a single PDF whose pages are upright, carry their boxes in the space
they are seen in, and have been through the preprocessors. :func:`prepare` produces
that, from one PDF or several, images included. Everything happens in memory; the files
on disk are only ever read.

Preparing is the expensive half of a preview and depends on far fewer settings than the
layout does, so :func:`prepare_key` says which jobs can share one prepared document.
"""

import os
from dataclasses import dataclass
from typing import Hashable, List, Optional

import fitz

from laydown.engine.data_model import Project
from laydown.engine.preprocessors import (
    apply_preprocessors, flatten_annotations_and_forms, make_bleed, normalise_rotation,
)

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")
#: Illustrator files saved with "Create PDF Compatible File" (the default) are PDFs.
PDF_EXTENSIONS = (".pdf", ".ai")
SUPPORTED_EXTENSIONS = PDF_EXTENSIONS + IMAGE_EXTENSIONS


class PasswordNeeded(ValueError):
    """The file is locked and no (or the wrong) password was given."""

    def __init__(self, path: str, wrong: bool = False):
        self.path, self.wrong = path, wrong
        name = os.path.basename(path)
        super().__init__(
            f"That password does not open '{name}'" if wrong
            else f"'{name}' is password-protected and cannot be imposed without its password")

    def __reduce__(self):  # keep it picklable: it crosses from the preview process
        return PasswordNeeded, (self.path, self.wrong)


def is_supported(path: str) -> bool:
    return path.lower().endswith(SUPPORTED_EXTENSIONS)


#: Files up to this size are read into memory and let go of. An open handle would stop
#: InDesign or Acrobat from saving a new version over the file while Laydown shows it.
_READ_INTO_MEMORY_UP_TO = 400 * 1024 * 1024


def _open_pdf(path: str) -> fitz.Document:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"File not found: {path}")
    if os.path.getsize(path) > _READ_INTO_MEMORY_UP_TO:
        return fitz.open(path, filetype="pdf")
    with open(path, "rb") as handle:
        return fitz.open("pdf", handle.read())


def open_file(path: str, password: str = "") -> fitz.Document:
    """One input file as a PDF document. The caller closes it."""
    lower = path.lower()
    if lower.endswith(IMAGE_EXTENSIONS):
        return _image_as_pdf(path)
    doc = _open_pdf(path) if lower.endswith(PDF_EXTENSIONS) else fitz.open(path)
    if doc.needs_pass and not doc.authenticate(password):
        doc.close()
        raise PasswordNeeded(path, wrong=bool(password))
    if doc.is_pdf and (doc.metadata or {}).get("encryption"):
        # Unlocked is not the same as decrypted: pages copied out of an unlocked file
        # into another one arrive scrambled. Continue with a decrypted copy in memory.
        try:
            return fitz.open("pdf", doc.tobytes(encryption=fitz.PDF_ENCRYPT_NONE))
        finally:
            doc.close()
    if not doc.is_pdf:
        try:
            return fitz.open("pdf", doc.convert_to_pdf())
        finally:
            doc.close()
    return doc


def _image_as_pdf(path: str) -> fitz.Document:
    """An image as one PDF page at its own physical size (its DPI tag, or 300)."""
    with fitz.open(path) as image:
        frames = []
        for page in image:
            info = page.get_image_info()
            width, height = page.rect.width, page.rect.height
            if info and info[0].get("xres", 0) <= 96:
                # No resolution, or a screen's: at 96 dpi a phone photo would be over a
                # metre wide. Print artwork is prepared at 300.
                width, height = info[0]["width"] * 72 / 300, info[0]["height"] * 72 / 300
            frames.append((width, height))
        pdf = fitz.open("pdf", image.convert_to_pdf())
    if all(abs(p.rect.width - w) < 0.5 for p, (w, _) in zip(pdf, frames)):
        return pdf
    out = fitz.open()
    try:
        for i, (width, height) in enumerate(frames):
            page = out.new_page(width=width, height=height)
            page.show_pdf_page(page.rect, pdf, i, keep_proportion=False)
    finally:
        pdf.close()
    return out


def open_source(project: Project) -> fitz.Document:
    """Every input file as one document, pages in order. The caller closes it."""
    paths = project.source_paths()
    if not paths:
        raise ValueError("No source PDF set")
    doc = open_file(paths[0], project.source_passwords.get(paths[0], ""))
    if len(paths) == 1:
        return doc
    try:
        for path in paths[1:]:
            with open_file(path, project.source_passwords.get(path, "")) as more:
                doc.insert_pdf(more)
    except Exception:
        doc.close()
        raise
    return doc


@dataclass(frozen=True)
class PageFacts:
    """
    What layout and preflight need to know about one page.

    Reading boxes out of a large document costs more than all the arithmetic done with
    them, and settings change far more often than pages do. The names match fitz.Page,
    so anything that only reads boxes accepts either.
    """
    rect: fitz.Rect
    mediabox: fitz.Rect
    cropbox: fitz.Rect
    trimbox: fitz.Rect
    bleedbox: fitz.Rect
    rotation: int = 0
    rotation_matrix: Optional[fitz.Matrix] = None

    @classmethod
    def of(cls, page: fitz.Page) -> "PageFacts":
        return cls(fitz.Rect(page.rect), page.mediabox, page.cropbox, page.trimbox,
                   page.bleedbox, page.rotation,
                   page.rotation_matrix if page.rotation else fitz.Matrix(1, 1))


@dataclass
class ExtraContent:
    """Annotations and form fields on one page of the input, before flattening."""
    annotations: int = 0
    fields: int = 0
    printable: bool = False


class Prepared:
    """A document ready to impose, with the facts about it that never change."""

    def __init__(self, doc: fitz.Document, extras: List[ExtraContent]):
        self.doc = doc
        self.facts: List[PageFacts] = [PageFacts.of(page) for page in doc]
        self.extras = extras

    def __len__(self) -> int:
        return len(self.facts)

    def close(self) -> None:
        if not self.doc.is_closed:
            self.doc.close()

    def __enter__(self) -> "Prepared":
        return self

    def __exit__(self, *_) -> None:
        self.close()


def _file_stamp(path: str) -> Hashable:
    try:
        info = os.stat(path)
        return path, info.st_mtime_ns, info.st_size
    except OSError:
        return path, 0, 0


def prepare_key(project: Project) -> Hashable:
    """Two projects with the same key can share one :class:`Prepared` document."""
    source = project.source
    return (
        tuple(_file_stamp(p) for p in project.source_paths()),
        tuple(sorted(project.source_passwords.items())),
        tuple(repr(step) for step in project.preprocessors if step.enabled),
        (source.bleed_mm, source.box) if source.make_bleed and source.bleed_mm > 0 else None,
    )


def is_printable_annot(annot: fitz.Annot) -> bool:
    printed = bool(annot.flags & fitz.PDF_ANNOT_IS_PRINT)
    hidden = bool(annot.flags & fitz.PDF_ANNOT_IS_HIDDEN)
    # Sticky notes ('Text') never put their text on the page.
    return printed and not hidden and annot.type[1] != "Text"


def _is_filled(widget: fitz.Widget) -> bool:
    value = widget.field_value
    return value is not None and bool(str(value).strip())


def extra_content(doc: fitz.Document) -> List[ExtraContent]:
    """Annotations and form fields per page, read before they are flattened."""
    found = []
    for page in doc:
        extra = ExtraContent()
        if page.first_annot or page.first_widget:
            annots, widgets = list(page.annots()), list(page.widgets())
            extra = ExtraContent(
                len(annots), len(widgets),
                any(is_printable_annot(a) for a in annots) or any(_is_filled(w) for w in widgets))
        found.append(extra)
    return found


def prepare_document(project: Project, doc: fitz.Document) -> Prepared:
    """
    Run *doc* through everything that happens before layout. Takes ownership of it:
    the result closes it, and so does a failure.
    """
    current = doc
    try:
        if len(doc) == 0:
            raise ValueError("Source PDF has no pages")
        extras = extra_content(doc)
        if any(e.annotations or e.fields for e in extras):
            flatten_annotations_and_forms(doc)

        replacement = apply_preprocessors(current, project.preprocessors, flatten=False)
        if replacement is not current:
            current.close()
            current = replacement
        # Bake any /Rotate into the content before a box is read or a page placed —
        # after the preprocessors, so the Rotate step is covered too.
        normalise_rotation(current)
        if project.source.make_bleed and project.source.bleed_mm > 0:
            replacement = make_bleed(current, project.source.box, project.source.bleed_mm)
            if replacement is not current:
                current.close()
                current = replacement
        return Prepared(current, extras)
    except Exception:
        if not current.is_closed:
            current.close()
        raise


def prepare(project: Project) -> Prepared:
    """Open and prepare a job's input. The caller closes the result."""
    return prepare_document(project, open_source(project))


__all__ = [
    "ExtraContent", "IMAGE_EXTENSIONS", "PageFacts", "PasswordNeeded", "Prepared",
    "SUPPORTED_EXTENSIONS", "extra_content", "is_printable_annot", "is_supported",
    "open_file", "open_source", "prepare", "prepare_document", "prepare_key",
]
