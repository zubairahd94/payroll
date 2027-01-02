"""Modal Add/Edit dialog for Departments, Employee Categories, and Payment Modes."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import MasterItem, SessionContext
from payroll_pro.services.master_service import MasterService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner


class MasterDialog(QDialog):
    """Reusable create/edit modal for Phase 2 master entities."""

    def __init__(
        self,
        master_service: MasterService,
        session: SessionContext,
        kind: str,
        label: str,
        editing_item: MasterItem | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = master_service
        self._session = session
        self._kind = kind
        self._label = label
        self._editing = editing_item
        self.saved_item: MasterItem | None = None

        is_edit = editing_item is not None
        self.setWindowTitle(f"Edit {label}" if is_edit else f"Add {label}")
        self.setModal(True)
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        heading = QLabel(f"Edit {label}" if is_edit else f"Add New {label}")
        heading.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        layout.addWidget(heading)

        self._banner = InfoBanner()
        layout.addWidget(self._banner)

        lbl_name = QLabel(f"{label} Name")
        lbl_name.setObjectName("FormLabel")
        self._name = QLineEdit()
        self._name.setPlaceholderText(f"Enter {label.lower()} name")
        self._name.setMaxLength(80)
        if editing_item is not None:
            self._name.setText(editing_item.name)
        layout.addWidget(lbl_name)
        layout.addWidget(self._name)

        lbl_desc = QLabel("Description (Optional)")
        lbl_desc.setObjectName("FormLabel")
        self._desc = QPlainTextEdit()
        self._desc.setPlaceholderText(f"Brief notes for this {label.lower()}...")
        self._desc.setFixedHeight(86)
        if editing_item is not None:
            self._desc.setPlainText(editing_item.description)
        layout.addWidget(lbl_desc)
        layout.addWidget(self._desc)

        self._active = QCheckBox(f"{label} is Active")
        self._active.setChecked(editing_item.is_active if editing_item is not None else True)
        layout.addWidget(self._active)

        layout.addSpacing(6)
        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)

        save_btn = QPushButton("Save Changes" if is_edit else f"Add {label}")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        layout.addLayout(btns)

        self._name.setFocus()

    def _on_save(self) -> None:
        self._banner.clear()
        try:
            if self._editing is None:
                self.saved_item = self._service.create_item(
                    self._session,
                    self._kind,
                    name=self._name.text(),
                    description=self._desc.toPlainText(),
                    is_active=self._active.isChecked(),
                )
            else:
                self.saved_item = self._service.update_item(
                    self._session,
                    self._kind,
                    item_id=self._editing.id,
                    name=self._name.text(),
                    description=self._desc.toPlainText(),
                    is_active=self._active.isChecked(),
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        except Exception as exc:
            self._banner.set_message(f"Unexpected error: {exc}", "danger")
            return
        self.accept()
