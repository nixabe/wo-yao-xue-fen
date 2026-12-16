"""
Interface language. The HR workspace, the sidebar and the navigation follow the choice; the research pages and the
text the AI wrote (claims, evidence, auditor reasons) stay in English, the language of the records and the report.

    from i18n import L
    st.button(L("Save", "儲存"))
"""
import streamlit as st

LANGUAGES = {"en": "English", "zh": "繁體中文"}


def lang() -> str:
    return st.session_state.get("lang") or "en"


def zh() -> bool:
    return lang() == "zh"


def L(en: str, zh_text: str) -> str:
    """The text in the current language."""
    return zh_text if zh() else en


DEPARTMENTS_ZH = {"Customer Support": "客服部", "Management": "管理部", "Product": "產品部", "R&D": "研發部",
                  "Sales": "業務部"}


def dept(name: str) -> str:
    return DEPARTMENTS_ZH.get(name, name) if zh() else name
