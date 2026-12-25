import importlib


def test_extract_and_ingest_packages_import_without_cycles() -> None:
    extract = importlib.import_module("app.extract")
    ingest = importlib.import_module("app.ingest")
    pipeline = importlib.import_module("app.extract.pipeline")
    engine = importlib.import_module("app.extract.engine")
    assert extract is not None
    assert ingest is not None
    assert hasattr(pipeline, "parse_source_job")
    assert hasattr(engine, "extract_from_html")
