"""P5 search/add/resource browser fixture; no real provider or existing database."""
from fastapi import Body
import uvicorn

from app.providers.bangumi import Subject
from test_bangumi_provider import slim
from test_collections import Fake
from ui_history_fixture import ROOT, create_fixture
from app.static import mount_frontend


def create_p5_fixture():
    app = create_fixture(port=18008, mount_static=False)

    class Provider(Fake):
        def subject(self, subject_id):
            # Explicit missing-poster case, with no browser network dependency.
            return Subject.model_validate(slim(subject_id) | {'images': None})

    provider = Provider()
    app.state.collections.provider = provider

    @app.get('/__p5')
    def observations():
        return {'writes': provider.writes}

    @app.post('/__p5')
    def control(reject: bool = Body(False), lose_response: bool = Body(False)):
        provider.write_failure = 'reject' if reject else 'lost' if lose_response else None
        provider.unreadable = False
        return {'ok': True}

    mount_frontend(app, ROOT / 'frontend/dist')
    return app
