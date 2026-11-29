from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from forgesync.autostart import apply_autostart
from forgesync.models import (
    ConfigError,
    normalize_debounce_seconds,
    normalize_interval,
    normalize_poll_seconds,
    normalize_theme,
)


class PreferencesDialog(QDialog):
    def __init__(self, store, parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("ForgeSync preferences")
        self.setMinimumWidth(480)
        settings = store.settings

        self.interval = QSpinBox()
        self.interval.setRange(1, 1440)
        self.interval.setSuffix(" min")
        self.interval.setValue(settings.sync_interval_minutes)
        self.instant = QCheckBox("Instant sync when local files change")
        self.instant.setChecked(settings.instant_sync)
        self.poll = QSpinBox()
        self.poll.setRange(15, 3600)
        self.poll.setSuffix(" s")
        self.poll.setValue(settings.remote_poll_seconds)
        self.debounce = QDoubleSpinBox()
        self.debounce.setRange(2.0, 5.0)
        self.debounce.setSingleStep(0.5)
        self.debounce.setSuffix(" s")
        self.debounce.setValue(settings.local_debounce_seconds)
        self.theme = QComboBox()
        self.theme.addItem("Follow system", "system")
        self.theme.addItem("Light", "light")
        self.theme.addItem("Dark", "dark")
        theme_index = max(0, self.theme.findData(settings.theme))
        self.theme.setCurrentIndex(theme_index)

        self.launch = QCheckBox("Launch ForgeSync when I log in")
        self.launch.setChecked(settings.launch_at_login)
        self.minimized = QCheckBox("Start with the window hidden when a tray is available")
        self.minimized.setChecked(settings.start_minimized)

        self.rclone = QLineEdit(settings.rclone_path)
        self.rclone.setPlaceholderText("Leave empty to use rclone on PATH")
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse)
        rclone_row = QHBoxLayout()
        rclone_row.addWidget(self.rclone, 1)
        rclone_row.addWidget(browse)

        self.google_id = QLineEdit(settings.google_client_id)
        self.google_secret = QLineEdit(settings.google_client_secret)
        self.google_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.ms_id = QLineEdit(settings.microsoft_client_id)
        self.ms_secret = QLineEdit(settings.microsoft_client_secret)
        self.ms_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.bwlimit = QLineEdit(settings.bwlimit)
        self.bwlimit.setPlaceholderText("Optional, for example 10M")

        form = QFormLayout()
        form.addRow("Theme", self.theme)
        form.addRow("Slow interval", self.interval)
        form.addRow("", self.instant)
        form.addRow("Cloud poll", self.poll)
        form.addRow("Local debounce", self.debounce)
        form.addRow("", self.launch)
        form.addRow("", self.minimized)
        form.addRow("rclone program", rclone_row)
        form.addRow("Bandwidth limit", self.bwlimit)
        form.addRow("Google client ID", self.google_id)
        form.addRow("Google client secret", self.google_secret)
        form.addRow("Microsoft client ID", self.ms_id)
        form.addRow("Microsoft client secret", self.ms_secret)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        chosen, _selected = QFileDialog.getOpenFileName(self, "Locate rclone")
        if chosen:
            self.rclone.setText(chosen)

    def _save(self) -> None:
        try:
            minutes = normalize_interval(int(self.interval.value()))
            poll = normalize_poll_seconds(int(self.poll.value()))
            debounce = normalize_debounce_seconds(float(self.debounce.value()))
            theme = normalize_theme(str(self.theme.currentData()))
        except ConfigError as exc:
            QMessageBox.warning(self, "Preferences", str(exc))
            return
        settings = self.store.settings
        settings.sync_interval_minutes = minutes
        settings.instant_sync = self.instant.isChecked()
        settings.remote_poll_seconds = poll
        settings.local_debounce_seconds = debounce
        settings.theme = theme
        settings.launch_at_login = self.launch.isChecked()
        settings.start_minimized = self.minimized.isChecked()
        settings.rclone_path = self.rclone.text().strip()
        settings.bwlimit = self.bwlimit.text().strip()
        settings.google_client_id = self.google_id.text().strip()
        settings.google_client_secret = self.google_secret.text().strip()
        settings.microsoft_client_id = self.ms_id.text().strip()
        settings.microsoft_client_secret = self.ms_secret.text().strip()
        try:
            self.store.save()
            apply_autostart(settings.launch_at_login)
        except ConfigError as exc:
            QMessageBox.warning(self, "Preferences", str(exc))
            return
        self.accept()
