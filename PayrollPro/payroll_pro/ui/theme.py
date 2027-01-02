"""Design tokens and QSS stylesheet for Payroll Pro (navy sidebar + light workspace)."""

from __future__ import annotations

# Color tokens
NAVY_950 = "#0B1220"
NAVY_900 = "#0F172A"
NAVY_800 = "#1E293B"
NAVY_700 = "#334155"

PRIMARY = "#2563EB"
PRIMARY_HOVER = "#1D4ED8"
PRIMARY_PRESSED = "#1E40AF"
PRIMARY_SOFT = "#EFF6FF"
PRIMARY_BORDER = "#BFDBFE"

BG_WORKSPACE = "#F1F5F9"
BG_CARD = "#FFFFFF"
BG_SUBTLE = "#F8FAFC"
BORDER = "#E2E8F0"
BORDER_STRONG = "#CBD5E1"

TEXT_PRIMARY = "#0F172A"
TEXT_SECONDARY = "#475569"
TEXT_MUTED = "#64748B"
TEXT_ON_DARK = "#F8FAFC"
TEXT_SIDEBAR_MUTED = "#94A3B8"

SUCCESS_BG = "#ECFDF5"
SUCCESS_TEXT = "#047857"
SUCCESS_BORDER = "#A7F3D0"

WARNING_BG = "#FFFBEB"
WARNING_TEXT = "#B45309"
WARNING_BORDER = "#FDE68A"

DANGER = "#DC2626"
DANGER_HOVER = "#B91C1C"
DANGER_BG = "#FEF2F2"
DANGER_TEXT = "#B91C1C"
DANGER_BORDER = "#FECACA"

FONT_FAMILY = '"Segoe UI", "Inter", "Noto Sans", "Liberation Sans", sans-serif'


