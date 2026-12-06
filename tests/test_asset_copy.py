"""Approved source-copy conventions, without modifying runtime CVs or packages."""

import json
from pathlib import Path
import re

import pytest

from src.cv_storage import load_cv_file, normalize_cv_data
from src.documents import FullCVDocument
from src.domain import CVTemplateData
from src.template_import import BUILTINS, import_builtin_template

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets'
JSON_ASSETS = ['full_cv.json', 'initial_master.json', 'experience_fields_oct25.json']


def experiences(filename):
    data = json.loads((ASSETS / filename).read_text())
    if isinstance(data, list):
        return data
    if 'experience_sections' in data:
        return data['experience_sections']
    return data['experience_section']['doc_section_items']


@pytest.mark.parametrize('filename', JSON_ASSETS)
def test_experience_copy_dates_punctuation_and_latex_percentages(filename):
    roles = experiences(filename)
    date_range = r'[A-Z][a-z]{2} \d{4} -- (?:[A-Z][a-z]{2} \d{4}|Present)'
    for role in roles:
        assert re.fullmatch(date_range, role['duration']), role['duration']
        if role['company'].startswith('Modulai'):
            assert role['duration'] == 'Feb 2025 -- Jun 2025'
        for bullet in role['text_items']:
            assert bullet.endswith('.'), bullet
            assert not re.search(r'(?<!\\)%', bullet), bullet
            assert not re.search(r'\\{2,}%', bullet), bullet
    bullets = '\n'.join(bullet for role in roles for bullet in role['text_items'])
    assert r'a reduction of up to 7\% in the false-positive rate' in bullets
    assert 'a more than tenfold speed improvement' in bullets
    assert 'visualizing and identifying trading signals' in bullets
    assert 'unanimously nominated by the examination panel' in bullets


@pytest.mark.parametrize('filename', JSON_ASSETS)
def test_shipped_cv_percentages_survive_production_latex_preparation(filename):
    path = ASSETS / filename
    if filename == 'full_cv.json':
        document = FullCVDocument.from_json(path)
    elif filename == 'initial_master.json':
        document = FullCVDocument.from_cv(load_cv_file(path, 'charilaos_mylonas'))
    else:
        source = normalize_cv_data(json.loads(path.read_text()), 'charilaos_mylonas')
        document = FullCVDocument.from_cv(source)
    for template_id in BUILTINS:
        document.cv_template = CVTemplateData(template_id=template_id)
        latex = document.prepare_latex().latex
        assert r'7\% in the false-positive rate' in latex
        assert '7% in the false-positive rate' not in latex
        if filename != 'full_cv.json':
            assert r'35\%' in latex and r'66.7\%' in latex


def test_default_experience_list_matches_the_first_boot_cv():
    seed = load_cv_file(ASSETS / 'initial_master.json', 'charilaos_mylonas')
    source = normalize_cv_data(experiences('experience_fields_oct25.json'), 'charilaos_mylonas')
    assert seed.experience_sections == source.experience_sections


def test_default_experiences_retain_merged_studio_and_working_copy_details():
    roles = experiences('initial_master.json')
    epam = roles[0]['text_items']
    # Evaluation and token savings are distinct accomplishments, not repeated
    # variants of the same combined bullet. Job-specific omissions must not
    # remove the original integration or authentication experience.
    assert len(epam) == 7
    assert sum('35\\%' in bullet for bullet in epam) == 1
    assert sum('66.7\\%' in bullet for bullet in epam) == 1
    assert any('systematic testing of agent performance and reliability' in bullet for bullet in epam)
    assert any('wealth management' in bullet for bullet in epam)
    assert any('tool-calling' in bullet and 'LLM-as-a-judge' in bullet for bullet in epam)
    assert any('two legacy systems' in bullet for bullet in epam)
    assert any('token-exchange service' in bullet for bullet in epam)
    assert 'XGBoost' in '\n'.join(roles[1]['text_items'])
    assert 'PyTorch, Transformers, scikit-learn' in '\n'.join(roles[2]['text_items'])
    assert any('time-series and graph-structured data' in bullet and 'wind energy' in bullet
               for bullet in roles[3]['text_items'])
    uqlab = roles[4]['text_items'][0]
    assert all(term in uqlab for term in (
        'UQLab', 'sensitivity analysis', 'regularized regression', 'high-dimensional bases',
        'low-rank tensor', 'polynomial chaos', 'orthogonal polynomials', 'MATLAB',
    ))
    for role in roles:
        assert len(role['text_items']) == len(set(role['text_items']))
    # Explicit user decision: do not promote the deselected IV-fitting draft.
    assert not any('IV curve fitting' in bullet for bullet in roles[5]['text_items'])
    assert any('visualizing and identifying trading signals' in bullet for bullet in roles[5]['text_items'])


def test_statements_use_american_spelling_and_approved_terminology():
    seed = load_cv_file(ASSETS / 'initial_master.json', 'charilaos_mylonas')
    text = '\n'.join([seed.personal_statement, *seed.alternative_statements,
                      (ASSETS / 'statements.txt').read_text(),
                      *((ASSETS / filename).read_text() for filename in JSON_ASSETS)])
    assert not re.search(r'\b(modelling|rigour|Modernised|Langchain|finetuning|Matlab|swiss)\b', text)
    assert 'LangGraph/LangChain' in text
    assert 'LLM fine-tuning' in text
    assert 'research contributions to applications' in text


@pytest.mark.parametrize('template_id', BUILTINS)
def test_starter_copy_survives_structured_import(template_id):
    source = load_cv_file(ASSETS / 'initial_master.json', 'charilaos_mylonas')
    source.cv_template = CVTemplateData(template_id=template_id)
    draft = import_builtin_template(source, root=ROOT, new_template_id='copy_review', name='Copy review')
    sections = {section.id: section for section in draft.cv.document.sections}
    assert all('Sept' not in entry.dates for entry in sections['education'].entries)
    skills = sections['skills']
    assert any('strong familiarity with core deep learning architectures' in group.items
               for group in skills.groups)
    groups = sections['other_information'].groups
    bullets = '\n'.join(item for group in groups for item in group.items)
    assert 'Serving as a mentor to Ph.D. students at ETH Zurich, by invitation.' in bullets
    assert r'\textit{Reviewer assignments}: Mechanical Systems' in bullets
    assert 'Best Paper Award' in bullets and 'at the 39th IMAC conference (Feb 2021).' in bullets
    assert all(item.endswith('.') for group in groups for item in group.items)
    # Deferred items stay intact; this is not a rewrite of the content schema.
    assert '6 MSc theses and semester projects and consulted on several others.' in bullets
    assert 'SIAM Gene Golub Scholarship' in bullets
    assert len(source.alternative_statements) == 3
    assert '\nSenior Machine Learning Engineer' in source.alternative_statements[2]
