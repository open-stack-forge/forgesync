STYLESHEET = """
QFrame#sidebar {
    background: #2C3038;
}
QLabel#brand {
    color: #F4F0EA;
    font-size: 20px;
    font-weight: 650;
}
QLabel#brandSub {
    color: #C8BEB4;
    font-size: 12px;
}
QListWidget#accounts {
    background: #2C3038;
    color: #F4F0EA;
    border: none;
    outline: none;
    font-size: 13px;
}
QListWidget#accounts::item {
    padding: 8px 10px;
    border-left: 3px solid transparent;
}
QListWidget#accounts::item:selected {
    background: #3A404A;
    border-left: 3px solid #E08A45;
}
QLabel#accountTitle {
    font-size: 20px;
    font-weight: 650;
}
QLabel#accountSubtitle {
    color: #5E584F;
}
QFrame#activityPane {
    background: #F6F3EE;
    border-top: 1px solid #E2D9CE;
}
QLabel#activityTitle {
    font-weight: 650;
}
QLabel#banner {
    background: #F4E2C4;
    color: #3A2A16;
    padding: 8px 12px;
}
QPushButton#primary {
    background: #C46A2F;
    color: #FFFFFF;
    border: none;
    padding: 6px 14px;
    border-radius: 4px;
}
QPushButton#primary:disabled {
    background: #E2C2AE;
    color: #FFF8F3;
}
QPlainTextEdit#activityLog {
    background: #F6F3EE;
    border: none;
    font-family: "Noto Sans Mono", "DejaVu Sans Mono", monospace;
    font-size: 12px;
}
"""
