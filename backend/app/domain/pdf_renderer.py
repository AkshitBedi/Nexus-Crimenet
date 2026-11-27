"""Pure-Python bounded PDF 1.4 renderer for Investigation Reports.

Generates multi-page A4 PDFs with Standard 14 Type1 fonts (Helvetica, Helvetica-Bold,
Courier, Courier-Bold), deterministic text wrapping for long UUIDs/SHA-256 hashes,
table pagination with repeating column headers, section hierarchy / TOC with exact
page numbers, and `Page X of Y` footers. Zero external binary dependencies.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass

from app.schemas.reports import InvestigationReportDocument
from app.schemas.workflow import CaseHandoverSummary

PAGE_WIDTH = 595.28
PAGE_HEIGHT = 841.89
MARGIN_X = 42.0
CONTENT_WIDTH = PAGE_WIDTH - (2 * MARGIN_X)
TOP_Y = PAGE_HEIGHT - 54.0
BOTTOM_Y = 50.0
MAX_PDF_PAGES = 45

MAX_PDF_ENTITIES = 120
MAX_PDF_OBSERVED_RELS = 120
MAX_PDF_AGG_RELS = 80
MAX_PDF_EVIDENCE = 120

_TRANSLIT_MAP = str.maketrans(
    {
        "\u2014": "-",
        "\u2013": "-",
        "\u2022": "*",
        "\u00b7": "|",
        "\u2192": "->",
        "\u2265": ">=",
        "\u2264": "<=",
        "\u2260": "!=",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2026": "...",
    }
)


def _sanitize_pdf_text(text: str) -> str:
    cleaned = text.translate(_TRANSLIT_MAP)
    cleaned = cleaned.replace("\r\n", " ").replace("\n", " ").replace("\t", " ")
    return cleaned.encode("latin-1", errors="replace").decode("latin-1")


def _pdf_escape(text: str) -> str:
    safe = _sanitize_pdf_text(text)
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _char_width_factor(mono: bool, bold: bool) -> float:
    if mono:
        return 0.60
    return 0.56 if bold else 0.52


def _wrap_text(text: str, width: float, font_size: float, *, mono: bool = False, bold: bool = False) -> list[str]:
    safe = _sanitize_pdf_text(text).strip()
    if not safe:
        return ["-"]
    avg_char = font_size * _char_width_factor(mono=mono, bold=bold)
    max_chars = max(4, int((width - 4.0) / avg_char))

    lines: list[str] = []
    for paragraph in safe.splitlines() or [safe]:
        words = paragraph.split(" ")
        current = ""
        for word in words:
            if len(word) > max_chars:
                if current:
                    lines.append(current)
                    current = ""
                for idx in range(0, len(word), max_chars):
                    chunk = word[idx : idx + max_chars]
                    if idx + max_chars < len(word):
                        lines.append(chunk)
                    else:
                        current = chunk
                continue
            candidate = word if not current else f"{current} {word}"
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines or ["-"]


@dataclass
class _PdfCanvas:
    report_code: str
    case_code: str
    generated_at_label: str
    schema_version: str

    def __post_init__(self) -> None:
        self.pages: list[list[str]] = []
        self.y: float = TOP_Y
        self.section_pages: dict[str, int] = {}
        self.truncated_by_page_cap = False
        self._start_page()

    @property
    def current_page_num(self) -> int:
        return len(self.pages)

    def _start_page(self) -> bool:
        if len(self.pages) >= MAX_PDF_PAGES:
            self.truncated_by_page_cap = True
            return False
        self.pages.append([])
        self.y = TOP_Y
        return True

    def _emit(self, cmd: str) -> None:
        if not self.pages:
            return
        self.pages[-1].append(cmd)

    def ensure_space(self, needed_height: float) -> bool:
        if self.y - needed_height >= BOTTOM_Y:
            return True
        return self._start_page()

    def draw_text(
        self,
        x: float,
        y: float,
        text: str,
        *,
        font: str = "F1",
        size: float = 9.0,
        rgb: tuple[float, float, float] = (0.12, 0.16, 0.23),
    ) -> None:
        r, g, b = rgb
        escaped = _pdf_escape(text)
        self._emit(f"BT /{font} {size:.2f} Tf {r:.3f} {g:.3f} {b:.3f} rg 1 0 0 1 {x:.2f} {y:.2f} Tm ({escaped}) Tj ET")

    def draw_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill_rgb: tuple[float, float, float] | None = None,
        stroke_rgb: tuple[float, float, float] | None = None,
        line_width: float = 0.5,
    ) -> None:
        parts: list[str] = ["q", f"{line_width:.2f} w"]
        if fill_rgb is not None:
            parts.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg")
        if stroke_rgb is not None:
            parts.append(f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG")
        op = "B" if (fill_rgb is not None and stroke_rgb is not None) else ("f" if fill_rgb is not None else "S")
        parts.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re {op} Q")
        self._emit(" ".join(parts))

    def add_section_heading(self, key: str, title: str) -> None:
        if self.truncated_by_page_cap:
            return
        if not self.ensure_space(34.0):
            return
        self.section_pages.setdefault(key, self.current_page_num)
        box_y = self.y - 20.0
        self.draw_rect(
            MARGIN_X,
            box_y,
            CONTENT_WIDTH,
            20.0,
            fill_rgb=(0.91, 0.94, 0.97),
            stroke_rgb=(0.69, 0.76, 0.84),
            line_width=0.6,
        )
        self.draw_text(MARGIN_X + 7.0, box_y + 6.0, title, font="F2", size=10.5, rgb=(0.06, 0.14, 0.25))
        self.y = box_y - 9.0

    def add_subheading(self, text: str) -> None:
        if self.truncated_by_page_cap:
            return
        if not self.ensure_space(18.0):
            return
        self.draw_text(MARGIN_X, self.y - 11.0, text, font="F2", size=9.2, rgb=(0.12, 0.25, 0.42))
        self.y -= 16.0

    def add_paragraph(
        self,
        text: str,
        *,
        size: float = 8.8,
        bold: bool = False,
        mono: bool = False,
        rgb: tuple[float, float, float] = (0.14, 0.18, 0.24),
        indent: float = 0.0,
    ) -> None:
        if self.truncated_by_page_cap:
            return
        lines = _wrap_text(text, CONTENT_WIDTH - indent, size, mono=mono, bold=bold)
        line_h = size * 1.38
        font = ("F4" if bold else "F3") if mono else ("F2" if bold else "F1")
        for line in lines:
            if not self.ensure_space(line_h + 2.0):
                return
            self.draw_text(MARGIN_X + indent, self.y - size, line, font=font, size=size, rgb=rgb)
            self.y -= line_h
        self.y -= 3.5

    def add_callout_box(
        self,
        title: str,
        body: str,
        *,
        fill_rgb: tuple[float, float, float],
        stroke_rgb: tuple[float, float, float],
        title_rgb: tuple[float, float, float],
    ) -> None:
        if self.truncated_by_page_cap:
            return
        lines = _wrap_text(body, CONTENT_WIDTH - 16.0, 8.3)
        height = 20.0 + (len(lines) * 11.4) + 6.0
        if not self.ensure_space(height + 4.0):
            return
        top = self.y
        bottom = top - height
        self.draw_rect(MARGIN_X, bottom, CONTENT_WIDTH, height, fill_rgb=fill_rgb, stroke_rgb=stroke_rgb, line_width=0.7)
        self.draw_text(MARGIN_X + 8.0, top - 13.0, title, font="F2", size=8.6, rgb=title_rgb)
        cur_y = top - 25.0
        for line in lines:
            self.draw_text(MARGIN_X + 8.0, cur_y, line, font="F1", size=8.3, rgb=(0.15, 0.19, 0.25))
            cur_y -= 11.4
        self.y = bottom - 7.0

    def add_key_value_grid(self, pairs: list[tuple[str, str]]) -> None:
        if self.truncated_by_page_cap:
            return
        label_w = 155.0
        val_w = CONTENT_WIDTH - label_w
        for idx, (label, val) in enumerate(pairs):
            val_lines = _wrap_text(val, val_w - 10.0, 8.2, mono=("hash" in label.lower() or "sha" in label.lower() or "id" in label.lower()))
            row_h = max(16.0, 6.0 + len(val_lines) * 11.0)
            if not self.ensure_space(row_h + 2.0):
                return
            bottom = self.y - row_h
            bg = (0.97, 0.98, 0.99) if idx % 2 == 0 else (1.0, 1.0, 1.0)
            self.draw_rect(MARGIN_X, bottom, CONTENT_WIDTH, row_h, fill_rgb=bg, stroke_rgb=(0.82, 0.86, 0.90), line_width=0.4)
            self.draw_text(MARGIN_X + 6.0, self.y - 11.5, label, font="F2", size=8.1, rgb=(0.18, 0.24, 0.33))
            is_mono = any(tok in label.lower() for tok in ("hash", "sha", "id", "code", "version", "timestamp"))
            font = "F3" if is_mono else "F1"
            cur_y = self.y - 11.5
            for line in val_lines:
                self.draw_text(MARGIN_X + label_w + 5.0, cur_y, line, font=font, size=8.0, rgb=(0.12, 0.16, 0.22))
                cur_y -= 11.0
            self.y = bottom

        self.y -= 6.0

    def add_table(
        self,
        headers: list[str],
        rows: list[list[str]],
        col_widths: list[float],
        *,
        mono_cols: set[int] | None = None,
    ) -> None:
        if self.truncated_by_page_cap:
            return
        mono_cols = mono_cols or set()
        font_size = 7.6
        line_h = 9.8

        def draw_header() -> bool:
            header_h = 18.0
            if not self.ensure_space(header_h + 18.0):
                return False
            bottom = self.y - header_h
            x = MARGIN_X
            for title, w in zip(headers, col_widths, strict=True):
                self.draw_rect(x, bottom, w, header_h, fill_rgb=(0.12, 0.21, 0.33), stroke_rgb=(0.35, 0.45, 0.58), line_width=0.45)
                clipped = _wrap_text(title, w - 6.0, 7.6, bold=True)[0]
                self.draw_text(x + 3.5, bottom + 5.5, clipped, font="F2", size=7.6, rgb=(0.97, 0.99, 1.0))
                x += w
            self.y = bottom
            return True

        if not draw_header():
            return

        if not rows:
            row_h = 16.0
            if not self.ensure_space(row_h):
                return
            bottom = self.y - row_h
            self.draw_rect(MARGIN_X, bottom, sum(col_widths), row_h, fill_rgb=(0.98, 0.99, 1.0), stroke_rgb=(0.82, 0.86, 0.90), line_width=0.4)
            self.draw_text(MARGIN_X + 5.0, bottom + 5.0, "No persisted records in this section for the current case.", font="F1", size=8.0, rgb=(0.36, 0.42, 0.50))
            self.y = bottom - 6.0
            return

        for r_idx, row in enumerate(rows):
            if self.truncated_by_page_cap:
                return
            wrapped_cells: list[list[str]] = [
                _wrap_text(val, w - 6.0, font_size, mono=(c_idx in mono_cols))
                for c_idx, (val, w) in enumerate(zip(row, col_widths, strict=True))
            ]
            max_lines = max(len(c) for c in wrapped_cells)
            row_h = max(14.5, 5.5 + max_lines * line_h)

            if self.y - row_h < BOTTOM_Y:
                if not self._start_page():
                    return
                if not draw_header():
                    return

            bottom = self.y - row_h
            bg = (0.97, 0.98, 0.99) if r_idx % 2 == 0 else (1.0, 1.0, 1.0)
            x = MARGIN_X
            for c_idx, (cell_lines, w) in enumerate(zip(wrapped_cells, col_widths, strict=True)):
                self.draw_rect(x, bottom, w, row_h, fill_rgb=bg, stroke_rgb=(0.82, 0.86, 0.90), line_width=0.35)
                font = "F3" if c_idx in mono_cols else "F1"
                cur_y = self.y - 10.0
                for line in cell_lines:
                    self.draw_text(x + 3.0, cur_y, line, font=font, size=font_size, rgb=(0.12, 0.16, 0.22))
                    cur_y -= line_h
                x += w
            self.y = bottom

        self.y -= 7.0

    def finalize_pdf_bytes(self, toc_entries: list[tuple[str, str]]) -> bytes:
        """Render TOC placeholders, stamp page headers & footers, and encode PDF 1.4."""
        total_pages = len(self.pages)
        # Replace TOC marker on page 1 if present
        if self.pages:
            resolved_cmds: list[str] = []
            for cmd in self.pages[0]:
                if cmd.startswith("__TOC_ENTRY__|"):
                    _, key, label, x_s, y_s = cmd.split("|", 4)
                    x_f = float(x_s)
                    y_f = float(y_s)
                    pg = self.section_pages.get(key, 1)
                    r, g, b = (0.14, 0.20, 0.30)
                    resolved_cmds.append(
                        f"BT /F1 8.50 Tf {r:.3f} {g:.3f} {b:.3f} rg 1 0 0 1 {x_f:.2f} {y_f:.2f} Tm ({_pdf_escape(label)}) Tj ET"
                    )
                    pg_label = f"p. {pg}"
                    resolved_cmds.append(
                        f"BT /F4 8.50 Tf {r:.3f} {g:.3f} {b:.3f} rg 1 0 0 1 {MARGIN_X + CONTENT_WIDTH - 42:.2f} {y_f:.2f} Tm ({_pdf_escape(pg_label)}) Tj ET"
                    )
                else:
                    resolved_cmds.append(cmd)
            self.pages[0] = resolved_cmds

        # Stamp consistent top bar & bottom page numbers on every page
        page_streams: list[bytes] = []
        for idx, cmds in enumerate(self.pages, start=1):
            chrome: list[str] = [
                # Header banner line
                f"q 0.40 w 0.65 0.72 0.82 RG {MARGIN_X:.2f} {PAGE_HEIGHT - 40:.2f} m {MARGIN_X + CONTENT_WIDTH:.2f} {PAGE_HEIGHT - 40:.2f} l S Q",
                f"BT /F2 7.50 Tf 0.28 0.36 0.48 rg 1 0 0 1 {MARGIN_X:.2f} {PAGE_HEIGHT - 34:.2f} Tm ({_pdf_escape(f'NEXUS-CRIMENET 2.0 | CASE {self.case_code} | {self.report_code}')}) Tj ET",
                f"BT /F3 7.50 Tf 0.28 0.36 0.48 rg 1 0 0 1 {MARGIN_X + CONTENT_WIDTH - 118:.2f} {PAGE_HEIGHT - 34:.2f} Tm ({_pdf_escape(f'SCHEMA v{self.schema_version} | SYNTHETIC')}) Tj ET",
                # Footer separator & metadata
                f"q 0.40 w 0.75 0.80 0.86 RG {MARGIN_X:.2f} {BOTTOM_Y - 12:.2f} m {MARGIN_X + CONTENT_WIDTH:.2f} {BOTTOM_Y - 12:.2f} l S Q",
                f"BT /F1 7.40 Tf 0.38 0.44 0.52 rg 1 0 0 1 {MARGIN_X:.2f} {BOTTOM_Y - 24:.2f} Tm ({_pdf_escape(f'Generated {self.generated_at_label} | Tamper-Evident SHA-256 Snapshot (Not Legal Proof)')}) Tj ET",
                f"BT /F2 7.80 Tf 0.18 0.24 0.33 rg 1 0 0 1 {MARGIN_X + CONTENT_WIDTH - 58:.2f} {BOTTOM_Y - 24:.2f} Tm ({_pdf_escape(f'Page {idx} of {total_pages}')}) Tj ET",
            ]
            raw_stream = "\n".join(chrome + cmds).encode("latin-1", errors="replace")
            page_streams.append(raw_stream)

        # Build valid PDF object table:
        # 1: Catalog, 2: Pages, 3: Helvetica, 4: Helvetica-Bold, 5: Courier, 6: Courier-Bold
        # 7..(7+2*N-1): pairs of (Page, ContentStream)
        objects: list[bytes] = []
        page_obj_ids = [7 + (2 * i) for i in range(total_pages)]
        kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        objects.append(f"<< /Type /Pages /Count {total_pages} /Kids [ {kids_str} ] >>".encode("ascii"))
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold /Encoding /WinAnsiEncoding >>")

        font_res = "<< /F1 3 0 R /F2 4 0 R /F3 5 0 R /F4 6 0 R >>"
        for i, stream_bytes in enumerate(page_streams):
            page_id = 7 + (2 * i)
            content_id = page_id + 1
            compressed = zlib.compress(stream_bytes, level=6)
            objects.append(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] /Resources << /Font {font_res} >> /Contents {content_id} 0 R >>".encode(
                    "ascii"
                )
            )
            objects.append(
                f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
                + compressed
                + b"\nendstream"
            )

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for obj_num, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{obj_num} 0 obj\n".encode("ascii"))
            out.extend(body)
            out.extend(b"\nendobj\n")

        xref_offset = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode(
                "ascii"
            )
        )
        return bytes(out)


def render_investigation_report_pdf(doc: InvestigationReportDocument) -> bytes:
    """Render an InvestigationReportDocument into a formatted multi-page PDF."""
    meta = doc.metadata
    exec_sum = doc.executive_summary
    prov = doc.evidence_assessment.provenance_verification
    canvas = _PdfCanvas(
        report_code=meta.report_code,
        case_code=meta.case_code,
        generated_at_label=meta.generated_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
        schema_version=doc.report_schema_version,
    )

    # Cover / Title Block on Page 1
    canvas.draw_rect(
        MARGIN_X,
        canvas.y - 74.0,
        CONTENT_WIDTH,
        74.0,
        fill_rgb=(0.07, 0.13, 0.22),
        stroke_rgb=(0.20, 0.45, 0.68),
        line_width=1.0,
    )
    canvas.draw_text(
        MARGIN_X + 12.0,
        canvas.y - 22.0,
        "NEXUS-CRIMENET 2.0 | INVESTIGATION REPORT",
        font="F2",
        size=13.5,
        rgb=(0.92, 0.96, 1.0),
    )
    canvas.draw_text(
        MARGIN_X + 12.0,
        canvas.y - 40.0,
        f"Case {meta.case_code}: {meta.case_title}"[:90],
        font="F2",
        size=10.2,
        rgb=(0.66, 0.84, 0.98),
    )
    canvas.draw_text(
        MARGIN_X + 12.0,
        canvas.y - 58.0,
        f"Report ID: {meta.report_code}   |   v{meta.report_version}   |   Provenance: {prov.status}   |   Analyst: {meta.generated_by.username} ({meta.generated_by.role})",
        font="F3",
        size=7.8,
        rgb=(0.82, 0.88, 0.95),
    )
    canvas.y -= 84.0

    canvas.add_callout_box(
        title="SYNTHETIC DATA & ANALYTICAL RESTRAINT NOTICE",
        body=meta.synthetic_disclaimer,
        fill_rgb=(0.99, 0.96, 0.88),
        stroke_rgb=(0.82, 0.60, 0.16),
        title_rgb=(0.54, 0.34, 0.04),
    )

    # Table of Contents placeholder lines (resolved with actual page numbers at finalize)
    toc_entries = [
        ("A", "Section A. Report Metadata & Snapshot Verification"),
        ("B", "Section B. Executive Summary & Case Posture"),
        ("C", "Section C. Entity Intelligence & Resolution Queue"),
        ("D", "Section D. Relationship Intelligence (Observed vs Aggregated)"),
        ("E", "Section E. Network Analysis & Hidden Path Findings"),
        ("F", "Section F. Evidence Assessment & Provenance Verification"),
        ("G", "Section G. Temporal Analysis & Continuity Hypotheses"),
        ("H", "Section H. Limitations, Uncertainties & Analyst Notes"),
    ]
    canvas.add_subheading("Table of Contents")
    toc_box_h = 10.0 + len(toc_entries) * 13.0
    toc_bottom = canvas.y - toc_box_h
    canvas.draw_rect(MARGIN_X, toc_bottom, CONTENT_WIDTH, toc_box_h, fill_rgb=(0.97, 0.98, 0.99), stroke_rgb=(0.80, 0.85, 0.90), line_width=0.5)
    toc_y = canvas.y - 14.0
    for key, label in toc_entries:
        canvas._emit(f"__TOC_ENTRY__|{key}|{label}|{MARGIN_X + 8.0:.2f}|{toc_y:.2f}")
        toc_y -= 13.0
    canvas.y = toc_bottom - 10.0

    # Section A: Metadata
    canvas.add_section_heading("A", "Section A. Report Metadata")
    canvas.add_key_value_grid(
        [
            ("Case Code & Title", f"{meta.case_code} - {meta.case_title} (Status: {meta.case_status.value})"),
            ("Report Identifier", f"{meta.report_code} (UUID: {meta.report_id})"),
            ("Generated Timestamp (UTC)", meta.generated_at.isoformat()),
            ("Generating Actor", f"{meta.generated_by.username} ({meta.generated_by.role})"),
            ("Version & Schema", f"Report v{meta.report_version} | Schema v{meta.report_schema_version}"),
            ("Frozen Snapshot SHA-256", meta.snapshot_sha256),
        ]
    )

    # Section B: Executive Summary
    canvas.add_section_heading("B", "Section B. Executive Summary")
    canvas.add_paragraph(exec_sum.case_overview)
    canvas.add_key_value_grid(
        [
            ("Persisted Entities", str(exec_sum.entity_count)),
            ("Persisted Relationships", str(exec_sum.relationship_count)),
            ("Persisted Evidence Records", str(exec_sum.evidence_count)),
            ("Pending Resolution Reviews", str(exec_sum.pending_resolution_count)),
            ("Graph Topology", f"Nodes: {exec_sum.graph_node_count}, Projected Edges: {exec_sum.graph_projected_edge_count}, Communities: {exec_sum.graph_community_count}, Density: {exec_sum.network_density:.4f}"),
            ("Bridge / Articulation Nodes", ", ".join(exec_sum.bridge_entity_labels) if exec_sum.bridge_entity_labels else "None identified"),
            ("Provenance Status", f"{exec_sum.provenance_status} ({exec_sum.provenance_block_count} case blocks)"),
        ]
    )
    canvas.add_subheading("Key Analytical Findings")
    for item in exec_sum.key_findings:
        canvas.add_paragraph(f"* {item}", indent=6.0)
    canvas.add_subheading("Important Limitations & Unresolved Questions")
    for item in exec_sum.important_limitations + exec_sum.unresolved_questions:
        canvas.add_paragraph(f"* {item}", indent=6.0)

    # Section C: Entity Intelligence
    canvas.add_section_heading("C", "Section C. Entity Intelligence")
    ent_section = doc.entity_intelligence
    if ent_section.truncated:
        canvas.add_paragraph(
            f"Showing first {min(len(ent_section.items), MAX_PDF_ENTITIES)} of {ent_section.total_count} persisted entities in PDF (full bounded snapshot available in JSON export).",
            bold=True,
        )
    ent_rows = [
        [
            str(e.entity_id),
            e.entity_type.value,
            e.display_label,
            e.canonical_key,
            ", ".join(e.evidence_codes) if e.evidence_codes else "-",
            e.resolution_status,
        ]
        for e in ent_section.items[:MAX_PDF_ENTITIES]
    ]
    canvas.add_table(
        ["Entity ID", "Type", "Display Label", "Canonical Key", "Evidence Refs", "Resolution"],
        ent_rows,
        [88.0, 62.0, 96.0, 100.0, 85.0, CONTENT_WIDTH - 431.0],
        mono_cols={0, 3, 4},
    )
    if ent_section.resolution_candidates:
        canvas.add_subheading("Entity Resolution Candidates (Unresolved Until Human Review)")
        res_rows = [
            [
                c.entity_type.value,
                f"{c.source_entity_label} <-> {c.candidate_entity_label}",
                f"{c.similarity_score:.2f}",
                c.status.value,
                c.explanation,
            ]
            for c in ent_section.resolution_candidates[:60]
        ]
        canvas.add_table(
            ["Type", "Candidate Pair", "Score", "Status", "Explanation"],
            res_rows,
            [56.0, 145.0, 38.0, 88.0, CONTENT_WIDTH - 327.0],
            mono_cols={2},
        )

    # Section D: Relationship Intelligence
    canvas.add_section_heading("D", "Section D. Relationship Intelligence")
    rel_section = doc.relationship_intelligence
    canvas.add_paragraph(rel_section.distinction_note)
    canvas.add_subheading(f"Observed Dated Relationships ({min(len(rel_section.observed_relationships), MAX_PDF_OBSERVED_RELS)} of {rel_section.observed_total_count})")
    obs_rows = [
        [
            f"{r.source_label} -> {r.target_label}",
            r.relation_type.value,
            r.occurred_at.strftime("%Y-%m-%d %H:%M UTC"),
            f"{r.weight:.2f}",
            f"{r.evidence_code} ({r.source_type.value})",
        ]
        for r in rel_section.observed_relationships[:MAX_PDF_OBSERVED_RELS]
    ]
    canvas.add_table(
        ["Directed Pair", "Relation Type", "Timestamp", "Wt", "Supporting Evidence"],
        obs_rows,
        [165.0, 92.0, 98.0, 32.0, CONTENT_WIDTH - 387.0],
        mono_cols={2, 3, 4},
    )
    canvas.add_subheading(f"Aggregated Analytical Relationships (Projected; {min(len(rel_section.analytical_aggregated_relationships), MAX_PDF_AGG_RELS)} of {rel_section.aggregated_total_count})")
    agg_rows = [
        [
            f"{a.source_label} -> {a.target_label}",
            f"{a.observation_count} obs / {a.distinct_source_count} src",
            f"{a.aggregated_weight:.3f}",
            ", ".join(rt.value for rt in a.relation_types),
            ", ".join(a.evidence_codes),
        ]
        for a in rel_section.analytical_aggregated_relationships[:MAX_PDF_AGG_RELS]
    ]
    canvas.add_table(
        ["Projected Pair", "Support", "Noisy-OR", "Relation Types", "Evidence Codes"],
        agg_rows,
        [150.0, 78.0, 50.0, 118.0, CONTENT_WIDTH - 396.0],
        mono_cols={1, 2, 4},
    )

    # Section E: Network Analysis
    canvas.add_section_heading("E", "Section E. Network Analysis")
    net = doc.network_analysis
    canvas.add_callout_box(
        title="STRUCTURAL SCORING DISCLAIMER (NON-PROBATIVE)",
        body=net.scoring_restraint_notice,
        fill_rgb=(0.94, 0.96, 0.99),
        stroke_rgb=(0.45, 0.62, 0.82),
        title_rgb=(0.10, 0.25, 0.45),
    )
    canvas.add_paragraph(f"Methodology: {net.methodology_note}")
    top_rows = [
        [
            n.display_label,
            n.entity_type.value,
            f"{n.pagerank:.4f}",
            f"{n.betweenness_centrality:.4f}",
            f"{n.total_degree} ({n.in_degree}/{n.out_degree})",
            "BRIDGE" if n.is_bridge else ("ARTIC" if n.is_articulation_point else "-"),
        ]
        for n in net.top_entities[:20]
    ]
    canvas.add_table(
        ["Entity", "Type", "PageRank", "Betweenness", "Degree (In/Out)", "Role Flag"],
        top_rows,
        [145.0, 78.0, 62.0, 68.0, 82.0, CONTENT_WIDTH - 435.0],
        mono_cols={2, 3, 4},
    )
    if net.hidden_link_findings:
        canvas.add_subheading(f"Hidden Relationship Path Findings ({net.analyzed_pair_label or 'Selected Pair'})")
        path_rows = [
            [
                f"#{p.rank}",
                " -> ".join(p.path_labels),
                f"{p.ranking_score:.3f}",
                f"{p.hop_count} hops / {p.independent_source_count} ind.",
                ", ".join(p.evidence_codes),
            ]
            for p in net.hidden_link_findings[:10]
        ]
        canvas.add_table(
            ["Rank", "Candidate Path", "Score", "Hops / Sources", "Evidence Refs"],
            path_rows,
            [36.0, 210.0, 44.0, 90.0, CONTENT_WIDTH - 380.0],
            mono_cols={2, 4},
        )
    else:
        canvas.add_paragraph("Hidden link discovery: No candidate path findings computed or graph contains no connected target pair.")

    # Section F: Evidence Assessment & Provenance Verification
    canvas.add_section_heading("F", "Section F. Evidence Assessment & Provenance Verification")
    ev_sec = doc.evidence_assessment
    canvas.add_paragraph(f"Evaluation Methodology: {ev_sec.evaluation_methodology}")
    prov_fill = (0.91, 0.97, 0.93) if prov.status == "VERIFIED" else ((0.99, 0.92, 0.92) if prov.status == "FAILED" else (0.96, 0.97, 0.98))
    prov_stroke = (0.24, 0.62, 0.36) if prov.status == "VERIFIED" else ((0.76, 0.24, 0.24) if prov.status == "FAILED" else (0.55, 0.60, 0.68))
    prov_title_rgb = (0.08, 0.42, 0.20) if prov.status == "VERIFIED" else ((0.64, 0.12, 0.12) if prov.status == "FAILED" else (0.24, 0.30, 0.38))
    canvas.add_callout_box(
        title=f"PROVENANCE VERIFICATION STATUS: {prov.status} (Case Blocks: {prov.case_block_count}, Chain Checked: {prov.total_chain_blocks_checked}, Issues: {prov.issue_count})",
        body=f"{prov.tamper_evident_notice} {prov.honesty_note}",
        fill_rgb=prov_fill,
        stroke_rgb=prov_stroke,
        title_rgb=prov_title_rgb,
    )
    ev_rows = [
        [
            ev.evidence_code,
            ev.source_type.value,
            ev.source_agency,
            ev.occurred_at.strftime("%Y-%m-%d %H:%M UTC"),
            ev.provenance_status,
            f"Blk#{ev.provenance_block_index} {ev.canonical_sha256[:16]}..."
            if ev.provenance_block_index is not None
            else f"No block | {ev.canonical_sha256[:16]}...",
        ]
        for ev in ev_sec.evidence_items[:MAX_PDF_EVIDENCE]
    ]
    canvas.add_table(
        ["Evidence ID", "Type", "Source Agency", "Occurred (UTC)", "Prov", "Anchor / SHA-256"],
        ev_rows,
        [72.0, 56.0, 108.0, 92.0, 52.0, CONTENT_WIDTH - 380.0],
        mono_cols={0, 3, 5},
    )

    # Section G: Temporal Analysis
    canvas.add_section_heading("G", "Section G. Temporal Analysis")
    temp = doc.temporal_analysis
    if temp.status == "UNAVAILABLE":
        canvas.add_paragraph(f"Temporal Window Comparison: UNAVAILABLE - {temp.unavailable_reason or 'Insufficient dated observations.'}")
    else:
        canvas.add_key_value_grid(
            [
                ("Baseline Window", f"{temp.baseline_start.isoformat() if temp.baseline_start else '-'} to {temp.baseline_end.isoformat() if temp.baseline_end else '-'} ({temp.baseline_node_count} nodes, {temp.baseline_observation_count} obs)"),
                ("Comparison Window", f"{temp.comparison_start.isoformat() if temp.comparison_start else '-'} to {temp.comparison_end.isoformat() if temp.comparison_end else '-'} ({temp.comparison_node_count} nodes, {temp.comparison_observation_count} obs)"),
                ("Observed New Entities", ", ".join(temp.observed_new_entities) if temp.observed_new_entities else "None"),
                ("Observed Disappeared Entities", ", ".join(temp.observed_disappeared_entities) if temp.observed_disappeared_entities else "None"),
            ]
        )
        canvas.add_paragraph(temp.continuity_hypothesis_disclaimer, bold=True)
        if temp.continuity_hypotheses:
            cont_rows = [
                [
                    c.entity_type.value,
                    f"{c.retired_entity_label} -> {c.candidate_entity_label}",
                    f"{c.jaccard_similarity:.2f}",
                    "LOW SUPPORT" if c.low_support_caution else "Standard",
                    c.assessment,
                ]
                for c in temp.continuity_hypotheses[:25]
            ]
            canvas.add_table(
                ["Type", "Continuity Hypothesis", "Jaccard", "Caution", "Analytical Assessment"],
                cont_rows,
                [56.0, 150.0, 44.0, 62.0, CONTENT_WIDTH - 312.0],
                mono_cols={2},
            )

    # Section H: Limitations & Analyst Notes
    canvas.add_section_heading("H", "Section H. Limitations & Analyst Notes")
    lim = doc.limitations_and_notes
    if lim.analyst_notes:
        canvas.add_subheading("Generating Analyst Notes")
        canvas.add_paragraph(lim.analyst_notes)
    if lim.case_review_notes:
        canvas.add_subheading("Persisted Supervisor Case Review Notes")
        canvas.add_paragraph(lim.case_review_notes)
    canvas.add_subheading("Missing Evidence, Unresolved Matches & Methodological Restraints")
    for note in (
        lim.missing_evidence_notices
        + lim.unresolved_matches_notices
        + lim.conflicting_or_restraint_notices
        + lim.analytical_method_limitations
    ):
        canvas.add_paragraph(f"* {note}", indent=6.0)
    canvas.add_callout_box(
        title="MANDATORY SYNTHETIC DATA & PROVENANCE DISCLAIMER",
        body=lim.synthetic_data_disclaimer,
        fill_rgb=(0.98, 0.96, 0.90),
        stroke_rgb=(0.78, 0.58, 0.18),
        title_rgb=(0.50, 0.32, 0.04),
    )
    if canvas.truncated_by_page_cap:
        canvas.add_paragraph(f"PDF page ceiling ({MAX_PDF_PAGES} pages) reached; full bounded JSON snapshot remains available via JSON export.", bold=True)

    return canvas.finalize_pdf_bytes(toc_entries)


def render_case_handover_pdf(summary: CaseHandoverSummary) -> bytes:
    """Render a consolidated CaseHandoverSummary into a formatted bounded multi-page PDF."""
    canvas = _PdfCanvas(
        report_code=f"HND-v{summary.workflow_version}",
        case_code=summary.case_code,
        generated_at_label=summary.generated_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
        schema_version=summary.handover_schema_version,
    )

    canvas.draw_rect(
        MARGIN_X,
        canvas.y - 68.0,
        CONTENT_WIDTH,
        68.0,
        fill_rgb=(0.07, 0.13, 0.22),
        stroke_rgb=(0.20, 0.45, 0.68),
        line_width=1.0,
    )
    canvas.draw_text(
        MARGIN_X + 12.0,
        canvas.y - 22.0,
        "NEXUS-CRIMENET 2.0 | CASE HANDOVER SUMMARY",
        font="F2",
        size=13.0,
        rgb=(0.92, 0.96, 1.0),
    )
    canvas.draw_text(
        MARGIN_X + 12.0,
        canvas.y - 40.0,
        f"Case {summary.case_code}: {summary.case_title}"[:90],
        font="F2",
        size=10.0,
        rgb=(0.66, 0.84, 0.98),
    )
    canvas.draw_text(
        MARGIN_X + 12.0,
        canvas.y - 56.0,
        f"Lifecycle: {summary.lifecycle_status.value} (v{summary.workflow_version}) | Author: {summary.author_username} ({summary.author_role}) | Provenance: {summary.provenance_status}",
        font="F3",
        size=7.6,
        rgb=(0.82, 0.88, 0.95),
    )
    canvas.y -= 78.0

    canvas.add_callout_box(
        title="HANDOVER COMPLETENESS & ANALYTICAL RESTRAINT NOTICE",
        body=summary.restraint_and_completeness_notice,
        fill_rgb=(0.99, 0.96, 0.88),
        stroke_rgb=(0.82, 0.60, 0.16),
        title_rgb=(0.54, 0.34, 0.04),
    )

    canvas.add_section_heading("1", "1. Case Metadata, Team & Workflow Posture")
    canvas.add_key_value_grid(
        [
            ("Case Code & Lifecycle", f"{summary.case_code} - {summary.lifecycle_status.value} (v{summary.workflow_version})"),
            ("Handover Generated (UTC)", summary.generated_at.isoformat()),
            ("Handover Author", f"{summary.author_username} ({summary.author_role})"),
            ("Task Totals", f"Total {summary.task_summary.get('total', 0)} | Open {summary.task_summary.get('open', 0)} | In Progress {summary.task_summary.get('in_progress', 0)} | Blocked {summary.task_summary.get('blocked', 0)} | Overdue {summary.task_summary.get('overdue', 0)} | Completed {summary.task_summary.get('completed', 0)}"),
            ("Evidence Review Queue", f"Total {summary.evidence_review_summary.get('total', 0)} | Pending {summary.evidence_review_summary.get('pending_review', 0)} | Reviewed {summary.evidence_review_summary.get('reviewed', 0)} | Further Investigation {summary.evidence_review_summary.get('requires_further_investigation', 0)}"),
            ("Unresolved Entity Matches", f"{summary.unresolved_entity_candidates_count} candidate(s) awaiting human review"),
            ("Latest Report & Provenance", f"{summary.latest_report_reference.get('report_code') if summary.latest_report_reference else 'None'} | Provenance: {summary.provenance_status}"),
        ]
    )

    team_rows = [
        [
            str(m.get("username") or "-"),
            str(m.get("full_name") or "-"),
            str(m.get("role") or "-"),
            str(m.get("access_level") or "-"),
        ]
        for m in summary.team_members
    ]
    canvas.add_table(
        ["Username", "Full Name", "System Role", "Case Access"],
        team_rows,
        [110.0, 210.0, 95.0, CONTENT_WIDTH - 415.0],
    )

    canvas.add_section_heading("2", "2. Open & Completed Investigation Tasks")
    task_rows = [
        [
            t.task_code,
            t.title,
            t.status.value,
            t.priority.value,
            t.assigned_to_username or "Unassigned",
            "OVERDUE" if t.is_overdue else (t.due_at.strftime("%Y-%m-%d") if t.due_at else "-"),
        ]
        for t in (summary.open_tasks + summary.completed_tasks)[:80]
    ]
    canvas.add_table(
        ["Code", "Title", "Status", "Priority", "Assignee", "Due / Overdue"],
        task_rows,
        [66.0, 175.0, 74.0, 56.0, 78.0, CONTENT_WIDTH - 449.0],
        mono_cols={0, 5},
    )

    canvas.add_section_heading("3", "3. Recent Audited Activity & Handover Notes")
    if summary.analyst_handover_notes:
        canvas.add_subheading("Analyst Handover Notes")
        canvas.add_paragraph(summary.analyst_handover_notes)
    canvas.add_subheading("Outstanding Questions & Missing Information")
    for note in summary.outstanding_questions + summary.missing_information_notices:
        canvas.add_paragraph(f"* {note}", indent=6.0)

    act_rows = [
        [
            a.created_at.strftime("%Y-%m-%d %H:%M"),
            a.actor_username or "SYSTEM",
            a.action,
            a.decision.value,
            a.query_summary,
        ]
        for a in summary.recent_activity[:20]
    ]
    canvas.add_table(
        ["Timestamp", "Actor", "Action", "Decision", "Summary"],
        act_rows,
        [82.0, 78.0, 118.0, 62.0, CONTENT_WIDTH - 340.0],
        mono_cols={0, 2},
    )

    return canvas.finalize_pdf_bytes([])
