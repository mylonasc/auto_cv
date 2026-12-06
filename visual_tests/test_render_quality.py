"""TRF-05 opt-in render-quality checks: real XeLaTeX and poppler, no fakes.

This directory is intentionally outside ``tests/`` so the default sandboxed
suite never collects it and its process guards never apply. Everything here
requires local XeLaTeX and poppler-utils and runs only on explicit request:

    datastore=$(mktemp -d /tmp/opencode/auto_cv_visual.XXXXXX)
    AUTO_CV_DATA_ROOT="$datastore" .venv/bin/python -m pytest -q visual_tests/

Only synthetic CVs are compiled; the seeded verbose CV exists solely in the
temporary data root above. Nothing is written to the checkout, and no model or
network call is made. Rendered PDFs, page PNGs and JSON quality reports are
left under ``$datastore/visual`` for human review.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

import pytest

from src.composition import EntryListSection, ProjectEntry
from src.domain import CVData, CandidateMetadata, CVTemplateData, ExperienceSectionData
from src.render_pipeline import render_draft
from src.pdf_quality import build_report, parse_word_pages
from src.template_import import import_builtin_template
from src.documents import FullCVDocument
from src.tex_compiler import compile_latex_with_transcript

ROOT = Path(__file__).resolve().parents[1]
RUNS = [("default_cv", "Classic narrow work-experience rows"),
        ("template2", "Wide full-width work-experience rows")]


def representative_cv(template_id: str) -> CVData:
    long_bullet = ("Led Python delivery across a multi-team programme with a deliberately long bullet "
                   "that wraps across the row to expose indentation, wrapping and overflow behaviour.")
    return CVData(
        candidate=CandidateMetadata(candidate_id="visual", full_name="Visual Check"),
        personal_statement="Synthetic statement for render-quality review.",
        content_format="latex",
        cv_template=CVTemplateData(template_id=template_id),
        experience_sections=[
            ExperienceSectionData(company="Acme Corp", position="Senior Engineer",
                                  duration="2020 -- 2024", text_items=[long_bullet, "Shipped LaTeX tooling."]),
            ExperienceSectionData(company="Beta Ltd", position="Engineer",
                                  duration="2018 -- 2020", text_items=["Did admin work with Python."]),
        ])


def bbox_xml(pdf: Path) -> str:
    return subprocess.run(["pdftotext", "-bbox", str(pdf), "-"], capture_output=True,
                          text=True, check=True, timeout=30).stdout


def first_bullet_xmin(xml: str) -> float:
    pages, _sizes = parse_word_pages(xml)
    for page in pages:
        for word in page:
            if "Python" in word.text:
                return word.x_min
    raise AssertionError("representative bullet text missing from the rendered PDF")


@pytest.mark.parametrize("template_id,label", RUNS)
@pytest.mark.parametrize("variant", ["composed", "legacy"])
def test_starter_compiles_clean_boxes_and_records_quality(template_id, label, variant, tmp_path, monkeypatch):
    datastore = Path(os.environ.get("AUTO_CV_DATA_ROOT", tmp_path / "data"))
    monkeypatch.setenv("AUTO_CV_DATA_ROOT", str(datastore))
    out = datastore / "visual" / template_id / variant
    out.mkdir(parents=True, exist_ok=True)

    source = representative_cv(template_id)
    source.document = None
    if variant == "composed":
        imported = import_builtin_template(source, root=ROOT, new_template_id="visual", name="Visual")
        composed = imported.cv.model_copy(deep=True)
        composed.document.sections.insert(
            1, EntryListSection(kind="entries", id="projects", title="Personal projects",
                                entries=[ProjectEntry(id="p1", name="Renderer probe",
                                                      technologies=["Python", "LaTeX"],
                                                      bullets=["Wrapped bullet for the entries fragment."])]))
        rendered = render_draft(composed, imported.package, timeout=120)
        content, transcript, latex, identity = rendered.pdf_bytes, rendered.transcript, rendered.latex, rendered.input_id
    else:
        prepared = FullCVDocument.from_cv(source).prepare_latex()
        content, transcript = compile_latex_with_transcript(prepared.latex, prepared.resources, timeout=120)
        latex, identity = prepared.latex, prepared.manifest.latex_sha256
    pdf = out / "cv.pdf"
    pdf.write_bytes(content)
    (out / "assembled.tex").write_text(latex, encoding="utf-8")
    (out / "transcript.txt").write_text(transcript, encoding="utf-8")
    subprocess.run(["pdftoppm", "-png", "-r", "80", str(pdf), str(out / "page")],
                   check=True, timeout=60)

    xml = bbox_xml(pdf)
    report = build_report(identity, transcript, xml)
    (out / "quality.json").write_text(json.dumps({
        "starter": template_id, "label": label, "variant": variant, "input_id": report.input_id,
        "pages": report.pages, "words": report.words,
        "overfull_count": report.overfull_count,
        "overfulls": [item.__dict__ for item in report.overfulls],
        "overlaps": [item.__dict__ for item in report.overlaps],
        "outside_page": [item.__dict__ for item in report.outside_page],
        "missing_glyphs": list(report.missing_glyphs), "omitted": report.omitted,
    }, indent=2), encoding="utf-8")

    assert report.pages >= 1 and report.words > 100
    assert report.overlaps == (), f"{template_id}/{variant} word boxes overlap: {report.overlaps[:3]}"
    assert report.outside_page == (), f"{template_id} words escaped the page: {report.outside_page[:3]}"
    hard_missing = [item for item in report.missing_glyphs if item.startswith('Missing character')]
    assert hard_missing == [], f"{template_id} glyphs missing from the PDF: {hard_missing[:3]}"
    if report.missing_glyphs:
        print(f"[{template_id}] font substitutions (recorded, not failing): {report.missing_glyphs[:3]}")
    print(f"\n[{template_id}] {report.words} words, {report.overfull_count} overfull warnings; "
          f"artifacts: {out}")


def test_wide_starter_bullets_start_left_of_classic(tmp_path, monkeypatch):
    xmin = {}
    for template_id, _label in RUNS:
        imported = import_builtin_template(representative_cv(template_id), root=ROOT,
                                           new_template_id="visual", name="Visual")
        rendered = render_draft(imported.cv, imported.package, timeout=120)
        with tempfile.TemporaryDirectory(prefix="auto_cv_visual_", dir="/tmp/opencode") as folder:
            pdf = Path(folder) / "cv.pdf"
            pdf.write_bytes(rendered.pdf_bytes)
            xmin[template_id] = first_bullet_xmin(bbox_xml(pdf))
    assert xmin["template2"] < xmin["default_cv"], xmin
    print(f"\nfirst-bullet xMin: classic={xmin['default_cv']:.1f}pt wide={xmin['template2']:.1f}pt")


def test_dense_starter_education_entries_do_not_overlap(tmp_path, monkeypatch):
    """Regression: the unified education grid must not overprint entries.

    Renders template2 through both the composed Studio path and the legacy
    static path, then scans the education band for intersecting word boxes.
    A too-tight entry separator once dragged the second institution row onto
    the first advisor line; the generic overlap scan cannot name the section,
    so this test scopes the check and reports it explicitly.
    """
    from src.composed_rendering import prepare_composed
    from src.documents import FullCVDocument
    from src.pdf_quality import find_overlaps, parse_word_pages
    from src.rendering import materialize_resources

    datastore = Path(os.environ.get("AUTO_CV_DATA_ROOT", tmp_path / "data"))
    monkeypatch.setenv("AUTO_CV_DATA_ROOT", str(datastore))
    variants = {}
    source = representative_cv("template2")
    draft = import_builtin_template(source.model_copy(deep=True), root=ROOT,
                                    new_template_id="visual", name="Visual")
    variants["composed"] = prepare_composed(FullCVDocument.from_cv(draft.cv), draft.package)
    legacy_cv = source.model_copy(deep=True)
    assert legacy_cv.document is None and legacy_cv.cv_template.revision is None
    variants["legacy"] = FullCVDocument.from_cv(legacy_cv).prepare_latex()
    rendered_pages = {}
    for variant, prepared in variants.items():
        with tempfile.TemporaryDirectory(prefix="auto_cv_visual_", dir="/tmp/opencode") as folder:
            folder = Path(folder)
            (folder / "temp.tex").write_text(prepared.latex)
            materialize_resources(prepared.resources, folder)
            subprocess.run(["xelatex", "-no-shell-escape", "-file-line-error",
                            "-interaction=nonstopmode", "-halt-on-error",
                            "-output-directory", str(folder), "temp.tex"],
                           capture_output=True, cwd=folder, check=True, timeout=120)
            pages, _sizes = parse_word_pages(bbox_xml(folder / "temp.pdf"))
            rendered_pages[variant] = pages
    for variant, pages in rendered_pages.items():
        words = [word for page in pages for word in page]
        # Include the following heading: the old education-only band excluded
        # exactly the cross-section collision reported by the user.
        advisor = next(word for word in words if word.text == 'Hiptmair')
        heading = next(word for word in words if word.text == 'Technical')
        assert heading.page > advisor.page or (
            heading.page == advisor.page and heading.y_min - advisor.y_max >= 6.0
        ), f"{variant}: Technical Strengths heading overlaps/crowds the final Education line"
        texts = [word.text for word in words]
        start = texts.index("Education")
        end = texts.index("Technical", start)
        band = words[start:end]
        assert len(band) > 10, f"{variant}: education band too small to scan"
        overlaps, _total = find_overlaps([band])
        assert overlaps == (), f"{variant}: education entries overlap: {overlaps[:3]}"
        lines: list[list] = []
        for word in sorted(band, key=lambda item: (item.y_min + item.y_max) / 2):
            center = (word.y_min + word.y_max) / 2
            if lines and abs(center - lines[-1][0]) <= 2.0:
                lines[-1][1].append(word)
                lines[-1][0] = sum((item.y_min + item.y_max) / 2 for item in lines[-1][1]) / len(lines[-1][1])
            else:
                lines.append([center, [word]])
        tops = sorted(min(word.y_min for word in line) for _, line in lines)
        gaps = [later - earlier for earlier, later in zip(tops, tops[1:])]
        assert gaps and min(gaps) > 3.0, f"{variant}: education lines collide: min gap {min(gaps) if gaps else None}"
    print("\n[template2] education band overlap-free on composed and legacy paths")


def _ordered_words(pdf: Path) -> list[str]:
    import xml.etree.ElementTree as ET
    root = ET.fromstring(bbox_xml(pdf))
    return ["".join(word.itertext()) for page in root.findall(".//{*}page") for word in page.findall("{*}word")]


@pytest.mark.parametrize("template_id,label", RUNS)
def test_structured_import_renders_identical_words_to_legacy(template_id, label, tmp_path, monkeypatch):
    """Structured sections must preserve every word in order versus legacy."""
    from src.documents import FullCVDocument
    from src.rendering import materialize_resources
    datastore = Path(os.environ.get("AUTO_CV_DATA_ROOT", tmp_path / "data"))
    monkeypatch.setenv("AUTO_CV_DATA_ROOT", str(datastore))
    source = representative_cv(template_id)
    words = {}
    for variant in ("structured", "legacy"):
        if variant == "legacy":
            # Identical content through the historical path: no composition,
            # no managed revision, registry-resolved entry and fragments.
            legacy_cv = source.model_copy(deep=True)
            assert legacy_cv.document is None and legacy_cv.cv_template.revision is None
            prepared = FullCVDocument.from_cv(legacy_cv).prepare_latex()
        else:
            cv = source.model_copy(deep=True)
            draft = import_builtin_template(cv, root=ROOT, new_template_id="visual", name="Visual")
            from src.composed_rendering import prepare_composed
            prepared = prepare_composed(FullCVDocument.from_cv(draft.cv), draft.package)
        with tempfile.TemporaryDirectory(prefix="auto_cv_visual_", dir="/tmp/opencode") as folder:
            folder = Path(folder)
            (folder / "temp.tex").write_text(prepared.latex)
            materialize_resources(prepared.resources, folder)
            subprocess.run(["xelatex", "-no-shell-escape", "-file-line-error",
                            "-interaction=nonstopmode", "-halt-on-error",
                            "-output-directory", str(folder), "temp.tex"],
                           capture_output=True, cwd=folder, check=True, timeout=120)
            words[variant] = _ordered_words(folder / "temp.pdf")
            (folder / "temp.pdf").unlink(missing_ok=True)
    assert words["structured"] == words["legacy"], (
        f"{template_id}: structured import changed rendered words")
    print(f"\n[{template_id}] structured render preserves all {len(words['structured'])} words in order")
