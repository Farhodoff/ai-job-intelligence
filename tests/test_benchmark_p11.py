from tests.benchmark_p11 import run_benchmark


def test_labeled_fixture_benchmark_runs() -> None:
    report = run_benchmark()
    assert report["fixtures"] == 14
    assert "overseas_employment" in report["fields"]
    assert "uzbekistan_eligibility" in report["fields"]
