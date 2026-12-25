import subprocess
from pathlib import Path


def test_safe_dom_treats_malicious_title_quote_and_link_as_text() -> None:
    script = Path(__file__).with_name("test_xss_dom.mjs")
    result = subprocess.run(
        ["node", str(script)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "xss_dom_ok" in result.stdout
