"""Front-end audit (12 Dec 2026): controls must be big enough to hit with a shaking thumb, and text readable.

These read the stylesheet, so they guard the rules; the sizes themselves were measured in a browser pane at 320 px.
"""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "app" / "static" / "app.css").read_text()


def rule(selector: str) -> str:
    m = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{(.*?)\}", CSS, re.S)
    assert m, selector
    return m.group(1)


def test_chips_and_selects_are_at_least_44px_tall():
    assert "min-height: 44px" in rule(".lang select, .chip") or "min-height: 44px" in rule(".chip")


def test_the_history_button_is_44px():
    body = rule(".icon-btn")
    assert "width: 44px" in body and "height: 44px" in body


def test_the_footer_emergency_links_have_a_44px_hit_area():
    body = rule(".fine a, .fine .link")
    assert "inline-block" in body and "min-width: 44px" in body


def test_the_beta_badge_is_readable():
    size = int(re.search(r"font-size:\s*(\d+)px", rule(".beta")).group(1))
    assert size >= 12


def test_the_code_box_shows_a_keyboard_focus_ring():
    assert re.search(r"#code-input:focus(-visible)?\s*\{[^}]*outline:\s*(?!none)\S", CSS)


def test_the_header_wraps_on_very_narrow_phones_instead_of_clipping_the_history_button():
    assert re.search(r"@media \(max-width: 360px\)\s*\{[^}]*\.top \{ flex-wrap: wrap;", CSS)


# ---- UI pass (12 Dec 2026): emergency card, toast, dark mode --------------------------------------------------------
HTML = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text()


def dark_block() -> str:
    m = re.search(r"@media \(prefers-color-scheme: dark\)\s*\{\s*:root\s*\{(.*?)\}", CSS, re.S)
    assert m, "no dark-mode variables"
    return m.group(1)


def var(block: str, name: str) -> str:
    m = re.search(r"--" + re.escape(name) + r":\s*(#[0-9a-fA-F]{6})", block)
    assert m, name
    return m.group(1)


def luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_the_emergency_call_button_is_big():
    body = rule(".card.emergency .call")
    assert "min-height: 56px" in body and "font-size: 20px" in body


def test_the_emergency_card_stays_in_view_and_the_orb_shrinks_to_make_room():
    assert "position: sticky" in rule(".card.emergency")
    assert 'body[data-state="emergency"] .orb' in CSS


def test_the_toast_never_covers_the_controls():
    body = rule(".toast")
    assert "bottom: 150px" not in body and re.search(r"top:\s*calc\(", body)


def test_dark_mode_exists_and_the_page_declares_both_schemes():
    assert "color-scheme: light dark" in CSS
    assert HTML.count('name="theme-color"') >= 2 and "prefers-color-scheme: dark" in HTML


def test_dark_mode_text_is_readable_on_its_surfaces():
    d = dark_block()
    for fg, bg in [("fg", "bg"), ("fg", "panel"), ("mut", "bg"), ("mut", "panel"), ("accent-ink", "panel"),
                   ("danger-ink", "panel"), ("danger-ink", "red-50"), ("red-900", "red-50")]:
        assert contrast(var(d, fg), var(d, bg)) >= 4.5, (fg, bg, contrast(var(d, fg), var(d, bg)))


def test_no_surface_is_hard_coded_white_so_dark_mode_cannot_leave_white_patches():
    leftovers = re.findall(r"background(?:-color)?:\s*(?:#fff|#ffffff)\b", CSS)
    assert len(leftovers) <= 2, leftovers  # the print rule only


def test_no_toast_is_raised_over_an_emergency_card():
    js = (Path(__file__).resolve().parents[1] / "app" / "static" / "app.js").read_text()
    assert 'if (r.voice_problem && !r.emergency) toast(' in js
    assert 'if (!ok) toast("Voice is unavailable' not in js


def test_the_header_and_rating_chip_follow_the_theme():
    assert "background: var(--header)" in CSS and "background: var(--rate-bg)" in CSS


def test_the_glass_touches_are_cheap_and_respect_reduced_motion():
    assert "inset 0 1px 0 rgba(255, 255, 255, 0.4)" in rule(".ctl.primary svg")  # a highlight, not another blur layer
    assert "inset 0 1px 0 var(--glass-hi)" in rule(".lang select, .chip")
    assert CSS.count("backdrop-filter: blur") <= 10  # 5 surfaces x 2; blur is costly on cheap phones
    assert ".ctl svg" in CSS.split("prefers-reduced-motion: reduce", 1)[1]
