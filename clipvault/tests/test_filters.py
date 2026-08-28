import pytest

from clipvault.config import Settings
from clipvault.filters import CaptureFilter


@pytest.fixture
def settings():
    return Settings()


def test_plain_text_is_accepted(settings):
    accepted, reason = CaptureFilter(settings).check_text("hello", "Notepad")
    assert accepted and reason == ""


@pytest.mark.parametrize("text", ["", "   ", "\n\t "])
def test_blank_text_is_rejected(settings, text):
    assert CaptureFilter(settings).check_text(text)[0] is False


def test_oversized_text_is_rejected(settings):
    settings.max_text_chars = 10
    accepted, reason = CaptureFilter(settings).check_text("x" * 11)
    assert accepted is False and reason == "too long"


def test_password_manager_windows_are_ignored(settings):
    filt = CaptureFilter(settings)
    assert filt.check_text("hunter2", "Bitwarden - Google Chrome")[0] is False
    assert filt.check_text("hunter2", "1Password")[0] is False
    assert filt.check_text("hunter2", "Notepad")[0] is True


def test_user_regex_blocks_matching_text(settings):
    settings.ignore_patterns = [r"\bsk-[A-Za-z0-9]{8,}\b", r"BEGIN .*PRIVATE KEY"]
    filt = CaptureFilter(settings)
    assert filt.check_text("token sk-abcd1234efgh")[0] is False
    assert filt.check_text("-----BEGIN RSA PRIVATE KEY-----")[0] is False
    assert filt.check_text("a normal sentence")[0] is True


def test_broken_regex_does_not_disable_capture(settings):
    settings.ignore_patterns = ["(unclosed", "secret"]
    filt = CaptureFilter(settings)
    assert filt.check_text("hello")[0] is True       # the bad pattern is skipped
    assert filt.check_text("my secret")[0] is False  # the good one still applies


def test_capture_switches_can_be_turned_off(settings):
    settings.capture_text = False
    settings.capture_images = False
    filt = CaptureFilter(settings)
    assert filt.check_text("hello")[0] is False
    assert filt.check_image(10, 10)[0] is False


def test_image_bounds(settings):
    settings.max_image_pixels = 100
    filt = CaptureFilter(settings)
    assert filt.check_image(10, 10)[0] is True
    assert filt.check_image(20, 20)[0] is False
    assert filt.check_image(0, 5)[0] is False
    assert filt.check_image(10, 10, "KeePass")[0] is False
