"""The harness refuses to pass quietly without a browser."""
import pytest

from tests.browser_fixtures import INSTALL_HINT, BrowserMissing, launch_chromium


def test_a_missing_playwright_package_is_an_error_with_the_install_command(monkeypatch):
    import builtins

    real = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name.startswith("playwright"):
            raise ImportError("No module named 'playwright'")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    with pytest.raises(BrowserMissing, match="not installed") as raised:
        launch_chromium()
    assert INSTALL_HINT in str(raised.value)


def test_a_chromium_that_will_not_start_is_an_error_with_the_install_command_and_stops_playwright():
    class Playwright:
        stopped = False

        class chromium:
            @staticmethod
            def launch():
                raise OSError("Executable doesn't exist at /nowhere\nrun playwright install")

        def stop(self):
            Playwright.stopped = True

    class Start:
        def start(self):
            return Playwright()

    with pytest.raises(BrowserMissing, match="could not be started") as raised:
        launch_chromium(lambda: Start())
    assert "Executable doesn't exist" in str(raised.value) and INSTALL_HINT in str(raised.value)
    assert "run playwright install" not in str(raised.value).split("\n")[0]
    assert Playwright.stopped


def test_a_working_browser_is_returned_with_its_playwright():
    class Chromium:
        @staticmethod
        def launch():
            return "browser"

    class Playwright:
        chromium = Chromium

    class Start:
        def start(self):
            return Playwright()

    playwright, browser = launch_chromium(lambda: Start())
    assert (browser, playwright.chromium) == ("browser", Chromium)
