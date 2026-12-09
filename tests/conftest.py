import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp(tmp_path_factory):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    # Keep the recent-reels list etc. out of the real ~/.config.
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(tmp_path_factory.mktemp("settings")),
    )
    app = QApplication.instance() or QApplication([])
    app.setOrganizationName("film-scanner-tests")
    return app


@pytest.fixture
def clean_settings(qapp):
    from PySide6.QtCore import QSettings

    QSettings().clear()


def wait_for(qapp, condition, timeout_ms=10000):
    from PySide6.QtCore import QDeadlineTimer, QThread

    deadline = QDeadlineTimer(timeout_ms)
    while not condition():
        assert not deadline.hasExpired(), "timed out"
        qapp.processEvents()
        QThread.msleep(10)