def build_stylesheet() -> str:
    """Return the application-wide Qt Style Sheet."""
    return f"""
    * {{
        font-family: {FONT_FAMILY};
        font-size: 13px;
        color: {TEXT_PRIMARY};
    }}

    QMainWindow, QDialog, QWidget#WorkspaceRoot {{
        background-color: {BG_WORKSPACE};
    }}

    QWidget#WhiteSurface {{
        background-color: {BG_CARD};
    }}

    /* Scroll Areas */
    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {BORDER_STRONG};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {TEXT_MUTED};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {BORDER_STRONG};
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}

    /* Sidebar */
    QFrame#Sidebar {{
        background-color: {NAVY_900};
        border: none;
        border-right: 1px solid {NAVY_800};
    }}
    QFrame#SidebarBrand {{
        background-color: {NAVY_950};
        border: none;
        border-bottom: 1px solid {NAVY_800};
    }}
    QLabel#BrandTitle {{
        color: #FFFFFF;
        font-size: 16px;
        font-weight: 700;
        letter-spacing: 0.6px;
    }}
    QLabel#BrandSubtitle {{
        color: {TEXT_SIDEBAR_MUTED};
        font-size: 11px;
        font-weight: 500;
    }}
    QLabel#NavSectionLabel {{
        color: #64748B;
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 0.8px;
        padding: 12px 16px 4px 16px;
    }}
    QPushButton[navItem="true"] {{
        background-color: transparent;
        color: #CBD5E1;
        border: 1px solid transparent;
        border-radius: 7px;
        text-align: left;
        padding: 9px 14px;
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton[navItem="true"]:hover {{
        background-color: {NAVY_800};
        color: #FFFFFF;
    }}
    QPushButton[navItem="true"]:checked {{
        background-color: {PRIMARY};
        border: 1px solid #3B82F6;
        color: #FFFFFF;
        font-weight: 600;
    }}
    QPushButton[navItem="true"]:disabled {{
        color: #475569;
        background-color: transparent;
        border-color: transparent;
    }}
    QPushButton[navItem="true"]:focus {{
        outline: none;
        border: 1px solid #93C5FD;
    }}
    QFrame#SidebarFooter {{
        background-color: {NAVY_950};
        border: none;
        border-top: 1px solid {NAVY_800};
    }}
    QLabel#SidebarUserName {{
        color: #F8FAFC;
        font-size: 13px;
        font-weight: 600;
    }}
    QLabel#SidebarUserRole {{
        color: {TEXT_SIDEBAR_MUTED};
        font-size: 11px;
    }}
    QPushButton#SidebarLogoutBtn {{
        background-color: {NAVY_800};
        color: #E2E8F0;
        border: 1px solid {NAVY_700};
        border-radius: 6px;
        padding: 7px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#SidebarLogoutBtn:hover {{
        background-color: #991B1B;
        border-color: #B91C1C;
        color: #FFFFFF;
    }}

    /* Top Header */
    QFrame#TopHeader {{
        background-color: {BG_CARD};
        border: none;
        border-bottom: 1px solid {BORDER};
    }}
    QLabel#HeaderTitle {{
        font-size: 18px;
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}
    QLabel#HeaderBreadcrumb {{
        font-size: 12px;
        color: {TEXT_MUTED};
    }}

    /* Cards */
    QFrame#Card {{
        background-color: {BG_CARD};
        border: 1px solid {BORDER};
        border-radius: 10px;
    }}
    QFrame#SubtleCard {{
        background-color: {BG_SUBTLE};
        border: 1px solid {BORDER};
        border-radius: 8px;
    }}
    QFrame#AuthBrandPanel {{
        background-color: {NAVY_900};
        border: none;
    }}
    QLabel#CardTitle {{
        font-size: 14px;
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}
    QLabel#CardSubtitle {{
        font-size: 12px;
        color: {TEXT_MUTED};
    }}
    QLabel#StatValue {{
        font-size: 26px;
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}
    QLabel#StatLabel {{
        font-size: 12px;
        font-weight: 600;
        color: {TEXT_MUTED};
    }}
    QLabel#StatHint {{
        font-size: 11px;
        color: {TEXT_SECONDARY};
    }}
    QLabel#PageTitle {{
        font-size: 20px;
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}
    QLabel#PageSubtitle {{
        font-size: 13px;
        color: {TEXT_SECONDARY};
    }}
    QLabel#FormLabel {{
        font-size: 12px;
        font-weight: 600;
        color: {TEXT_SECONDARY};
    }}

    /* Inputs */
    QLineEdit, QComboBox, QDateEdit, QPlainTextEdit, QTextEdit {{
        background-color: {BG_CARD};
        border: 1px solid {BORDER_STRONG};
        border-radius: 6px;
        padding: 7px 10px;
        color: {TEXT_PRIMARY};
        selection-background-color: {PRIMARY};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
        border: 1.5px solid {PRIMARY};
        background-color: #FFFFFF;
    }}
    QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled {{
        background-color: {BG_SUBTLE};
        color: {TEXT_MUTED};
        border-color: {BORDER};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {BG_CARD};
        border: 1px solid {BORDER_STRONG};
        selection-background-color: {PRIMARY_SOFT};
        selection-color: {PRIMARY_PRESSED};
        padding: 4px;
        outline: 0;
    }}

    /* Checkboxes */
    QCheckBox {{
        spacing: 8px;
        color: {TEXT_PRIMARY};
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border: 1.5px solid {BORDER_STRONG};
        border-radius: 4px;
        background-color: {BG_CARD};
    }}
    QCheckBox::indicator:checked {{
        background-color: {PRIMARY};
        border-color: {PRIMARY};
    }}

    /* Buttons */
    QPushButton {{
        background-color: {BG_CARD};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_STRONG};
        border-radius: 6px;
        padding: 7px 14px;
        font-weight: 600;
        font-size: 13px;
    }}
    QPushButton:hover {{
        background-color: {BG_SUBTLE};
        border-color: #94A3B8;
    }}
    QPushButton:pressed {{
        background-color: #E2E8F0;
    }}
    QPushButton:focus {{
        border: 1.5px solid {PRIMARY};
        outline: none;
    }}
    QPushButton:disabled {{
        background-color: {BG_SUBTLE};
        color: #94A3B8;
        border-color: {BORDER};
    }}

    QPushButton[variant="primary"] {{
        background-color: {PRIMARY};
        color: #FFFFFF;
        border: 1px solid {PRIMARY};
    }}
    QPushButton[variant="primary"]:hover {{
        background-color: {PRIMARY_HOVER};
        border-color: {PRIMARY_HOVER};
    }}
    QPushButton[variant="primary"]:pressed {{
        background-color: {PRIMARY_PRESSED};
    }}
    QPushButton[variant="primary"]:disabled {{
        background-color: #93C5FD;
        border-color: #93C5FD;
        color: #EFF6FF;
    }}

    QPushButton[variant="danger"] {{
        background-color: {BG_CARD};
        color: {DANGER_TEXT};
        border: 1px solid {DANGER_BORDER};
    }}
    QPushButton[variant="danger"]:hover {{
        background-color: {DANGER_BG};
        border-color: {DANGER};
    }}
    QPushButton[variant="danger"]:disabled {{
        background-color: {BG_SUBTLE};
        color: #94A3B8;
        border-color: {BORDER};
    }}
    QPushButton[variant="danger_solid"] {{
        background-color: {DANGER};
        color: #FFFFFF;
        border: 1px solid {DANGER};
    }}
    QPushButton[variant="danger_solid"]:hover {{
        background-color: {DANGER_HOVER};
    }}
    QPushButton[variant="danger_solid"]:disabled {{
        background-color: #FCA5A5;
        color: #FEF2F2;
        border-color: #FCA5A5;
    }}

    QPushButton[variant="ghost"] {{
        background-color: transparent;
        color: {TEXT_SECONDARY};
        border: 1px solid transparent;
        padding: 5px 10px;
    }}
    QPushButton[variant="ghost"]:hover {{
        background-color: {BG_SUBTLE};
        color: {TEXT_PRIMARY};
    }}

    /* Tables */
    QTableWidget, QTableView {{
        background-color: {BG_CARD};
        alternate-background-color: {BG_SUBTLE};
        border: 1px solid {BORDER};
        border-radius: 8px;
        gridline-color: {BORDER};
        selection-background-color: {PRIMARY_SOFT};
        selection-color: {TEXT_PRIMARY};
        outline: 0;
    }}
    QTableWidget::item, QTableView::item {{
        padding: 6px 10px;
        border-bottom: 1px solid #F1F5F9;
    }}
    QHeaderView::section {{
        background-color: {BG_SUBTLE};
        color: {TEXT_SECONDARY};
        border: none;
        border-bottom: 1px solid {BORDER};
        border-right: 1px solid {BORDER};
        padding: 9px 10px;
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.4px;
    }}
    QHeaderView::section:last {{
        border-right: none;
    }}
    QTableCornerButton::section {{
        background-color: {BG_SUBTLE};
        border: none;
        border-bottom: 1px solid {BORDER};
    }}

    /* Banners */
    QFrame[banner="info"] {{
        background-color: {PRIMARY_SOFT};
        border: 1px solid {PRIMARY_BORDER};
        border-radius: 8px;
    }}
    QFrame[banner="warning"] {{
        background-color: {WARNING_BG};
        border: 1px solid {WARNING_BORDER};
        border-radius: 8px;
    }}
    QFrame[banner="danger"] {{
        background-color: {DANGER_BG};
        border: 1px solid {DANGER_BORDER};
        border-radius: 8px;
    }}
    QFrame[banner="success"] {{
        background-color: {SUCCESS_BG};
        border: 1px solid {SUCCESS_BORDER};
        border-radius: 8px;
    }}

    /* Message Boxes */
    QMessageBox {{
        background-color: {BG_CARD};
    }}
    QMessageBox QLabel {{
        color: {TEXT_PRIMARY};
        font-size: 13px;
    }}

    /* Tabs */
    QTabWidget::pane {{
        border: 1px solid {BORDER};
        border-radius: 8px;
        background-color: {BG_CARD};
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: {BG_SUBTLE};
        color: {TEXT_SECONDARY};
        border: 1px solid {BORDER};
        border-bottom: none;
        border-top-left-radius: 7px;
        border-top-right-radius: 7px;
        padding: 9px 18px;
        margin-right: 4px;
        font-weight: 600;
        font-size: 13px;
    }}
    QTabBar::tab:hover {{
        background-color: #E2E8F0;
        color: {TEXT_PRIMARY};
    }}
    QTabBar::tab:selected {{
        background-color: {BG_CARD};
        color: {PRIMARY_PRESSED};
        border-bottom: 2px solid {PRIMARY};
    }}

    /* Tooltips */
    QToolTip {{
        background-color: {NAVY_900};
        color: #FFFFFF;
        border: 1px solid {NAVY_700};
        border-radius: 4px;
        padding: 5px 8px;
        font-size: 12px;
    }}
    """
