import io

import pikepdf

from src.core.exceptions import InvalidUploadError

MAX_MANUAL_BYTES = 4_000_000

DROPPED_KEYS = {"/OpenAction", "/AA", "/JS", "/JavaScript", "/XFA", "/EmbeddedFiles", "/EF"}
RUNNING_ACTIONS = {
    "/JavaScript",
    "/Launch",
    "/SubmitForm",
    "/ImportData",
    "/GoToR",
    "/GoToE",
    "/Rendition",
    "/Movie",
    "/Sound",
}


def sanitize_manual(data: bytes) -> bytes:
    """Rewritten without anything a viewer would run or unpack, so a stored manual is pages and links only."""
    if len(data) > MAX_MANUAL_BYTES:
        raise InvalidUploadError("manual is larger than 4 MB")
    if not data.startswith(b"%PDF-"):
        raise InvalidUploadError("not a PDF file")
    try:
        pdf = pikepdf.open(io.BytesIO(data))
    except pikepdf.PdfError as exc:
        raise InvalidUploadError("not a readable PDF file") from exc
    if pdf.is_encrypted:
        raise InvalidUploadError("PDF is password protected")
    for node in pdf.objects:
        _scrub(node)
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def _scrub(node: pikepdf.Object) -> None:
    """Indirect children are skipped: every one of them comes by on its own from `pdf.objects`."""
    if isinstance(node, pikepdf.Array):
        for index in reversed(range(len(node))):
            if _runs(node[index]):
                del node[index]
            elif _is_inline(node[index]):
                _scrub(node[index])
    elif isinstance(node, pikepdf.Dictionary | pikepdf.Stream):
        for key in list(node.keys()):
            if key in DROPPED_KEYS or _runs(node[key]):
                del node[key]
            elif _is_inline(node[key]):
                _scrub(node[key])


def _runs(node: object) -> bool:
    return isinstance(node, pikepdf.Dictionary) and str(node.get("/S")) in RUNNING_ACTIONS


def _is_inline(node: object) -> bool:
    return isinstance(node, pikepdf.Object) and not node.is_indirect
