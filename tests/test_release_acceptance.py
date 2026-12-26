"""Regression for the standalone release harness's lazy provider binding."""
from pathlib import Path

from jobinja.api import create_app
from jobinja.storage import JsonApplicationStore
from run_release_acceptance import (
    FixtureProvider, approve_bundle, fixture_provider_patch, make_bundle,
    release_settings, scan, serve,
)


def test_release_harness_provider_requires_exact_synthetic_approval(tmp_path: Path):
    manifest = make_bundle(tmp_path)
    config = release_settings(tmp_path / "data", manifest)
    app = create_app(config)
    store = JsonApplicationStore(config["DATA_DIR"] / "applications.json")
    FixtureProvider.calls.clear()
    with fixture_provider_patch(), serve(app) as url:
        assert scan(url) == "partial"
        assert not FixtureProvider.calls
        assert len(store.records()) == 2
        assert all(record.evaluation is None for record in store.records())
        approve_bundle(manifest, config["RUBRIC_APPROVALS"])
        assert scan(url) == "partial"  # deliberately corrupt PDF
        assert FixtureProvider.calls == ["data"]
        result = next(r.evaluation for r in store.records() if r.evaluation)
        assert (result.provider, result.model, result.score) == ("openai", "synthetic", 35)
