"""Owned, temporary backend for real Playwright render checks; never normal data.

Seeds only synthetic completed analysis records so browser tests can exercise
the production render/download operations without invoking a model. Run as a
module from the checkout; Playwright owns this process and its teardown.
"""

import os
from pathlib import Path
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    scratch = '/tmp/opencode' if Path('/tmp/opencode').is_dir() else None
    with tempfile.TemporaryDirectory(prefix='auto_cv_browser_', dir=scratch) as data:
        os.environ.update(AUTO_CV_DATA_ROOT=data, CV_CUSTOMIZER_ROOT=str(root),
                          LANGCHAIN_TRACING_V2='false', LANGSMITH_TRACING='false')
        from server_application.backend.application import create_app
        from server_application.backend.core.paths import StoragePaths
        from server_application.backend.models.api_models import CVJobResult, SectionResult
        from server_application.backend.services.application import ApplicationServices
        from src.models import ModelFactory
        from visual_tests.test_render_quality import representative_cv
        import uvicorn

        def forbidden_model(*args, **kwargs):
            raise AssertionError('Visual browser tests must never construct a live model')

        ModelFactory.get_llm_model = forbidden_model
        services = ApplicationServices(StoragePaths(Path(data)))
        for length in ('short', 'multipage'):
            source = representative_cv('template2')
            source.candidate.candidate_id = 'charilaos_mylonas'
            if length == 'multipage':
                role = source.experience_sections[0]
                source.experience_sections = [role.model_copy(deep=True) for _ in range(10)]
                for index, role in enumerate(source.experience_sections):
                    role.company = f'Synthetic organization {index + 1}'
                    role.text_items = [role.text_items[0]] * 4
            if length == 'short':
                services.cvs.save(source.candidate.candidate_id, 'master', source)
            job = services.jobs.create_job(
                candidate=source.candidate.candidate_id,
                job_description=f'Visual layout: template2 {length}',
                cv_version_id='master', cv_snapshot=source,
            )
            result = CVJobResult(personal_statement=source.personal_statement, sections=[
                SectionResult(title='Work Experience', company=role.company, position=role.position,
                              duration=role.duration, section_score=8.0, items=[
                                  {'text': text, 'relevance_score': 8.0, 'kept': True}
                                  for text in role.text_items])
                for role in source.experience_sections
            ])
            services.jobs.update_job_status(job.id, 'succeeded', result=result)
        uvicorn.run(create_app(services=services), host='127.0.0.1', port=8019, log_level='warning')


if __name__ == '__main__':
    main()
