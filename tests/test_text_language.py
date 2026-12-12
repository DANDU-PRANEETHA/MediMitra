"""Screen readers pick a voice from the `lang` attribute: Telugu text marked as English is read out as nonsense."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS = (Path(__file__).resolve().parents[1] / "app" / "static" / "app.js").read_text()


def test_swap_text_sets_the_language_of_what_it_shows():
    body = re.search(r"function swapText\(id, text\) \{(.*?)\n\}", JS, re.S).group(1)
    assert "setAttribute(\"lang\"" in body or "e.lang =" in body


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
@pytest.mark.parametrize("text,lang", [
    ("You have a cold. Please rest.", "en"),
    ("జ్వరం మరియు ఒళ్ళు నొప్పులు ఉన్నాయి", "te"),
    ("बुखार और शरीर दर्द है", "hi"),
    ("మీకు fever ఉంది, rest తీసుకోండి", "te"),
    ("", "en"),
])
def test_the_language_is_read_from_the_script_of_the_text(text, lang):
    fn = re.search(r"(function textLang\(.*?\n\})", JS, re.S).group(1)
    code = f"{fn}\nprocess.stdout.write(textLang({text!r}))"  # fixed test strings only
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    assert out == lang
