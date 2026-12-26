"""Zippto Night Owl — Streamlit BI Dashboard with Light and Dark themes.

Run locally:
    streamlit run app.py
"""

from __future__ import annotations

import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import analysis as an

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Night Owl Performance | Zippto",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------------
# Centralized theme tokens (text/surface contrast checked against WCAG AA targets)
# ---------------------------------------------------------------------------
THEMES: dict[str, dict[str, str]] = {
    "light": {
        "name": "Light",
        "color_scheme": "light",
        "page_bg": "#F4F6F9",
        "sidebar_bg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "surface_alt": "#F1F5F9",
        "table_header_bg": "#0F172A",
        "table_header_text": "#FFFFFF",
        "table_row_alt": "#F8FAFC",
        "table_hover": "#EFF6FF",
        "text_primary": "#0F172A",
        "text_secondary": "#334155",
        "text_muted": "#475569",
        "heading": "#0F172A",
        "border": "#CBD5E1",
        "border_subtle": "#E2E8F0",
        "input_bg": "#FFFFFF",
        "input_text": "#0F172A",
        "dropdown_bg": "#FFFFFF",
        "dropdown_text": "#0F172A",
        "dropdown_hover": "#EFF6FF",
        "tag_bg": "#E0E7FF",
        "tag_text": "#1E3A8A",
        "btn_bg": "#FFFFFF",
        "btn_text": "#0F172A",
        "btn_hover": "#F1F5F9",
        "accent": "#1D4ED8",
        "accent_alt": "#1E40AF",
        "accent_text": "#FFFFFF",
        "accent_soft": "#EFF6FF",
        "accent_border": "#BFDBFE",
        "success": "#047857",
        "success_soft": "#ECFDF5",
        "success_border": "#A7F3D0",
        "warning": "#92400E",
        "warning_soft": "#FFFBEB",
        "warning_border": "#FDE68A",
        "danger": "#B91C1C",
        "danger_soft": "#FEF2F2",
        "danger_border": "#FECACA",
        "code_bg": "#F1F5F9",
        "code_text": "#0F172A",
        "chart_bg": "#FFFFFF",
        "chart_grid": "#E2E8F0",
        "chart_axis": "#475569",
        "chart_zero": "#0F172A",
        "chart_neutral": "#64748B",
        "tooltip_bg": "#0F172A",
        "tooltip_text": "#F8FAFC",
        "shadow": "0 1px 3px rgba(15, 23, 42, 0.06)",
    },
    "dark": {
        "name": "Dark",
        "color_scheme": "dark",
        "page_bg": "#0B1120",
        "sidebar_bg": "#111827",
        "card_bg": "#111827",
        "surface_alt": "#1E293B",
        "table_header_bg": "#1E293B",
        "table_header_text": "#F8FAFC",
        "table_row_alt": "#0F172A",
        "table_hover": "#1E293B",
        "text_primary": "#F8FAFC",
        "text_secondary": "#CBD5E1",
        "text_muted": "#94A3B8",
        "heading": "#FFFFFF",
        "border": "#334155",
        "border_subtle": "#1E293B",
        "input_bg": "#1E293B",
        "input_text": "#F8FAFC",
        "dropdown_bg": "#1E293B",
        "dropdown_text": "#F8FAFC",
        "dropdown_hover": "#334155",
        "tag_bg": "#1E3A8A",
        "tag_text": "#EFF6FF",
        "btn_bg": "#1E293B",
        "btn_text": "#F8FAFC",
        "btn_hover": "#334155",
        "accent": "#60A5FA",
        "accent_alt": "#3B82F6",
        "accent_text": "#0B1120",
        "accent_soft": "#172554",
        "accent_border": "#1D4ED8",
        "success": "#34D399",
        "success_soft": "#064E3B",
        "success_border": "#059669",
        "warning": "#FBBF24",
        "warning_soft": "#451A03",
        "warning_border": "#B45309",
        "danger": "#F87171",
        "danger_soft": "#450A0A",
        "danger_border": "#B91C1C",
        "code_bg": "#1E293B",
        "code_text": "#F8FAFC",
        "chart_bg": "#111827",
        "chart_grid": "#1E293B",
        "chart_axis": "#CBD5E1",
        "chart_zero": "#94A3B8",
        "chart_neutral": "#94A3B8",
        "tooltip_bg": "#F8FAFC",
        "tooltip_text": "#0F172A",
        "shadow": "0 1px 4px rgba(0, 0, 0, 0.45)",
    },
}

PERIOD_POST_LAUNCH = "Since Launch (W9–W16)"
PERIOD_ALL_WEEKS = "All 16 Weeks (W1–W16)"
PERIOD_CUSTOM = "Custom Weeks"

EXP_ALL = "All Users (Control + Free Delivery)"
EXP_CONTROL = "Control (₹25 night fee)"
EXP_TREAT = "Free Delivery (₹0 night fee)"


FIXED_SCOPE_TOOLTIP = "This calculation uses the complete dataset/cohort and is not affected by dashboard filters."

# ---------------------------------------------------------------------------
# Theme session state & global CSS injector
# ---------------------------------------------------------------------------
if "theme_mode" not in st.session_state:
    st.session_state["theme_mode"] = "light"


def _sync_theme() -> None:
    chosen = st.session_state.get("theme_segmented")
    if chosen in ("light", "dark"):
        st.session_state["theme_mode"] = chosen


def _inject_theme_css(t: dict[str, str]) -> None:
    """Inject comprehensive global CSS so no Streamlit default clashes with our tokens."""
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        :root {{
            color-scheme: {t['color_scheme']};
        }}

        html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
            background-color: {t['page_bg']} !important;
            color: {t['text_primary']} !important;
        }}

        header[data-testid="stHeader"] {{
            background-color: {t['page_bg']} !important;
            border-bottom: 1px solid {t['border_subtle']} !important;
        }}
        header[data-testid="stHeader"] * {{
            color: {t['text_secondary']} !important;
        }}

        /* Sidebar stays themed consistently if opened */
        section[data-testid="stSidebar"] {{
            background-color: {t['sidebar_bg']} !important;
            border-right: 1px solid {t['border']} !important;
        }}
        section[data-testid="stSidebar"] * {{
            color: {t['text_primary']} !important;
        }}
        /* Hide empty sidebar controls since filters are inline */
        section[data-testid="stSidebar"], button[data-testid="collapsedControl"] {{
            display: none !important;
        }}

        .block-container {{
            padding-top: 1.35rem;
            padding-bottom: 2.5rem;
            max-width: 1280px;
        }}

        /* Global typography defaults — never inherit invisible colors */
        h1, h2, h3, h4, h5, h6 {{
            color: {t['heading']} !important;
        }}
        p, li, label, small,
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stMarkdownContainer"] span,
        [data-testid="stMarkdownContainer"] strong,
        [data-testid="stMarkdownContainer"] em {{
            color: {t['text_primary']};
        }}
        [data-testid="stCaptionContainer"],
        [data-testid="stCaptionContainer"] p,
        [data-testid="stCaptionContainer"] span,
        [data-testid="stCaptionContainer"] strong {{
            color: {t['text_muted']} !important;
        }}
        [data-testid="stWidgetLabel"],
        [data-testid="stWidgetLabel"] label,
        [data-testid="stWidgetLabel"] p {{
            color: {t['text_secondary']} !important;
            font-weight: 600 !important;
            font-size: 0.78rem !important;
        }}
        code, pre {{
            background-color: {t['code_bg']} !important;
            color: {t['code_text']} !important;
            border: 1px solid {t['border_subtle']} !important;
            border-radius: 5px;
        }}

        /* Filter container (st.container(border=True)) */
        [data-testid="stVerticalBlockBorderWrapper"] {{
            background-color: {t['card_bg']} !important;
            border: 1px solid {t['border']} !important;
            border-radius: 10px !important;
            box-shadow: {t['shadow']} !important;
            padding: 0.35rem 0.6rem 0.25rem 0.6rem !important;
        }}

        /* Selectbox & Multiselect input control */
        div[data-baseweb="select"] > div {{
            background-color: {t['input_bg']} !important;
            color: {t['input_text']} !important;
            border-color: {t['border']} !important;
            border-radius: 7px !important;
        }}
        div[data-baseweb="select"] > div:hover,
        div[data-baseweb="select"] > div:focus-within {{
            border-color: {t['accent']} !important;
        }}
        div[data-baseweb="select"] input,
        div[data-baseweb="select"] span,
        div[data-baseweb="select"] div {{
            color: {t['input_text']} !important;
        }}
        div[data-baseweb="select"] svg {{
            fill: {t['text_secondary']} !important;
            color: {t['text_secondary']} !important;
        }}

        /* Multiselect chips */
        span[data-baseweb="tag"] {{
            background-color: {t['tag_bg']} !important;
            color: {t['tag_text']} !important;
            border: 1px solid {t['accent_border']} !important;
            border-radius: 5px !important;
        }}
        span[data-baseweb="tag"] span,
        span[data-baseweb="tag"] svg {{
            color: {t['tag_text']} !important;
            fill: {t['tag_text']} !important;
        }}

        /* Dropdown popover menus & options (fixes Streamlit dark/light clash) */
        div[data-baseweb="popover"],
        div[data-baseweb="popover"] > div,
        [data-baseweb="menu"],
        ul[role="listbox"] {{
            background-color: {t['dropdown_bg']} !important;
            border: 1px solid {t['border']} !important;
            color: {t['dropdown_text']} !important;
        }}
        ul[role="listbox"] li,
        li[role="option"] {{
            background-color: {t['dropdown_bg']} !important;
            color: {t['dropdown_text']} !important;
        }}
        ul[role="listbox"] li *,
        li[role="option"] * {{
            color: {t['dropdown_text']} !important;
        }}
        ul[role="listbox"] li:hover,
        li[role="option"]:hover,
        li[role="option"][aria-selected="true"] {{
            background-color: {t['dropdown_hover']} !important;
            color: {t['text_primary']} !important;
        }}

        /* Text input */
        div[data-baseweb="input"],
        div[data-baseweb="input"] > div,
        div[data-baseweb="base-input"],
        input[type="text"] {{
            background-color: {t['input_bg']} !important;
            color: {t['input_text']} !important;
            border-color: {t['border']} !important;
            caret-color: {t['accent']} !important;
        }}
        input::placeholder {{
            color: {t['text_muted']} !important;
            opacity: 1 !important;
        }}

        /* Slider */
        [data-testid="stSlider"] [data-testid="stTickBarMin"],
        [data-testid="stSlider"] [data-testid="stTickBarMax"],
        [data-testid="stSlider"] div[data-testid="stThumbValue"] {{
            color: {t['text_secondary']} !important;
        }}

        /* Radio buttons */
        [data-testid="stRadio"] label,
        [data-testid="stRadio"] label span,
        [data-testid="stRadio"] label p {{
            color: {t['text_primary']} !important;
        }}

        /* Buttons */
        [data-testid="stButton"] button {{
            background-color: {t['btn_bg']} !important;
            color: {t['btn_text']} !important;
            border: 1px solid {t['border']} !important;
            border-radius: 7px !important;
            font-weight: 600 !important;
            font-size: 0.82rem !important;
            transition: background-color 0.15s ease, border-color 0.15s ease;
        }}
        [data-testid="stButton"] button * {{
            color: {t['btn_text']} !important;
        }}
        [data-testid="stButton"] button:hover {{
            background-color: {t['btn_hover']} !important;
            border-color: {t['accent']} !important;
        }}

        /* Pill-shaped Light/Dark segmented theme toggle */
        .theme-switch-wrap [data-testid="stElementContainer"],
        div:has(> [data-testid="stSegmentedControl"]) {{
            display: flex !important;
            justify-content: flex-end !important;
        }}
        [data-testid="stSegmentedControl"] {{
            background: transparent !important;
        }}
        [data-testid="stSegmentedControl"] [role="radiogroup"],
        [data-testid="stSegmentedControl"] [data-baseweb="button-group"] {{
            background-color: {t['surface_alt']} !important;
            border: 1px solid {t['border']} !important;
            border-radius: 999px !important;
            padding: 3px !important;
            gap: 2px !important;
            box-shadow: {t['shadow']} !important;
            display: inline-flex !important;
            align-items: center !important;
        }}
        [data-testid="stSegmentedControl"] button {{
            border: none !important;
            border-radius: 999px !important;
            background-color: transparent !important;
            color: {t['text_secondary']} !important;
            font-size: 0.78rem !important;
            font-weight: 600 !important;
            padding: 0.3rem 0.75rem !important;
            min-height: 1.95rem !important;
            transition: background-color 0.18s ease, color 0.18s ease, box-shadow 0.18s ease !important;
        }}
        [data-testid="stSegmentedControl"] button * {{
            color: {t['text_secondary']} !important;
            fill: {t['text_secondary']} !important;
            transition: color 0.18s ease, fill 0.18s ease !important;
        }}
        [data-testid="stSegmentedControl"] button:hover {{
            background-color: {t['btn_hover']} !important;
            color: {t['text_primary']} !important;
        }}
        [data-testid="stSegmentedControl"] button:hover * {{
            color: {t['text_primary']} !important;
            fill: {t['text_primary']} !important;
        }}
        [data-testid="stSegmentedControl"] button[aria-checked="true"],
        [data-testid="stSegmentedControl"] button[data-active="true"],
        [data-testid="stSegmentedControl"] button[kind="segmented_controlActive"] {{
            background-color: {t['accent']} !important;
            color: {t['accent_text']} !important;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.18) !important;
        }}
        [data-testid="stSegmentedControl"] button[aria-checked="true"] *,
        [data-testid="stSegmentedControl"] button[data-active="true"] *,
        [data-testid="stSegmentedControl"] button[kind="segmented_controlActive"] * {{
            color: {t['accent_text']} !important;
            fill: {t['accent_text']} !important;
        }}

        /* Tabs / navigation */
        .stTabs [data-baseweb="tab-list"] {{
            gap: 0.2rem;
            border-bottom: 1px solid {t['border']} !important;
            background: transparent !important;
            overflow-x: auto;
            flex-wrap: nowrap;
        }}
        .stTabs [data-baseweb="tab"] {{
            font-size: 0.86rem !important;
            font-weight: 500 !important;
            color: {t['text_muted']} !important;
            background: transparent !important;
            padding: 0.62rem 0.95rem !important;
            white-space: nowrap;
        }}
        .stTabs [data-baseweb="tab"] p,
        .stTabs [data-baseweb="tab"] span {{
            color: {t['text_muted']} !important;
        }}
        .stTabs [aria-selected="true"] {{
            color: {t['accent']} !important;
            font-weight: 600 !important;
        }}
        .stTabs [aria-selected="true"] p,
        .stTabs [aria-selected="true"] span {{
            color: {t['accent']} !important;
        }}
        .stTabs [data-baseweb="tab-highlight"] {{
            background-color: {t['accent']} !important;
        }}

        /* Expanders */
        [data-testid="stExpander"] details {{
            background-color: {t['card_bg']} !important;
            border: 1px solid {t['border']} !important;
            border-radius: 8px !important;
        }}
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary span,
        [data-testid="stExpander"] summary p {{
            color: {t['text_primary']} !important;
            font-weight: 600 !important;
        }}
        [data-testid="stExpander"] summary svg {{
            fill: {t['text_secondary']} !important;
            color: {t['text_secondary']} !important;
        }}
        [data-testid="stExpander"] [data-testid="stExpanderDetails"] {{
            background-color: {t['card_bg']} !important;
            color: {t['text_primary']} !important;
        }}

        /* Alerts (st.info / st.warning / st.error / st.success) */
        [data-testid="stAlert"] {{
            border-radius: 8px !important;
        }}
        [data-testid="stAlert"] p,
        [data-testid="stAlert"] span,
        [data-testid="stAlert"] div {{
            color: {t['text_primary']} !important;
        }}
        div[data-baseweb="notification"] {{
            background-color: {t['accent_soft']} !important;
            border: 1px solid {t['accent_border']} !important;
        }}

        /* Code blocks */
        [data-testid="stCodeBlock"] pre,
        [data-testid="stCodeBlock"] code {{
            background-color: {t['code_bg']} !important;
            color: {t['code_text']} !important;
        }}

        /* Custom product components */
        .brand-kicker {{
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: {t['accent']} !important;
            margin-bottom: 0.18rem;
        }}
        .page-title {{
            font-size: 1.72rem;
            font-weight: 700;
            color: {t['heading']} !important;
            letter-spacing: -0.02em;
            line-height: 1.2;
            margin: 0;
        }}
        .page-subtitle {{
            font-size: 0.94rem;
            color: {t['text_muted']} !important;
            margin: 0.25rem 0 0.85rem 0;
            line-height: 1.45;
        }}
        .pill {{
            display: inline-block;
            padding: 0.16rem 0.58rem;
            border-radius: 999px;
            font-size: 0.71rem;
            font-weight: 600;
            line-height: 1.35;
            border: 1px solid transparent;
        }}
        .pill-accent {{ background: {t['accent_soft']}; color: {t['accent']}; border-color: {t['accent_border']}; }}
        .pill-neutral {{ background: {t['surface_alt']}; color: {t['text_secondary']}; border-color: {t['border']}; }}
        .pill-success {{ background: {t['success_soft']}; color: {t['success']}; border-color: {t['success_border']}; }}
        .pill-danger {{ background: {t['danger_soft']}; color: {t['danger']}; border-color: {t['danger_border']}; }}
        .pill-warning {{ background: {t['warning_soft']}; color: {t['warning']}; border-color: {t['warning_border']}; }}
        .pill-fixed {{
            display: inline-block;
            padding: 0.12rem 0.5rem;
            border-radius: 999px;
            font-size: 0.69rem;
            font-weight: 500;
            line-height: 1.35;
            background: {t['surface_alt']};
            color: {t['text_muted']};
            border: 1px dashed {t['border']};
            cursor: help;
            transition: border-color 0.15s ease, color 0.15s ease;
        }}
        .pill-fixed:hover {{
            border-color: {t['accent']};
            color: {t['text_primary']};
        }}

        .kpi-card {{
            background: {t['card_bg']};
            border: 1px solid {t['border']};
            border-radius: 10px;
            padding: 0.92rem 1.05rem;
            box-shadow: {t['shadow']};
            height: 100%;
        }}
        .kpi-label {{
            font-size: 0.73rem;
            font-weight: 600;
            color: {t['text_muted']};
            margin-bottom: 0.3rem;
        }}
        .kpi-value {{
            font-size: 1.44rem;
            font-weight: 700;
            color: {t['heading']};
            letter-spacing: -0.02em;
            line-height: 1.2;
        }}
        .kpi-value.profit {{ color: {t['success']}; }}
        .kpi-value.loss {{ color: {t['danger']}; }}
        .kpi-value.warn {{ color: {t['warning']}; }}
        .kpi-sub {{
            font-size: 0.74rem;
            color: {t['text_muted']};
            margin-top: 0.3rem;
            line-height: 1.35;
        }}

        .info-card {{
            background: {t['card_bg']};
            border: 1px solid {t['border']};
            border-radius: 10px;
            padding: 0.98rem 1.12rem;
            box-shadow: {t['shadow']};
            height: 100%;
        }}
        .info-card-title {{
            font-size: 0.88rem;
            font-weight: 700;
            color: {t['heading']};
            margin: 0 0 0.42rem 0;
        }}
        .info-card-body {{
            font-size: 0.84rem;
            color: {t['text_secondary']};
            line-height: 1.55;
            margin: 0;
        }}
        .info-card-body b {{
            color: {t['text_primary']};
        }}

        .rec-banner {{
            background: {t['accent_soft']};
            border: 1px solid {t['accent_border']};
            border-left: 4px solid {t['accent']};
            border-radius: 8px;
            padding: 0.88rem 1.1rem;
            margin: 0.75rem 0 1rem 0;
        }}
        .rec-banner.danger {{
            background: {t['danger_soft']};
            border-color: {t['danger_border']};
            border-left-color: {t['danger']};
        }}
        .rec-kicker {{
            font-size: 0.71rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: {t['accent']};
            margin-bottom: 0.22rem;
        }}
        .rec-banner.danger .rec-kicker {{
            color: {t['danger']};
        }}
        .rec-text {{
            font-size: 0.88rem;
            color: {t['text_primary']};
            line-height: 1.5;
            margin: 0;
        }}

        .chart-card {{
            background: {t['card_bg']};
            border: 1px solid {t['border']};
            border-radius: 10px 10px 0 0;
            border-bottom: none;
            padding: 0.75rem 1rem 0.2rem 1rem;
            margin-top: 0.45rem;
        }}
        .chart-header {{
            font-size: 0.96rem;
            font-weight: 600;
            color: {t['heading']};
            margin: 0.35rem 0 0.12rem 0;
            line-height: 1.3;
        }}
        .chart-desc {{
            font-size: 0.79rem;
            color: {t['text_muted']};
            margin: 0 0 0.35rem 0;
            line-height: 1.4;
        }}
        .chart-takeaway {{
            font-size: 0.8rem;
            color: {t['text_secondary']};
            background: {t['card_bg']};
            border: 1px solid {t['border']};
            border-left: 3px solid {t['accent']};
            border-radius: 6px;
            padding: 0.48rem 0.78rem;
            margin: -0.15rem 0 0.85rem 0;
            line-height: 1.42;
        }}
        .chart-takeaway b {{
            color: {t['text_primary']};
        }}

        .section-head {{
            font-size: 1.04rem;
            font-weight: 700;
            color: {t['heading']};
            margin: 0.85rem 0 0.15rem 0;
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 0.5rem;
        }}
        .section-sub {{
            font-size: 0.82rem;
            color: {t['text_muted']};
            margin: 0 0 0.65rem 0;
            line-height: 1.45;
        }}

        /* Fully theme-controlled responsive HTML tables */
        .tbl-wrap {{
            width: 100%;
            overflow-x: auto;
            border: 1px solid {t['border']};
            border-radius: 8px;
            background: {t['card_bg']};
            box-shadow: {t['shadow']};
            margin-bottom: 0.5rem;
        }}
        table.bi-tbl {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.8rem;
            color: {t['text_primary']};
            font-variant-numeric: tabular-nums;
        }}
        table.bi-tbl thead th {{
            position: sticky;
            top: 0;
            z-index: 1;
            background: {t['table_header_bg']};
            color: {t['table_header_text']};
            font-weight: 600;
            text-align: left;
            padding: 0.55rem 0.72rem;
            border-bottom: 1px solid {t['border']};
            white-space: nowrap;
        }}
        table.bi-tbl thead th.num {{
            text-align: right;
        }}
        table.bi-tbl tbody td {{
            padding: 0.5rem 0.72rem;
            border-bottom: 1px solid {t['border_subtle']};
            color: {t['text_primary']};
            vertical-align: top;
            line-height: 1.4;
        }}
        table.bi-tbl tbody tr:nth-child(even) td {{
            background: {t['table_row_alt']};
        }}
        table.bi-tbl tbody tr:hover td {{
            background: {t['table_hover']};
        }}
        table.bi-tbl tbody td.num {{
            text-align: right;
            white-space: nowrap;
        }}
        table.bi-tbl tbody td.pos {{
            color: {t['success']};
            font-weight: 600;
        }}
        table.bi-tbl tbody td.neg {{
            color: {t['danger']};
            font-weight: 600;
        }}
        table.bi-tbl tbody tr:last-child td {{
            border-bottom: none;
        }}

        /* Divider */
        hr {{
            border-color: {t['border']} !important;
        }}

        /* Responsive adjustments */
        @media (max-width: 900px) {{
            .page-title {{ font-size: 1.38rem; }}
            .kpi-value {{ font-size: 1.24rem; }}
            .block-container {{ padding-left: 0.85rem; padding-right: 0.85rem; }}
            table.bi-tbl {{ font-size: 0.75rem; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


T = THEMES[st.session_state["theme_mode"]]
_inject_theme_css(T)


# ---------------------------------------------------------------------------
# Formatting & theme-aware UI helper components
# ---------------------------------------------------------------------------
def _fmt_inr(val: float, decimals: int = 2, signed: bool = False) -> str:
    if pd.isna(val):
        return "N/A"
    sign = "-" if val < 0 else ("+" if (signed and val > 0) else "")
    return f"{sign}₹{abs(val):,.{decimals}f}"


def _fmt_compact_inr(val: float, signed: bool = False) -> str:
    if pd.isna(val):
        return "N/A"
    sign = "-" if val < 0 else ("+" if (signed and val > 0) else "")
    av = abs(val)
    if av >= 1e7:
        return f"{sign}₹{av / 1e7:.2f} Cr"
    if av >= 1e5:
        return f"{sign}₹{av / 1e5:.2f} L"
    return f"{sign}₹{av:,.0f}"


def _kpi_card(
    label: str,
    value: str,
    sub: str = "",
    tone: str = "",
    badge: str = "",
    badge_title: str = "",
) -> str:
    cls = f"kpi-value {tone}".strip()
    if badge:
        if badge_title:
            badge_html = (
                f' <span class="pill-fixed" title="{html.escape(badge_title)}" '
                f'style="margin-left:0.22rem;vertical-align:middle;">{html.escape(badge)}</span>'
            )
        else:
            badge_html = (
                f' <span class="pill pill-neutral" style="margin-left:0.22rem;vertical-align:middle;">'
                f'{html.escape(badge)}</span>'
            )
    else:
        badge_html = ""
    return (
        f'<div class="kpi-card">'
        f'<div class="kpi-label">{html.escape(label)}{badge_html}</div>'
        f'<div class="{cls}">{html.escape(value)}</div>'
        f'<div class="kpi-sub">{html.escape(sub)}</div>'
        f"</div>"
    )


def _section_header(
    title: str,
    subtitle: str = "",
    scope_label: str = "",
    scope_tone: str = "accent",
    fixed_scope: bool = False,
) -> None:
    if fixed_scope:
        pill_html = (
            f'<span class="pill-fixed" title="{html.escape(FIXED_SCOPE_TOOLTIP)}">'
            f"Fixed analysis scope</span>"
        )
    elif scope_label:
        pill_html = f'<span class="pill pill-{scope_tone}">{html.escape(scope_label)}</span>'
    else:
        pill_html = ""
    st.markdown(f'<div class="section-head">{html.escape(title)}{pill_html}</div>', unsafe_allow_html=True)
    if subtitle:
        st.markdown(f'<p class="section-sub">{html.escape(subtitle)}</p>', unsafe_allow_html=True)


def _render_table(
    df: pd.DataFrame,
    formats: dict[str, str] | None = None,
    color_cols: set[str] | None = None,
    right_cols: set[str] | None = None,
    max_height: int | None = None,
    na_text: str = "—",
) -> None:
    """Render a fully theme-controlled HTML table (instant Light/Dark contrast)."""
    formats = formats or {}
    color_cols = color_cols or set()
    auto_right = {c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])}
    right_cols = auto_right | (right_cols or set())

    headers = "".join(
        f'<th class="{"num" if c in right_cols else ""}">{html.escape(str(c))}</th>'
        for c in df.columns
    )
    body_rows = []
    for _, row in df.iterrows():
        cells = []
        for c in df.columns:
            raw_val = row[c]
            classes = []
            if c in right_cols:
                classes.append("num")
            if c in color_cols and isinstance(raw_val, (int, float, np.number)) and not pd.isna(raw_val):
                if raw_val < 0:
                    classes.append("neg")
                elif raw_val > 0:
                    classes.append("pos")

            if pd.isna(raw_val):
                txt = na_text
            elif c in formats:
                fmt = formats[c]
                if fmt == "inr2":
                    txt = _fmt_inr(float(raw_val), 2)
                elif fmt == "inr2_signed":
                    txt = _fmt_inr(float(raw_val), 2, signed=True)
                elif fmt == "inr0":
                    txt = _fmt_inr(float(raw_val), 0)
                else:
                    txt = fmt.format(raw_val)
            else:
                txt = str(raw_val)
            cls_attr = f' class="{" ".join(classes)}"' if classes else ""
            cells.append(f"<td{cls_attr}>{html.escape(txt)}</td>")
        body_rows.append(f"<tr>{''.join(cells)}</tr>")

    style_h = f' style="max-height:{max_height}px;overflow-y:auto;"' if max_height else ""
    table_html = (
        f'<div class="tbl-wrap"{style_h}>'
        f'<table class="bi-tbl"><thead><tr>{headers}</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody></table></div>'
    )
    st.markdown(table_html, unsafe_allow_html=True)


def _chart_layout(height: int = 330, **extra) -> dict:
    """Build a Plotly layout dynamically from the active theme tokens."""
    base_xaxis = dict(
        showgrid=False,
        linecolor=T["border"],
        tickcolor=T["border"],
        tickfont=dict(color=T["chart_axis"], size=11),
        title_font=dict(color=T["text_secondary"], size=11.5),
    )
    base_yaxis = dict(
        showgrid=True,
        gridcolor=T["chart_grid"],
        zerolinecolor=T["chart_zero"],
        linecolor="rgba(0,0,0,0)",
        tickfont=dict(color=T["chart_axis"], size=11),
        title_font=dict(color=T["text_secondary"], size=11.5),
    )
    if "xaxis" in extra:
        base_xaxis.update(extra.pop("xaxis"))
    if "yaxis" in extra:
        base_yaxis.update(extra.pop("yaxis"))

    layout = dict(
        height=height,
        margin=dict(l=52, r=18, t=36, b=46),
        plot_bgcolor=T["chart_bg"],
        paper_bgcolor=T["chart_bg"],
        font=dict(family="Inter, sans-serif", size=11.5, color=T["chart_axis"]),
        xaxis=base_xaxis,
        yaxis=base_yaxis,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            font=dict(size=11, color=T["text_secondary"]),
            bgcolor="rgba(0,0,0,0)",
        ),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor=T["tooltip_bg"],
            bordercolor=T["border"],
            font=dict(color=T["tooltip_text"], size=11.5, family="Inter, sans-serif"),
        ),
    )
    layout.update(extra)
    return layout


def _render_chart(title: str, description: str, fig: go.Figure, takeaway: str) -> None:
    """Render every chart with theme-safe header, description, figure, and 1-line takeaway."""
    st.markdown(
        f'<div class="chart-header">{html.escape(title)}</div>'
        f'<div class="chart-desc">{html.escape(description)}</div>',
        unsafe_allow_html=True,
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    if takeaway:
        st.markdown(
            f'<div class="chart-takeaway"><b>Takeaway:</b> {html.escape(takeaway)}</div>',
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------------------
# Cached data pipeline (zero modifications to analysis.py or SQL logic)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner="Loading Zippto Night Owl data...")
def load_pipeline() -> dict:
    raw = an.load_raw_data()
    cleaned = an.clean_data(raw)
    queries = an.load_sql_queries()
    con = an.get_duckdb_connection(cleaned)
    q_df = an.run_business_questions(con, queries)
    q5_full = con.execute(queries["Q5"]).fetchdf().set_index("daypart")
    q6_full = con.execute(queries["Q6"]).fetchdf().set_index("daypart")
    q7_full = con.execute(queries["Q7"]).fetchdf()
    q8_full = con.execute(queries["Q8"]).fetchdf().iloc[0]
    q9_full = con.execute(queries["Q9"]).fetchdf().set_index("daypart")
    ue_sens = con.execute(queries["UE_REFUND_SENSITIVITY"]).fetchdf()
    city_scen = con.execute(queries["CITY_CONTROL_SCENARIO"]).fetchdf()
    con.close()
    exp_res = an.run_experiment_analysis(cleaned)
    bonus_res = an.run_bonus_analysis(cleaned)
    cons_sens = an.compute_consolidation_sensitivity(
        city_scen, float(cleaned["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
    )
    ctrl_vol_scen = an.compute_control_volume_scenario(cleaned)
    return {
        "cleaned": cleaned,
        "queries": queries,
        "q_df": q_df,
        "q5_full": q5_full,
        "q6_full": q6_full,
        "q7_full": q7_full,
        "q8_full": q8_full,
        "q9_full": q9_full,
        "exp_res": exp_res,
        "bonus_res": bonus_res,
        "ue_sens": ue_sens,
        "city_scen": city_scen,
        "cons_sens": cons_sens,
        "ctrl_vol_scen": ctrl_vol_scen,
    }


def _answer_natural_question(question: str, cleaned: dict, queries: dict) -> tuple[str, str, pd.DataFrame | None]:
    """Bonus 3: Deterministic DuckDB SQL router over the full cleaned dataset."""
    q = question.strip().lower()
    con = an.get_duckdb_connection(cleaned)
    try:
        if any(k in q for k in ["duplicate", "dedup"]):
            sql = queries["Q10"]
            df = con.execute(sql).fetchdf()
            ans = f"Removed **{int(df.iloc[0]['duplicate_rows_removed']):,}** duplicate `order_id` rows out of {int(df.iloc[0]['total_raw_rows']):,} raw rows."
        elif "utc" in q or "timezone" in q:
            sql = queries["Q11"]
            df = con.execute(sql).fetchdf()
            ans = f"**{int(df.iloc[0]['utc_raw_rows']):,}** raw rows ({df.iloc[0]['utc_share_pct']:.2f}%) were stamped in UTC (`legacy_pos`)."
        elif "repeat" in q:
            sql = queries["Q8"]
            df = con.execute(sql).fetchdf()
            ans = f"Night repeat rate is **{df.iloc[0]['night_repeat_rate_pct']:.2f}%** ({int(df.iloc[0]['repeat_night_customers']):,} of {int(df.iloc[0]['night_customers']):,} night buyers placed 2+ night orders)."
        elif "refund" in q:
            sql = queries["Q9"]
            df = con.execute(sql).fetchdf()
            ans = f"Refund rate since launch — Night: **{df.iloc[0]['refund_rate_pct']:.2f}%** | Day: **{df.iloc[1]['refund_rate_pct']:.2f}%**."
        elif any(k in q for k in ["on-time", "on time", "sla", "late"]):
            sql = queries["Q5"]
            df = con.execute(sql).fetchdf()
            ans = f"On-time delivery since launch — Night: **{df.iloc[0]['on_time_pct']:.2f}%** | Day: **{df.iloc[1]['on_time_pct']:.2f}%**."
        elif any(k in q for k in ["worst city", "most negative", "losing most", "city margin", "city cm"]):
            sql = queries["Q7"]
            df = con.execute(sql).fetchdf()
            top = df.iloc[0]
            ans = f"**{top['city']}** has the most negative night margin at **{_fmt_inr(top['cm_per_night_order'])}/order** ({top['orders_per_store_night']:.1f} orders per store-night)."
        elif any(k in q for k in ["margin", "profit", "cm", "unit econ"]):
            sql = queries["Q6"]
            df = con.execute(sql).fetchdf()
            ans = f"Contribution margin per order since launch — Night: **{_fmt_inr(df.iloc[0]['cm_per_order'])}** | Day: **{_fmt_inr(df.iloc[1]['cm_per_order'], signed=True)}**."
        elif any(k in q for k in ["aov", "basket", "average order"]):
            sql = queries["Q4"]
            df = con.execute(sql).fetchdf()
            ans = f"Average order value (GMV) since launch — Night: **{_fmt_inr(df.iloc[0]['avg_order_value_inr'])}** | Day: **{_fmt_inr(df.iloc[1]['avg_order_value_inr'])}**."
        elif any(k in q for k in ["experiment", "free delivery", "lift", "control"]):
            sql = queries["Q12"]
            df = con.execute(sql).fetchdf()
            fd = df.set_index("experiment_group").loc["free_delivery"]
            ct = df.set_index("experiment_group").loc["control"]
            ans = f"Night orders per assigned user — Free delivery: **{fd['night_orders_per_user']:.4f}** vs Control: **{ct['night_orders_per_user']:.4f}** (**+{fd['lift_vs_control_pct']:.2f}%** cumulative lift)."
        elif "net gmv" in q or "city gmv" in q or "rank" in q:
            sql = queries["Q2"]
            df = con.execute(sql).fetchdf()
            ans = f"Top city by Net GMV since launch is **{df.iloc[0]['city']}** ({_fmt_compact_inr(df.iloc[0]['net_gmv'])})."
        elif "share" in q or "percentage of night" in q:
            sql = queries["Q3"]
            df = con.execute(sql).fetchdf()
            ans = f"Night orders represent **{df.iloc[0]['night_order_share_pct']:.2f}%** ({int(df.iloc[0]['night_orders']):,} / {int(df.iloc[0]['total_orders']):,}) of post-launch delivered orders."
        elif any(k in q for k in ["total", "how many", "delivered"]):
            sql = queries["Q1"]
            df = con.execute(sql).fetchdf()
            ans = f"There are **{int(df.iloc[0]['delivered_orders']):,}** cleaned delivered orders across all 16 weeks."
        elif "promo" in q:
            sql = """
            SELECT promo_code, is_night, COUNT(*) AS orders,
                   ROUND(AVG(gmv), 2) AS avg_gmv, ROUND(AVG(discount), 2) AS avg_discount
            FROM orders_delivered
            WHERE since_launch = TRUE
            GROUP BY promo_code, is_night
            ORDER BY is_night DESC, orders DESC
            """
            df = con.execute(sql).fetchdf()
            ans = "Promo code usage since launch (cleaned delivered orders):"
        elif "hour" in q:
            sql = queries["UE_BY_HOUR"]
            df = con.execute(sql).fetchdf()
            ans = "Hourly order volume and contribution margin since launch:"
        else:
            return (
                "Try asking about **delivered orders**, **net GMV by city**, **night share**, **average order value**, "
                "**on-time delivery**, **profit / margin**, **worst city**, **repeat rate**, **refund rate**, "
                "**duplicates**, **UTC rows**, **free delivery lift**, **promo codes**, or **hourly breakdown**.",
                "",
                None,
            )
        return ans, sql.strip(), df
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Load pipeline & initialize filter session state
# ---------------------------------------------------------------------------
data = load_pipeline()
cleaned = data["cleaned"]
queries = data["queries"]
q_df = data["q_df"]
q5_full = data["q5_full"]
q6_full = data["q6_full"]
q7_full = data["q7_full"]
q8_full = data["q8_full"]
q9_full = data["q9_full"]
exp_res = data["exp_res"]
bonus_res = data["bonus_res"]
dq_sum = cleaned["dq_summary"]
store_cost_rate = float(cleaned["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
all_cities = sorted(cleaned["orders_delivered"]["city"].unique().tolist())

NIGHT_KEY = "Night (00:00-04:00 IST)"
DAY_KEY = "Day (06:00-24:00 IST)"


def _init_filter_state() -> None:
    defaults = {
        "flt_period": PERIOD_POST_LAUNCH,
        "flt_weeks": (9, 16),
        "flt_cities": list(all_cities),
        "flt_hour_bands": list(an.HOUR_BAND_ORDER),
        "flt_exp": EXP_ALL,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _reset_filters() -> None:
    st.session_state["flt_period"] = PERIOD_POST_LAUNCH
    st.session_state["flt_weeks"] = (9, 16)
    st.session_state["flt_cities"] = list(all_cities)
    st.session_state["flt_hour_bands"] = list(an.HOUR_BAND_ORDER)
    st.session_state["flt_exp"] = EXP_ALL


_init_filter_state()

# ---------------------------------------------------------------------------
# Header with top-right Light / Dark Theme Toggle
# ---------------------------------------------------------------------------
hdr_left, hdr_right = st.columns([4.4, 1.15], vertical_alignment="top")
with hdr_left:
    st.markdown('<div class="brand-kicker">Zippto Executive Analytics</div>', unsafe_allow_html=True)
    st.markdown('<h1 class="page-title">Night Owl Performance</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="page-subtitle">Understand whether late-night delivery is profitable and what Zippto should do next.</p>',
        unsafe_allow_html=True,
    )
with hdr_right:
    st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)
    st.segmented_control(
        "Theme",
        options=["light", "dark"],
        format_func=lambda v: ":material/light_mode: Light" if v == "light" else ":material/dark_mode: Dark",
        selection_mode="single",
        required=True,
        default=st.session_state["theme_mode"],
        key="theme_segmented",
        on_change=_sync_theme,
        label_visibility="collapsed",
        width="content",
        help="Switch between Light and Dark dashboard themes.",
    )

# ---------------------------------------------------------------------------
# Prominent Horizontal Filter Bar
# ---------------------------------------------------------------------------
with st.container(border=True):
    f1, f2, f3, f4, f5 = st.columns([1.15, 1.45, 1.65, 1.35, 0.72], vertical_alignment="bottom")
    with f1:
        period_choice = st.selectbox(
            "Time period",
            options=[PERIOD_POST_LAUNCH, PERIOD_ALL_WEEKS, PERIOD_CUSTOM],
            key="flt_period",
        )
    with f2:
        sel_cities = st.multiselect(
            "City",
            options=all_cities,
            key="flt_cities",
            placeholder="Select cities...",
        )
    with f3:
        sel_bands = st.multiselect(
            "Hour band (IST)",
            options=an.HOUR_BAND_ORDER,
            key="flt_hour_bands",
            placeholder="Select hour bands...",
        )
    with f4:
        exp_choice = st.selectbox(
            "Experiment group",
            options=[EXP_ALL, EXP_CONTROL, EXP_TREAT],
            key="flt_exp",
        )
    with f5:
        st.button("Reset Filters", key="btn_reset_filters", on_click=_reset_filters, width="stretch")

    if period_choice == PERIOD_CUSTOM:
        week_range = st.slider(
            "Custom week range (W1 = 3 Aug 2026, W9 = night launch 28 Sep 2026, W16 = cutoff 22 Nov 2026)",
            min_value=1,
            max_value=16,
            key="flt_weeks",
        )
    elif period_choice == PERIOD_ALL_WEEKS:
        week_range = (1, 16)
    else:
        week_range = (9, 16)

if exp_choice == EXP_CONTROL:
    sel_exp = ["control"]
elif exp_choice == EXP_TREAT:
    sel_exp = ["free_delivery"]
else:
    sel_exp = ["control", "free_delivery"]

is_default_sl = (
    week_range == (9, 16)
    and set(sel_cities) == set(all_cities)
    and set(sel_bands) == set(an.HOUR_BAND_ORDER)
    and exp_choice == EXP_ALL
)
st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)

if not sel_cities or not sel_bands:
    st.warning("Select at least one city and one hour band in the filter bar above, or click **Reset Filters**.")
    st.stop()

m = an.compute_filtered_metrics(cleaned, sel_cities, sel_bands, week_range, sel_exp)
fdf = m["df"]

if m["orders"] == 0:
    st.info("No delivered orders match the selected filters (for example, late-night delivery launched in Week 9). Click **Reset Filters** or widen the period.")
    st.stop()

# Shared dynamic headline numbers (zero hardcoded metrics)
outcomes_idx = exp_res["outcomes"].set_index("Metric")
conv_row = outcomes_idx.loc["Night Conversion Rate (% of assigned)"]
freq_row = outcomes_idx.loc["Night Orders / Assigned User"]
cm_user_row = outcomes_idx.loc["Night CM Before Store / Assigned User (₹)"]
ctrl_conv_pct = float(conv_row["Control"]) * 100
treat_conv_pct = float(conv_row["Free Delivery"]) * 100
blended_conv_pct = (
    (ctrl_conv_pct * exp_res["n_ctrl"] + treat_conv_pct * exp_res["n_treat"])
    / (exp_res["n_ctrl"] + exp_res["n_treat"])
)
ol_idx = exp_res["order_level_summary"].set_index("experiment_group")
ctrl_var_cm = float(ol_idx.loc["control", "cm_pre_per_order"])
treat_var_cm = float(ol_idx.loc["free_delivery", "cm_pre_per_order"])
wk_exp = exp_res["weekly"]
wk9_lift = float(wk_exp.iloc[0]["lift_pct"])
wk16_lift = float(wk_exp.iloc[-1]["lift_pct"])
wk16_lift_str = "0.0%" if abs(wk16_lift) < 0.05 else f"{wk16_lift:+.1f}%"

# ---------------------------------------------------------------------------
# Six User-Friendly Navigation Tabs
# ---------------------------------------------------------------------------
tabs = st.tabs([
    "Overview",
    "Profitability",
    "City Performance",
    "Experiment Results",
    "Business Decisions",
    "Data & Methodology",
])

# ===========================================================================
# TAB 1 — OVERVIEW
# ===========================================================================
with tabs[0]:
    k_cols = st.columns(5)
    night_net_gmv = float(fdf.loc[fdf["is_night"], "net_gmv"].sum())
    has_night = m["night_orders"] > 0

    k_cols[0].markdown(
        _kpi_card(
            "Total Night Orders",
            f"{m['night_orders']:,}" if has_night else "0",
            f"{m['night_share_pct']:.1f}% of {m['orders']:,} orders" if has_night else "No night orders in filter",
        ),
        unsafe_allow_html=True,
    )
    k_cols[1].markdown(
        _kpi_card(
            "Night Net GMV",
            _fmt_compact_inr(night_net_gmv) if has_night else "₹0",
            f"Avg basket: {_fmt_inr(m['night_aov'])}" if has_night else "Select Night / W9–W16",
        ),
        unsafe_allow_html=True,
    )
    if has_night:
        cm_disp_val = m["night_cm_per_order"]
        cm_label = "Night Margin / Order"
        cm_sub = f"Day: {_fmt_inr(m['day_cm_per_order'], signed=True)}" if pd.notna(m["day_cm_per_order"]) else "Official cost-sheet formula"
    else:
        cm_disp_val = m["cm_per_order"]
        cm_label = "Margin / Order (Selected)"
        cm_sub = "Day-only selection"
    cm_tone = "loss" if cm_disp_val < 0 else "profit"
    k_cols[2].markdown(
        _kpi_card(cm_label, _fmt_inr(cm_disp_val, signed=True), cm_sub, tone=cm_tone),
        unsafe_allow_html=True,
    )
    k_cols[3].markdown(
        _kpi_card(
            "Night Conversion Rate",
            f"{blended_conv_pct:.2f}%",
            f"Control {ctrl_conv_pct:.2f}% vs Free {treat_conv_pct:.2f}%",
            badge="Fixed analysis scope",
            badge_title=FIXED_SCOPE_TOOLTIP,
        ),
        unsafe_allow_html=True,
    )
    if has_night:
        status_txt = "Profitable" if m["night_cm_per_order"] >= 0 else "Losing Money"
        status_tone = "profit" if m["night_cm_per_order"] >= 0 else "loss"
        status_sub = "Above breakeven after store cost" if m["night_cm_per_order"] >= 0 else "Positive before store overhead"
    else:
        status_txt = "Profitable" if m["cm_per_order"] >= 0 else "Losing Money"
        status_tone = "profit" if m["cm_per_order"] >= 0 else "loss"
        status_sub = "Daytime orders only"
    k_cols[4].markdown(
        _kpi_card("Overall Business Status", status_txt, status_sub, tone=status_tone),
        unsafe_allow_html=True,
    )

    st.markdown("<div style='height:0.55rem'></div>", unsafe_allow_html=True)
    k_row2 = st.columns([1, 1, 3])
    k_row2[0].markdown(
        _kpi_card(
            "Night On-Time Delivery %",
            f"{m['night_on_time_pct']:.2f}%" if pd.notna(m["night_on_time_pct"]) else "N/A",
            "Delivered within promised minutes (filtered)" if pd.notna(m["night_on_time_pct"]) else "No night orders in filter",
        ),
        unsafe_allow_html=True,
    )
    k_row2[1].markdown(
        _kpi_card(
            "Night Repeat Rate",
            f"{m['night_repeat_pct']:.2f}%" if pd.notna(m["night_repeat_pct"]) else "N/A",
            "Night buyers with 2+ night orders (filtered)" if pd.notna(m["night_repeat_pct"]) else "No night buyers in filter",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="rec-banner">'
        '<div class="rec-kicker">Management Recommendation Preview</div>'
        '<p class="rec-text"><b>Keep late-night delivery running, but change how it operates.</b> '
        'Zippto should <b>end free night delivery immediately</b> and <b>pilot running fewer night stores in Hyderabad and Gurugram</b> (from 4 to 2 stores per city). '
        'Every city already earns positive variable money per order before fixed overnight store costs — losses come from giving away the ₹25 delivery fee and keeping too many low-volume stores open overnight.</p>'
        "</div>",
        unsafe_allow_html=True,
    )

    q7_worst = q7_full.iloc[0]
    q7_best = q7_full.iloc[-1]
    hg_loss = float(q7_full.loc[q7_full["city"].isin(["Hyderabad", "Gurugram"]), "total_night_cm_inr"].sum())
    tot_night_loss = float(q6_full.loc[NIGHT_KEY, "total_cm_inr"])
    hg_share = (hg_loss / tot_night_loss) * 100

    i1, i2, i3 = st.columns(3)
    with i1:
        st.markdown(
            f'<div class="info-card">'
            f'<div class="info-card-title">1. Night orders lose money overall — but not on every order</div>'
            f'<p class="info-card-body">Since launch (W9–W16), night orders lose <b>{_fmt_inr(float(q6_full.loc[NIGHT_KEY,"cm_per_order"]))}</b> each '
            f'while daytime earns <b>{_fmt_inr(float(q6_full.loc[DAY_KEY,"cm_per_order"]), signed=True)}</b>. '
            f'Before fixed overnight store costs (₹{store_cost_rate:,.0f}/store-night), each night order actually earns '
            f'<b>{_fmt_inr(float(q6_full.loc[NIGHT_KEY,"cm_before_store_per_order"]), signed=True)}</b>.</p>'
            f"</div>",
            unsafe_allow_html=True,
        )
    with i2:
        st.markdown(
            f'<div class="info-card">'
            f'<div class="info-card-title">2. Two cities cause most of the overnight loss</div>'
            f'<p class="info-card-body"><b>{q7_worst["city"]}</b> loses <b>{_fmt_inr(float(q7_worst["cm_per_night_order"]))}/order</b> '
            f'because its 4 stores average only {q7_worst["orders_per_store_night"]:.1f} orders per night. '
            f'Together, Hyderabad and Gurugram drive <b>{hg_share:.1f}%</b> of total night losses, while {q7_best["city"]} is nearly breakeven '
            f'({_fmt_inr(float(q7_best["cm_per_night_order"]))}/order).</p>'
            f"</div>",
            unsafe_allow_html=True,
        )
    with i3:
        st.markdown(
            f'<div class="info-card">'
            f'<div class="info-card-title">3. Free delivery boosted early buzz, then faded</div>'
            f'<p class="info-card-body">The free-delivery test raised Week 9 orders by <b>+{wk9_lift:.1f}%</b>, '
            f'but by Week 16 the extra lift dropped to <b>{wk16_lift_str}</b>. '
            f'It did not bring in statistically significant new night buyers (p = {float(conv_row["p-value"]):.3f}) and cut margin per user by '
            f'<b>{_fmt_inr(float(cm_user_row["Diff (T - C)"]), signed=True)}</b>.</p>'
            f"</div>",
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)

    wk_orders = fdf.groupby(["week_num", "is_night"], as_index=False).agg(orders=("order_id", "count"))
    wk_piv = wk_orders.pivot(index="week_num", columns="is_night", values="orders").fillna(0)
    x_wk = [f"Week {w}" for w in wk_piv.index]

    fig = go.Figure()
    if False in wk_piv.columns:
        fig.add_trace(
            go.Scatter(
                name="Day orders (06–24 IST)",
                x=x_wk,
                y=wk_piv[False],
                mode="lines+markers",
                line=dict(color=T["chart_neutral"], width=2.4),
                marker=dict(size=6),
                hovertemplate="<b>%{x}</b><br>Day orders: %{y:,.0f}<extra></extra>",
            )
        )
    if True in wk_piv.columns:
        fig.add_trace(
            go.Scatter(
                name="Night orders (00–04 IST)",
                x=x_wk,
                y=wk_piv[True],
                mode="lines+markers",
                line=dict(color=T["accent"], width=2.8),
                marker=dict(size=7),
                hovertemplate="<b>%{x}</b><br>Night orders: %{y:,.0f}<extra></extra>",
            )
        )
    fig.update_layout(**_chart_layout(height=320, yaxis=dict(title="Delivered orders")))
    night_share_txt = (
        f"Late-night delivery accounts for {m['night_share_pct']:.1f}% of selected delivered orders and has strong repeat demand ({m['night_repeat_pct']:.1f}% repeat buyers)."
        if has_night
        else "No late-night orders fall inside the current filter selection — choose Weeks 9–16 and include Night to compare."
    )
    _render_chart(
        "How do day and late-night order volumes compare each week?",
        "Weekly delivered orders split by daytime (06:00–24:00 IST) and late-night (00:00–04:00 IST) windows.",
        fig,
        night_share_txt,
    )

# ===========================================================================
# TAB 2 — PROFITABILITY
# ===========================================================================
with tabs[1]:
    _section_header(
        "Late-Night vs Daytime Profitability",
        "See where revenue is earned, where delivery and store costs go, and whether night orders clear breakeven.",
        scope_label="Filtered view",
        scope_tone="accent",
    )

    wk_night = fdf[fdf["is_night"]].copy()
    if len(wk_night) > 0:
        sn_wk = m["store_nights"].groupby("week_num", as_index=False).size().rename(columns={"size": "store_nights"})
        sn_wk["fixed_cost"] = sn_wk["store_nights"] * store_cost_rate * m["exp_share"]
        wk_cm = (
            wk_night.groupby("week_num", as_index=False)
            .agg(night_orders=("order_id", "count"), cm_pre=("cm_before_store", "sum"))
            .merge(sn_wk, on="week_num", how="left")
            .fillna({"fixed_cost": 0.0})
        )
        wk_cm["cm_per_order"] = (wk_cm["cm_pre"] - wk_cm["fixed_cost"]) / wk_cm["night_orders"]
        wk_cm["label"] = [f"Week {int(w)}" for w in wk_cm["week_num"]]

        fig = go.Figure(
            go.Bar(
                x=wk_cm["label"],
                y=wk_cm["cm_per_order"],
                marker_color=[T["danger"] if v < 0 else T["success"] for v in wk_cm["cm_per_order"]],
                text=[_fmt_inr(v, signed=True) for v in wk_cm["cm_per_order"]],
                textposition="outside",
                textfont=dict(color=T["text_primary"], size=10.5),
                hovertemplate="<b>%{x}</b><br>Night margin/order: ₹%{y:.2f}<extra></extra>",
            )
        )
        fig.add_hline(y=0, line_color=T["chart_zero"], line_width=1)
        y_min = min(-35, float(wk_cm["cm_per_order"].min()) * 1.45)
        y_max = max(15, float(wk_cm["cm_per_order"].max()) * 1.35)
        fig.update_layout(**_chart_layout(height=315, yaxis=dict(title="Margin per order (₹)", range=[y_min, y_max]), showlegend=False))
        best_wk = wk_cm.loc[wk_cm["cm_per_order"].idxmax()]
        worst_wk = wk_cm.loc[wk_cm["cm_per_order"].idxmin()]
        _render_chart(
            "How does late-night profitability change each week?",
            "Contribution margin per night order after delivery fees, discounts, rider pay, packaging, and fixed overnight store cost.",
            fig,
            f"Night margin stayed negative across the selection, ranging from {_fmt_inr(worst_wk['cm_per_order'])} in {worst_wk['label']} to {_fmt_inr(best_wk['cm_per_order'])} in {best_wk['label']}.",
        )
    else:
        st.info("No late-night orders match the current filters — select 'Night (00-04)' in the Hour band (IST) filter to see weekly night profitability.")

    col_a, col_b = st.columns([1.15, 1])
    with col_a:
        score_rows = []
        for label, is_n in [("Night (00:00–04:00 IST)", True), ("Day (06:00–24:00 IST)", False)]:
            sub = fdf[fdf["is_night"] == is_n]
            if len(sub) == 0:
                continue
            sc = m["store_cost_total"] if is_n else 0.0
            nr = float(sub["net_revenue"].sum())
            rc = float(sub["rider_cost_per_order"].sum())
            pk = float(sub["packaging_cost"].sum())
            cm_pre = nr - rc - pk
            cm_tot = cm_pre - sc
            score_rows.append({
                "Time Window": label,
                "Orders": len(sub),
                "Avg Basket": sub["gmv"].mean(),
                "On-Time %": sub["on_time"].mean() * 100,
                "Refund %": sub["refund_amount"].sum() / sub["gmv"].sum() * 100,
                "Before Store Cost": cm_pre / len(sub),
                "Fixed Store Cost": sc / len(sub),
                "Final Margin / Order": cm_tot / len(sub),
                "Total Margin": cm_tot,
            })
        score_df = pd.DataFrame(score_rows)
        st.markdown('<div class="chart-header">Day vs Night Financial Summary</div>', unsafe_allow_html=True)
        st.markdown('<div class="chart-desc">Per-order unit economics and total contribution margin for the currently filtered orders.</div>', unsafe_allow_html=True)
        _render_table(
            score_df,
            formats={
                "Orders": "{:,.0f}",
                "Avg Basket": "inr2",
                "On-Time %": "{:.1f}%",
                "Refund %": "{:.2f}%",
                "Before Store Cost": "inr2_signed",
                "Fixed Store Cost": "inr2",
                "Final Margin / Order": "inr2_signed",
                "Total Margin": "inr0",
            },
            color_cols={"Final Margin / Order", "Total Margin"},
        )
        if not is_default_sl:
            st.caption("Fixed overnight store costs are scaled to the selected cities, post-launch weeks, and experiment-group share.")

    with col_b:
        sel_wf = st.radio(
            "Inspect per-order breakdown for:",
            ["Night (00–04 IST)", "Day (06–24 IST)"],
            horizontal=True,
            key="wf_daypart_radio",
        )
        wf_is_n = sel_wf.startswith("Night")
        wf_sub = fdf[fdf["is_night"] == wf_is_n]
        if len(wf_sub) > 0:
            n_night_sel = int(fdf["is_night"].sum())
            store_per_ord = (m["store_cost_total"] / n_night_sel) if (wf_is_n and n_night_sel > 0) else 0.0
            goods_gm = float(0.22 * (wf_sub["gmv"] - wf_sub["discount"]).mean())
            fee_avg = float(wf_sub["delivery_fee"].mean())
            rider_avg = float(wf_sub["rider_cost_per_order"].mean())
            pkg_avg = float(wf_sub["packaging_cost"].mean())
            final_cm = goods_gm + fee_avg - rider_avg - pkg_avg - store_per_ord

            fig = go.Figure(
                go.Waterfall(
                    orientation="v",
                    measure=["relative", "relative", "relative", "relative", "relative", "total"],
                    x=["Product<br>Margin", "Delivery<br>Fee", "Rider<br>Cost", "Packaging", "Night Store<br>Cost", "Final<br>Margin"],
                    y=[goods_gm, fee_avg, -rider_avg, -pkg_avg, -store_per_ord, final_cm],
                    text=[_fmt_inr(x, signed=(0 < i < 5)) for i, x in enumerate([goods_gm, fee_avg, -rider_avg, -pkg_avg, -store_per_ord, final_cm])],
                    textposition="outside",
                    textfont=dict(color=T["text_primary"], size=10),
                    increasing=dict(marker=dict(color=T["success"])),
                    decreasing=dict(marker=dict(color=T["danger"])),
                    totals=dict(marker=dict(color=T["accent"] if final_cm >= 0 else T["danger"])),
                    connector=dict(line=dict(color=T["border"], width=1)),
                    hovertemplate="<b>%{x}</b><br>₹%{y:,.2f} per order<extra></extra>",
                )
            )
            fig.update_layout(**_chart_layout(height=305, showlegend=False, yaxis=dict(title="₹ per order", range=[min(-42, final_cm * 1.45), (goods_gm + fee_avg) * 1.3])))
            wf_msg = (
                f"Each night order earns {_fmt_inr(goods_gm + fee_avg)} before costs, leaves {_fmt_inr(goods_gm + fee_avg - rider_avg - pkg_avg, signed=True)} after rider & packaging, and drops to {_fmt_inr(final_cm, signed=True)} after fixed store cost."
                if wf_is_n
                else f"Daytime orders carry zero overnight store overhead and generate {_fmt_inr(final_cm, signed=True)} profit per order."
            )
            _render_chart("Where does each order's money go?", f"Average revenue and cost breakdown per {sel_wf} order.", fig, wf_msg)
        else:
            st.info(f"No {sel_wf} orders in the current filter selection.")

    n_night_sel = int(fdf["is_night"].sum())
    store_per_night_ord = (m["store_cost_total"] / n_night_sel) if n_night_sel > 0 else 0.0
    hr_ue = (
        fdf.groupby(["hour_ist", "is_night"], as_index=False)
        .agg(orders=("order_id", "count"), cm_pre=("cm_before_store", "mean"))
    )
    hr_ue["cm_per_order"] = hr_ue["cm_pre"] - np.where(hr_ue["is_night"], store_per_night_ord, 0.0)
    fig = go.Figure(
        go.Bar(
            x=hr_ue["hour_ist"],
            y=hr_ue["cm_per_order"],
            marker_color=[T["danger"] if v < 0 else T["accent"] for v in hr_ue["cm_per_order"]],
            text=[_fmt_inr(v, 0, signed=True) for v in hr_ue["cm_per_order"]],
            textposition="outside",
            textfont=dict(color=T["text_primary"], size=9.5),
            hovertemplate="<b>Hour %{x:02d}:00 IST</b><br>Margin/order: ₹%{y:.2f}<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=T["chart_zero"], line_width=1)
    fig.update_layout(
        **_chart_layout(
            height=305,
            showlegend=False,
            xaxis=dict(title="Hour of Day (IST)", tickmode="linear", dtick=1),
            yaxis=dict(title="Margin per order (₹)", range=[min(-38, hr_ue["cm_per_order"].min() * 1.45), max(120, hr_ue["cm_per_order"].max() * 1.24)]),
        )
    )
    _render_chart(
        "Which hours of the day make or lose money?",
        "Contribution margin per order by hour in IST. Red bars show loss-making hours; stores are closed between 04:00 and 06:00 IST.",
        fig,
        "Only the 00:00–04:00 IST overnight window loses money per order; every daytime hour earns ~₹90–99 per order.",
    )

    st.markdown("---")
    _section_header(
        "City × Hour-Band Contribution Margin",
        "Official cost-sheet formula respecting active filters. Each city's applicable overnight fixed cost (actual store-nights × ₹2,300 × city assignment share) is allocated exactly once to Night (00-04); all daytime bands carry ₹0.00.",
        scope_label="Filtered view",
        scope_tone="accent",
    )
    chb_df, chb_fixed_total = an.compute_city_hour_band_margin(
        cleaned, sel_cities, sel_bands, week_range, sel_exp
    )
    chb_disp = chb_df.drop(columns=["_alloc_total"]) if len(chb_df) > 0 else chb_df
    if len(chb_disp) > 0:
        _render_table(
            chb_disp,
            formats={
                "Delivered Orders": "{:,.0f}",
                "Var CM / Order (₹)": "inr2_signed",
                "Alloc. Fixed Cost / Order (₹)": "inr2",
                "Final CM / Order (₹)": "inr2_signed",
            },
            color_cols={"Final CM / Order (₹)"},
            max_height=340,
            na_text="N/A",
        )
        st.caption(
            f"Reconciliation check: total allocated overnight fixed cost across table = **{_fmt_inr(chb_fixed_total)}** "
            f"(filtered `store_cost_total` = **{_fmt_inr(m['store_cost_total'])}**; zero double-counting across daytime bands; "
            "zero-order Night rows show **N/A** for per-order margins while retaining applicable fixed cost)."
        )
    else:
        st.info("No rows match the selected filters.")

    st.markdown("---")
    _section_header(
        "Official Margin vs Refund-Adjusted Sensitivity",
        "Shows how sensitive profitability is to alternative refund-accounting choices (W9–W16, all cities). The official formula from cost_sheet.json is kept unchanged in headline KPIs.",
        fixed_scope=True,
    )
    sens = data["ue_sens"].rename(columns={
        "daypart": "Time Window",
        "orders": "Orders",
        "cm_spec_formula": "Official Formula (cost_sheet.json)",
        "cm_refund_on_goods_margin": "Refund Netted on 22% Margin",
        "cm_full_refund_deducted": "100% Refund Cash Deducted",
    })
    _render_table(
        sens,
        formats={
            "Orders": "{:,.0f}",
            "Official Formula (cost_sheet.json)": "inr2_signed",
            "Refund Netted on 22% Margin": "inr2_signed",
            "100% Refund Cash Deducted": "inr2_signed",
        },
        color_cols={"Official Formula (cost_sheet.json)", "Refund Netted on 22% Margin", "100% Refund Cash Deducted"},
    )
    st.caption(
        f"Because night refunds ({q9_full.loc[NIGHT_KEY,'refund_rate_pct']:.2f}%) are higher than daytime ({q9_full.loc[DAY_KEY,'refund_rate_pct']:.2f}%), "
        "deducting refunds lowers night profitability further — the business conclusion and city ranking do not change under any treatment."
    )

# ===========================================================================
# TAB 3 — CITY PERFORMANCE
# ===========================================================================
with tabs[2]:
    _section_header(
        "Which Cities Need Attention?",
        "Compare city demand, overnight store utilization, revenue, and customer repeat behaviour.",
        scope_label="Filtered view",
        scope_tone="accent",
    )

    c1, c2 = st.columns(2)
    with c1:
        city_gmv = fdf.groupby(["city", "is_night"], as_index=False)["net_gmv"].sum()
        city_order = city_gmv.groupby("city")["net_gmv"].sum().sort_values(ascending=True).index.tolist()
        fig = go.Figure()
        for is_n, name, col in [(False, "Day revenue", T["chart_neutral"]), (True, "Night revenue", T["accent"])]:
            sub = city_gmv[city_gmv["is_night"] == is_n].set_index("city").reindex(city_order)["net_gmv"].fillna(0.0)
            fig.add_trace(
                go.Bar(
                    name=name,
                    y=city_order,
                    x=sub / 1e5,
                    orientation="h",
                    marker_color=col,
                    hovertemplate="<b>%{y}</b><br>" + name + ": ₹%{x:,.2f} Lakhs<extra></extra>",
                )
            )
        fig.update_layout(
            **_chart_layout(
                height=315,
                barmode="stack",
                hovermode="y unified",
                xaxis=dict(title="Net GMV (₹ Lakhs)", showgrid=True, gridcolor=T["chart_grid"]),
                yaxis=dict(showgrid=False),
            )
        )
        top_city = city_order[-1]
        _render_chart(
            "Which cities generate the most revenue?",
            "Total net GMV (gross sales minus refunds) split between daytime and late-night orders.",
            fig,
            f"{top_city} leads revenue in the selected view; Bengaluru and Mumbai are roughly double the size of Gurugram and Hyderabad.",
        )

    with c2:
        st_sub = fdf[fdf["is_night"]]
        if len(st_sub) > 0 and len(m["store_nights"]) > 0:
            city_sn = m["store_nights"].groupby("city", as_index=False).agg(store_nights=("store_id", "count"))
            city_sn["fixed_cost"] = city_sn["store_nights"] * store_cost_rate * city_sn["city"].map(m["city_exp_share"]).fillna(0.0)
            city_ord = st_sub.groupby("city", as_index=False).agg(night_orders=("order_id", "count"), cm_pre=("cm_before_store", "sum"))
            cdf = city_sn.merge(city_ord, on="city", how="left").fillna({"night_orders": 0, "cm_pre": 0.0})
            cdf["cm_per_order"] = np.where(cdf["night_orders"] > 0, (cdf["cm_pre"] - cdf["fixed_cost"]) / cdf["night_orders"], np.nan)
            cdf = cdf.sort_values("cm_per_order")

            fig = go.Figure(
                go.Bar(
                    x=cdf["city"],
                    y=cdf["cm_per_order"],
                    marker_color=[T["danger"] if v < 0 else T["success"] for v in cdf["cm_per_order"]],
                    text=[_fmt_inr(v, signed=True) for v in cdf["cm_per_order"]],
                    textposition="outside",
                    textfont=dict(color=T["text_primary"], size=10.5),
                    hovertemplate="<b>%{x}</b><br>Night margin/order: ₹%{y:.2f}<extra></extra>",
                )
            )
            fig.add_hline(y=0, line_color=T["chart_zero"], line_width=1)
            fig.update_layout(**_chart_layout(height=315, showlegend=False, yaxis=dict(title="Night margin / order (₹)", range=[min(-65, cdf["cm_per_order"].min() * 1.28), max(14, cdf["cm_per_order"].max() * 1.35)])))
            worst_c = cdf.iloc[0]
            best_c = cdf.iloc[-1]
            _render_chart(
                "Which cities lose the most money on each night order?",
                "Late-night contribution margin per order including fixed cost for every night-enabled store.",
                fig,
                f"{worst_c['city']} loses the most ({_fmt_inr(worst_c['cm_per_order'])}/order) due to low order density, while {best_c['city']} is closest to breakeven ({_fmt_inr(best_c['cm_per_order'])}/order).",
            )
        else:
            st.info("Include post-launch Weeks 9–16 and the Night window to inspect city-level overnight margins.")

    _section_header(
        "Store Utilization & Breakeven Check",
        "Post-launch baseline (W9–W16, all cities): each night-enabled store costs ₹2,300/night, needing ~37 orders/night at the ₹25 fee to break even.",
        fixed_scope=True,
    )
    sc_disp = data["city_scen"].rename(columns={
        "city": "City",
        "actual_orders": "Night Orders",
        "store_nights": "Store-Nights",
        "orders_per_store_night": "Orders / Store-Night",
        "ctrl_cm_pre_store_per_ord": "Var. Margin (₹25 Fee)",
        "breakeven_orders_per_store_night": "Breakeven Orders / Night",
        "projected_cm_no_free_delivery": "Proj. Margin (4 Stores)",
        "projected_cm_half_stores_no_free_deliv": "Proj. Margin (2 Stores)*",
    })
    _render_table(
        sc_disp,
        formats={
            "Night Orders": "{:,.0f}",
            "Store-Nights": "{:,.0f}",
            "Orders / Store-Night": "{:.1f}",
            "Var. Margin (₹25 Fee)": "inr2",
            "Breakeven Orders / Night": "{:.1f}",
            "Proj. Margin (4 Stores)": "inr2_signed",
            "Proj. Margin (2 Stores)*": "inr2_signed",
        },
        color_cols={"Proj. Margin (4 Stores)", "Proj. Margin (2 Stores)*"},
    )
    st.caption("*Projected scenario assumes 100% of night demand is retained after consolidating 4 → 2 stores/city. See **Business Decisions** for both actual-volume and conservative control-volume scenarios.")

    _section_header(
        "City → Store Drilldown",
        "Inspect individual stores inside a selected city (respecting active filters). Overnight fixed cost (₹2,300/store-night × city assignment share) is charged only to night orders of night-enabled stores.",
        scope_label="Filtered view",
        scope_tone="accent",
    )
    drill_city = st.selectbox(
        "Select city to inspect stores",
        options=sorted(sel_cities),
        key="drill_city_select",
    )
    store_df = an.compute_store_performance(cleaned, drill_city, sel_bands, week_range, sel_exp)
    _render_table(
        store_df,
        formats={
            "Total Orders": "{:,.0f}",
            "GMV (₹)": "inr0",
            "AOV (₹)": "inr2",
            "On-Time %": "{:.1f}%",
            "Night Orders": "{:,.0f}",
            "Store-Nights": "{:,.0f}",
            "Alloc. Night Fixed Cost (₹)": "inr0",
            "Night CM / Order (₹)": "inr2_signed",
            "Day CM / Order (₹)": "inr2_signed",
        },
        color_cols={"Night CM / Order (₹)", "Day CM / Order (₹)"},
    )
    st.caption(
        f"Allocation note for **{drill_city}**: non-night-enabled stores (`Night Enabled = No`) incur **₹0** overnight fixed cost. "
        "Stores with zero night orders in the selected filters display **—** (`N/A`) for `Night CM / Order (₹)` rather than dividing by zero. "
        "Daytime margin never carries overnight fixed store cost."
    )

    c3, c4 = st.columns(2)
    with c3:
        n_df = fdf[fdf["is_night"]]
        if len(n_df) > 0:
            freq = n_df.groupby("customer_id").size().clip(upper=8).value_counts().sort_index()
            labels = [f"{k}" if k < 8 else "8+" for k in freq.index]
            fig = go.Figure(
                go.Bar(
                    x=labels,
                    y=freq.values,
                    marker_color=T["accent"],
                    text=[f"{v:,}" for v in freq.values],
                    textposition="outside",
                    textfont=dict(color=T["text_primary"], size=10),
                    hovertemplate="<b>%{x} night orders</b><br>Customers: %{y:,.0f}<extra></extra>",
                )
            )
            fig.update_layout(**_chart_layout(height=295, showlegend=False, xaxis=dict(title="Night orders per customer"), yaxis=dict(title="Customers")))
            _render_chart(
                "Do customers come back for late-night delivery?",
                "How many night orders each night buyer placed inside the selected period.",
                fig,
                f"{m['night_repeat_pct']:.1f}% of night buyers ordered at least twice, indicating strong repeat overnight demand.",
            )
        else:
            st.info("No night orders in the current selection.")

    with c4:
        night_custs = set(fdf.loc[fdf["is_night"], "customer_id"].unique())
        day_custs = set(fdf.loc[~fdf["is_night"], "customer_id"].unique())
        seg_df = pd.DataFrame({
            "Segment": ["Day Only", "Both Day & Night", "Night Only"],
            "Customers": [len(day_custs - night_custs), len(night_custs & day_custs), len(night_custs - day_custs)],
        })
        fig = go.Figure(
            go.Bar(
                x=seg_df["Segment"],
                y=seg_df["Customers"],
                marker_color=[T["chart_neutral"], T["accent"], T["accent_alt"]],
                text=[f"{v:,}" for v in seg_df["Customers"]],
                textposition="outside",
                textfont=dict(color=T["text_primary"], size=10.5),
                hovertemplate="<b>%{x}</b><br>Customers: %{y:,.0f}<extra></extra>",
            )
        )
        fig.update_layout(**_chart_layout(height=295, showlegend=False, yaxis=dict(title="Unique customers")))
        _render_chart(
            "Do night customers also shop during the day?",
            "Customer overlap between daytime and late-night ordering in the selected view.",
            fig,
            "Most night buyers also place daytime orders; see the full-cohort comparison below for whether night orders lift daytime habits.",
        )

    _section_header(
        "Do Night Buyers Order More During the Day? (Bonus 1)",
        "Compares post-launch daytime ordering across all 42,000 assigned customers who tried night delivery versus those who did not.",
        fixed_scope=True,
    )
    _render_table(
        bonus_res["bonus1_summary"],
        formats={
            "Customers": "{:,.0f}",
            "Avg Day Orders (W9-W16)": "{:.2f}",
            "Avg Day GMV (₹)": "inr2",
            "% Placing >=1 Day Order": "{:.2f}%",
        },
    )
    st.caption(
        f"Statistical test: day orders **p = {bonus_res['bonus1_p_orders']:.4f}**, day GMV **p = {bonus_res['bonus1_p_gmv']:.4f}**. "
        "There is **no statistically significant difference** — late-night orders neither boost nor cannibalise daytime demand."
    )

# ===========================================================================
# TAB 4 — EXPERIMENT RESULTS (ALWAYS FULL COHORT)
# ===========================================================================
with tabs[3]:
    _section_header(
        "Free-Delivery Experiment Results",
        "Evaluated on all 42,000 assigned customers (W9–W16, all cities). Did waiving the ₹25 night fee create profitable new behaviour or simply reduce profit?",
        fixed_scope=True,
    )

    st.markdown(
        '<div class="info-card" style="margin-bottom:0.85rem;">'
        '<div class="info-card-title">What was tested?</div>'
        f'<p class="info-card-body">Starting 28 September 2026 (Week 9), Zippto randomly split all <b>{exp_res["n_ctrl"] + exp_res["n_treat"]:,} customers</b> '
        f'into two balanced groups: <b>Control ({exp_res["n_ctrl"]:,} users)</b> paid the standard <b>₹25 night delivery fee</b>, while '
        f'<b>Free Delivery ({exp_res["n_treat"]:,} users)</b> paid <b>₹0</b>. Every user was evaluated individually (no double-counting repeat orders), '
        f'with zero fee contamination across groups.</p>'
        "</div>",
        unsafe_allow_html=True,
    )

    e1, e2, e3 = st.columns(3)
    e1.markdown(
        _kpi_card(
            "Did more customers try night delivery?",
            f"{treat_conv_pct:.2f}% vs {ctrl_conv_pct:.2f}%",
            f"Not statistically significant (p = {float(conv_row['p-value']):.3f})",
            tone="warn",
        ),
        unsafe_allow_html=True,
    )
    e2.markdown(
        _kpi_card(
            "Night orders per assigned user",
            f"{float(freq_row['Free Delivery']):.4f} vs {float(freq_row['Control']):.4f}",
            f"+{float(freq_row['Lift (%)']):.2f}% cumulative lift (p < 0.001) — faded to {wk16_lift_str} by W16",
        ),
        unsafe_allow_html=True,
    )
    e3.markdown(
        _kpi_card(
            "Variable margin per assigned user",
            f"{_fmt_inr(float(cm_user_row['Free Delivery']))} vs {_fmt_inr(float(cm_user_row['Control']))}",
            f"{_fmt_inr(float(cm_user_row['Diff (T - C)']), signed=True)} ({float(cm_user_row['Lift (%)']):.1f}%, p < 0.001)",
            tone="loss",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="rec-banner danger">'
        '<div class="rec-kicker">Experiment Verdict: More Orders Did Not Mean More Profit</div>'
        f'<p class="rec-text">Waiving the ₹25 delivery fee produced a short-lived rush of orders in Weeks 9–10, '
        f'<b>did not bring in significantly more new night buyers</b>, and <b>lost all extra order lift by Week 16 ({wk16_lift_str})</b>. '
        f'Because every free-delivery order earned only {_fmt_inr(treat_var_cm)} variable margin (versus {_fmt_inr(ctrl_var_cm)} in Control), '
        f'free delivery simply transferred money from Zippto to existing buyers. <b>Recommendation: end free delivery.</b></p>'
        "</div>",
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns([1.2, 1])
    with c1:
        fig = go.Figure(
            go.Scatter(
                name="Extra orders from free delivery (%)",
                x=wk_exp["week_label"],
                y=wk_exp["lift_pct"],
                mode="lines+markers+text",
                text=[f"{v:+.1f}%" for v in wk_exp["lift_pct"]],
                textposition="top center",
                textfont=dict(color=T["text_primary"], size=9.5),
                line=dict(color=T["accent"], width=2.6),
                marker=dict(size=7, color=[T["danger"] if v <= 0.1 else T["accent"] for v in wk_exp["lift_pct"]]),
                error_y=dict(
                    type="data",
                    symmetric=False,
                    array=(wk_exp["lift_ci_high_pct"] - wk_exp["lift_pct"]).tolist(),
                    arrayminus=(wk_exp["lift_pct"] - wk_exp["lift_ci_low_pct"]).tolist(),
                    color=T["chart_neutral"],
                    thickness=1.2,
                ),
                hovertemplate="<b>%{x}</b><br>Order lift vs control: %{y:+.1f}%<extra></extra>",
            )
        )
        fig.add_hline(y=0, line_dash="dash", line_color=T["text_muted"], line_width=1)
        fig.update_layout(**_chart_layout(height=340, yaxis=dict(title="Lift vs control (%)")))
        w15_row = wk_exp[wk_exp["week_num"] == 15].iloc[0]
        w16_row = wk_exp[wk_exp["week_num"] == 16].iloc[0]
        _render_chart(
            "Did free delivery keep increasing customer orders?",
            "Weekly percentage difference in night orders per user (Free Delivery minus Control), with 95% confidence bars.",
            fig,
            f"Cumulative lift is +14.85% (statistically significant), but weekly lift declined over time. In W15 (95% CI: {w15_row['lift_ci_low_pct']:+.1f}% to {w15_row['lift_ci_high_pct']:+.1f}%, p = {w15_row['p_value']:.3f}) and W16 ({w16_row['lift_ci_low_pct']:+.1f}% to {w16_row['lift_ci_high_pct']:+.1f}%, p = {w16_row['p_value']:.3f}), the intervals include zero and do not establish a statistically significant positive weekly lift — do not read the cumulative lift as a persistent ~15% increase.",
        )

    with c2:
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                name="Control (₹25 fee)",
                x=wk_exp["week_label"],
                y=wk_exp["ctrl_cm_pre_per_user"],
                marker_color=T["success"],
                hovertemplate="<b>%{x}</b><br>Control margin/user: ₹%{y:.2f}<extra></extra>",
            )
        )
        fig.add_trace(
            go.Bar(
                name="Free Delivery (₹0 fee)",
                x=wk_exp["week_label"],
                y=wk_exp["treat_cm_pre_per_user"],
                marker_color=T["danger"],
                hovertemplate="<b>%{x}</b><br>Free delivery margin/user: ₹%{y:.2f}<extra></extra>",
            )
        )
        fig.update_layout(**_chart_layout(height=340, barmode="group", yaxis=dict(title="Margin per assigned user (₹)")))
        _render_chart(
            "Did free delivery generate more profit per customer?",
            "Weekly night contribution margin (before fixed store cost) per assigned user in each group.",
            fig,
            "Control earned more margin per customer in every single week — even during the Week 9 launch spike.",
        )

    _section_header(
        "Detailed Statistical Comparison",
        "Conversion, order-count, and margin tests use all assigned users; Night AOV compares average basket among night buyers (95% confidence). 'No' means we cannot rule out random chance.",
        fixed_scope=True,
    )
    out_disp = exp_res["outcomes"].copy()

    def _fmt_out(row, col):
        v = row[col]
        if row["Format"] == "pct":
            return f"{v * 100:.2f}%"
        if row["Format"] == "inr":
            return _fmt_inr(v, signed=(col == "Diff (T - C)"))
        return f"{v:.4f}" if col != "Diff (T - C)" else f"{v:+.4f}"

    formatted_out = pd.DataFrame({
        "Metric": out_disp["Metric"],
        "Free Delivery": [_fmt_out(r, "Free Delivery") for _, r in out_disp.iterrows()],
        "Control": [_fmt_out(r, "Control") for _, r in out_disp.iterrows()],
        "Difference (T − C)": [_fmt_out(r, "Diff (T - C)") for _, r in out_disp.iterrows()],
        "Lift (%)": [f"{v:+.2f}%" for v in out_disp["Lift (%)"]],
        "95% Confidence Interval": [f"[{_fmt_out(r, 'CI Low')}, {_fmt_out(r, 'CI High')}]" for _, r in out_disp.iterrows()],
        "p-value": [f"{p:.2e}" if p < 0.001 else f"{p:.4f}" for p in out_disp["p-value"]],
        "Statistically Significant?": out_disp["Significant (95%)"],
        "Test Used": out_disp["Test"],
    })
    _render_table(
        formatted_out,
        right_cols={"Free Delivery", "Control", "Difference (T − C)", "Lift (%)", "p-value"},
    )

    with st.expander("Check experiment fairness (randomisation & contamination checks)"):
        b1, b2 = st.columns([1.3, 1])
        with b1:
            _render_table(exp_res["balance"], formats={"p-value": "{:.4f}"})
        with b2:
            cb = exp_res["city_balance_pct"]
            fig = go.Figure()
            for grp, label, col in [("control", "Control", T["chart_neutral"]), ("free_delivery", "Free Delivery", T["accent"])]:
                fig.add_trace(go.Bar(name=label, x=cb.columns.tolist(), y=cb.loc[grp].values, marker_color=col))
            fig.update_layout(**_chart_layout(height=255, barmode="group", yaxis=dict(title="% of users")))
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

# ===========================================================================
# TAB 5 — BUSINESS DECISIONS (FULL COHORT)
# ===========================================================================
with tabs[4]:
    _section_header(
        "Recommended Management Plan",
        "Post-launch portfolio view (W9–W16, all cities), separating observed results from operational scenario assumptions.",
        fixed_scope=True,
    )

    st.markdown(
        '<div class="rec-banner">'
        '<div class="rec-kicker">Executive Decision: Modify &amp; Restrict — Do Not Shut Down</div>'
        '<p class="rec-text"><b>1. End free night delivery now</b> (restore ₹25 fee across all cities). '
        '<b>2. Keep Bengaluru at 4 night stores</b> (clears breakeven in both volume scenarios); <b>monitor Mumbai</b> (borderline: +₹4.52 in actual-volume vs −₹0.74 in control-volume). '
        '<b>3. Run a 4-week pilot consolidating Hyderabad and Gurugram from 4 to 2 night hub stores</b> — do not close permanently unless all operational guardrails hold.</p>'
        "</div>",
        unsafe_allow_html=True,
    )

    sc = data["city_scen"].copy()
    cv_df = data["ctrl_vol_scen"].copy()
    sc_ord = sc.sort_values("projected_cm_no_free_delivery", ascending=False)
    cv_map = cv_df.set_index("City")
    q7_map = q7_full.set_index("city")
    actual_vals = [float(q7_map.loc[c, "cm_per_night_order"]) for c in sc_ord["city"]]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Observed actual (blended fees)",
            x=sc_ord["city"],
            y=actual_vals,
            marker_color=T["danger"],
            text=[_fmt_inr(v, signed=True) for v in actual_vals],
            textposition="outside",
            textfont=dict(color=T["text_primary"], size=9.5),
        )
    )
    fig.add_trace(
        go.Bar(
            name="Actual-volume proj. (₹25 fee, 4 st.)",
            x=sc_ord["city"],
            y=sc_ord["projected_cm_no_free_delivery"],
            marker_color=T["accent"],
            text=[_fmt_inr(v, signed=True) for v in sc_ord["projected_cm_no_free_delivery"]],
            textposition="outside",
            textfont=dict(color=T["text_primary"], size=9.5),
        )
    )
    cv4_vals = [float(cv_map.loc[c, "4-Store CM / Ord (₹)"]) for c in sc_ord["city"]]
    fig.add_trace(
        go.Bar(
            name="Control-volume proj. (₹25 fee, 4 st.)",
            x=sc_ord["city"],
            y=cv4_vals,
            marker_color=T["warning"],
            text=[_fmt_inr(v, signed=True) for v in cv4_vals],
            textposition="outside",
            textfont=dict(color=T["text_primary"], size=9.5),
        )
    )
    cv2_vals = [float(cv_map.loc[c, "2-Store CM / Ord (₹)"]) for c in sc_ord["city"]]
    fig.add_trace(
        go.Bar(
            name="Control-volume proj. (₹25 fee, 2 st.)*",
            x=sc_ord["city"],
            y=cv2_vals,
            marker_color=T["success"],
            text=[_fmt_inr(v, signed=True) for v in cv2_vals],
            textposition="outside",
            textfont=dict(color=T["text_primary"], size=9.5),
        )
    )
    fig.add_hline(y=0, line_color=T["chart_zero"], line_width=1)
    fig.update_layout(**_chart_layout(height=355, barmode="group", yaxis=dict(title="Night margin / order (₹)", range=[-66, 52])))
    _render_chart(
        "How do the two volume scenarios compare by city?",
        "Compares observed margins against the optimistic actual-volume case and the conservative control-volume case (scaled by each city's control share). Neither projection is guaranteed.",
        fig,
        "Bengaluru clears breakeven in both scenarios; Mumbai is borderline (+₹4.52 actual-volume vs −₹0.74 control-volume); Gurugram and Hyderabad require consolidation evaluation.",
    )

    st.markdown('<div class="chart-header">Scenario A — Original Actual-Volume Case (Optimistic)</div>', unsafe_allow_html=True)
    st.markdown('<div class="chart-desc">Assumes 100% of blended actual night orders remain after restoring the ₹25 fee (control-group variable CM/order applied to both groups\' order volume).</div>', unsafe_allow_html=True)
    _render_table(
        data["cons_sens"],
        formats={
            "Ctrl Var CM/Ord (₹)": "inr2",
            "CM @ 100% Ret. (₹)": "inr2_signed",
            "CM @ 90% Ret. (₹)": "inr2_signed",
            "CM @ 80% Ret. (₹)": "inr2_signed",
            "CM @ 70% Ret. (₹)": "inr2_signed",
        },
        color_cols={"CM @ 100% Ret. (₹)", "CM @ 90% Ret. (₹)", "CM @ 80% Ret. (₹)", "CM @ 70% Ret. (₹)"},
    )

    st.markdown('<div class="chart-header">Scenario B — Control-Volume Case (Conservative)</div>', unsafe_allow_html=True)
    st.markdown('<div class="chart-desc">Estimates full-city night volume under Control-group behaviour (<code>control night orders ÷ city control assignment share</code>). Does not assume extra free-delivery volume persists.</div>', unsafe_allow_html=True)
    _render_table(
        cv_df[[
            "City",
            "Ctrl Assignment Share",
            "Ctrl Night Orders",
            "Est. Full-City Vol",
            "Var CM / Ord (₹)",
            "4-Store CM / Ord (₹)",
            "2-Store CM / Ord (₹)",
            "2-St. Breakeven Ret. (%)",
            "2-St. CM @ 90% Ret. (₹)",
        ]],
        formats={
            "Ctrl Assignment Share": "{:.4f}",
            "Ctrl Night Orders": "{:,.0f}",
            "Est. Full-City Vol": "{:,.1f}",
            "Var CM / Ord (₹)": "inr2",
            "4-Store CM / Ord (₹)": "inr2_signed",
            "2-Store CM / Ord (₹)": "inr2_signed",
            "2-St. Breakeven Ret. (%)": "{:.1f}%",
            "2-St. CM @ 90% Ret. (₹)": "inr2_signed",
        },
        color_cols={"4-Store CM / Ord (₹)", "2-Store CM / Ord (₹)", "2-St. CM @ 90% Ret. (₹)"},
    )

    d1, d2 = st.columns([1.05, 1.15])
    with d1:
        st.markdown('<div class="chart-header">Breakeven Retention &amp; 90% Headroom Summary</div>', unsafe_allow_html=True)
        act_idx = data["cons_sens"].set_index("City")
        be_compare = pd.DataFrame([
            {
                "City": c,
                "Actual-Vol BE Ret.": str(act_idx.loc[c, "Breakeven Retention"]),
                "Actual-Vol @ 90% (₹)": float(act_idx.loc[c, "CM @ 90% Ret. (₹)"]),
                "Control-Vol BE Ret.": f"{float(cv_map.loc[c, '2-St. Breakeven Ret. (%)']):.1f}%",
                "Control-Vol @ 90% (₹)": float(cv_map.loc[c, "2-St. CM @ 90% Ret. (₹)"]),
            }
            for c in ["Gurugram", "Hyderabad"]
        ])
        _render_table(
            be_compare,
            formats={"Actual-Vol @ 90% (₹)": "inr2_signed", "Control-Vol @ 90% (₹)": "inr2_signed"},
            color_cols={"Actual-Vol @ 90% (₹)", "Control-Vol @ 90% (₹)"},
        )
        st.caption(
            "In the actual-volume case, financial breakeven is ~**80.5%** (Gurugram) and **80.4%** (Hyderabad). "
            "In the conservative control-volume case, breakeven rises to ~**89.2%** (Gurugram) and **84.6%** (Hyderabad). "
            "The **90%** pilot threshold is a minimum operational target slightly above Gurugram's conservative breakeven — **not** a large safety buffer."
        )

    with d2:
        st.markdown('<div class="chart-header">4-Week Phased Pilot &amp; Operational Guardrails</div>', unsafe_allow_html=True)
        st.markdown('<div class="chart-desc">Test 4 → 2 night-enabled hub stores in one city first (Hyderabad or Gurugram). Expand only if all four guardrails hold:</div>', unsafe_allow_html=True)
        pilot_df = pd.DataFrame([
            {"Guardrail Metric": "On-Time Delivery SLA", "Baseline": "80.0% (15-min promise)", "Pilot Threshold": "≥ 78% on-time", "Action if Breached": "Pause / rebalance radius"},
            {"Guardrail Metric": "Weekly Order Retention", "Baseline": "100% pre-pilot orders", "Pilot Threshold": "≥ 90% retained", "Action if Breached": "Revert 3rd store (ctrl BE 89.2%/84.6%)"},
            {"Guardrail Metric": "Rider Utilisation & Wait", "Baseline": "Track dispatch wait", "Pilot Threshold": "No sustained queue spikes", "Action if Breached": "Add 00–02 IST rider shifts"},
            {"Guardrail Metric": "Night Refund Rate", "Baseline": "Hyd 2.40% / Gur 2.73%", "Pilot Threshold": "≤ 3.0% of GMV", "Action if Breached": "Audit missing/damaged items"},
        ])
        _render_table(pilot_df)

    fa1, fa2 = st.columns(2)
    with fa1:
        st.markdown(
            f'<div class="info-card">'
            f'<div class="info-card-title">Observed Facts vs Assumptions</div>'
            f'<p class="info-card-body">'
            f'<b>Observed (hard data, W9–W16):</b> Night loses {_fmt_inr(float(q6_full.loc[NIGHT_KEY,"cm_per_order"]))}/order; '
            f'variable margin is positive in all 4 cities; free delivery lift hit {wk16_lift_str} by W16; night repeat rate is {q8_full["night_repeat_rate_pct"]:.1f}%.<br/>'
            f'<b>Assumed (not guaranteed):</b> Restoring ₹25 fee retains control-group margin levels; '
            f'2-store projections assume 100% demand retention and unchanged rider cost per order.'
            f"</p></div>",
            unsafe_allow_html=True,
        )
    with fa2:
        half_save_l = (4 * 56 * store_cost_rate) / 1e5
        st.markdown(
            f'<div class="info-card">'
            f'<div class="info-card-title">90-Day Action Roadmap</div>'
            f'<p class="info-card-body">'
            f'<b>Day 1:</b> Sunset blanket free night delivery; restore ₹25 fee.<br/>'
            f'<b>Week 2:</b> Maintain 4 night stores in Bengaluru; monitor Mumbai closely (borderline in control-volume case).<br/>'
            f'<b>Weeks 4–7:</b> Pilot 4 → 2 night hubs in Hyderabad/Gurugram (up to <b>₹{half_save_l:.2f}L</b> fixed-cost saving per 8 weeks if demand holds).<br/>'
            f'<b>Week 8:</b> Review refund root causes and test a minimum order value (e.g., ₹599) to lift ₹475 night baskets.'
            f"</p></div>",
            unsafe_allow_html=True,
        )

    st.markdown("---")
    _section_header(
        "Short-Term Demand Projection (Weeks 17–20)",
        f"Data cutoff: {bonus_res['bonus2_data_cutoff']} (end of Week 16). Actual W17–W20 observations are NOT in the supplied dataset — values below are illustrative projections.",
        scope_label="Projection · Not observed",
        scope_tone="warning",
    )
    hist = bonus_res["bonus2_history"]
    fc = bonus_res["bonus2_forecast"]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            name="Observed total night orders",
            x=[f"W{w}" for w in hist["week_num"]],
            y=hist["total_night_orders"],
            mode="lines+markers",
            line=dict(color=T["chart_neutral"], width=1.8, dash="dot"),
            hovertemplate="<b>%{x}</b><br>Total observed: %{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="Observed control scaled (₹25 fee)",
            x=[f"W{w}" for w in hist["week_num"]],
            y=hist["steady_state_orders"],
            mode="lines+markers",
            line=dict(color=T["accent"], width=2.4),
            hovertemplate="<b>%{x}</b><br>Steady-state observed: %{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="Projection (W17–W20, 95% PI)",
            x=[f"W{w}" for w in fc["week_num"]],
            y=fc["forecast_orders"],
            mode="lines+markers",
            line=dict(color=T["success"], width=2.4, dash="dash"),
            error_y=dict(type="data", array=(fc["high_band"] - fc["forecast_orders"]).tolist(), visible=True, color=T["success"], thickness=1.2),
            hovertemplate="<b>%{x} (projected)</b><br>Trend: %{y:,.0f} orders<extra></extra>",
        )
    )
    fig.add_vline(x=7, line_dash="dot", line_color=T["text_muted"], line_width=1)
    fig.update_layout(**_chart_layout(height=310, yaxis=dict(title="Weekly night orders")))
    _render_chart(
        "What might weekly night demand look like if free delivery ends?",
        "OLS trend fitted to observed Weeks 9–16 control-group orders scaled to 42,000 users, with widening 95% prediction intervals.",
        fig,
        f"Expect roughly {int(fc.iloc[0]['forecast_orders']):,}–{int(fc.iloc[-1]['forecast_orders']):,} night orders/week, with wide uncertainty (±{fc.iloc[0]['pi_half_width']} in W17 to ±{fc.iloc[-1]['pi_half_width']} in W20) — the 8-week trend slope ({bonus_res['bonus2_slope_per_week']:+.1f}/wk, R² = {bonus_res['bonus2_r_squared']}, p = {bonus_res['bonus2_slope_p']:.3f}) is not statistically significant.",
    )

# ===========================================================================
# TAB 6 — DATA & METHODOLOGY (ALWAYS FULL DATASET)
# ===========================================================================
with tabs[5]:
    _section_header(
        "Data Quality, SQL & Methodology",
        "Technical reference across all 16 weeks. Integrity checks run on load and raise errors if key, join, or refund checks fail.",
        fixed_scope=True,
    )

    dq_cols = st.columns(5)
    dq_cols[0].markdown(_kpi_card("Raw Rows", f"{dq_sum['raw_rows']:,}", "orders.csv"), unsafe_allow_html=True)
    dq_cols[1].markdown(_kpi_card("Duplicates Removed", f"{dq_sum['total_dup_rows']:,}", f"{dq_sum['exact_dup_rows']:,} exact + {dq_sum['non_exact_dup_rows']:,} non-exact"), unsafe_allow_html=True)
    dq_cols[2].markdown(_kpi_card("UTC Rows Converted", f"{dq_sum['utc_raw_rows']:,}", "All legacy_pos ('Z' suffix)"), unsafe_allow_html=True)
    dq_cols[3].markdown(_kpi_card("Test Orders Excluded", f"{dq_sum['test_orders_removed']:,}", "Unique is_test=True rows"), unsafe_allow_html=True)
    dq_cols[4].markdown(_kpi_card("Refunds Linked", f"{dq_sum['refund_rows']:,}", "0 unmatched | +6h trap fixed"), unsafe_allow_html=True)

    st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)
    st.markdown('<div class="chart-header">Data Cleaning Audit Report</div>', unsafe_allow_html=True)
    _render_table(
        cleaned["dq_report"],
        formats={"Rows Affected": "{:,.0f}", "Count Before": "{:,.0f}", "Count After": "{:,.0f}"},
    )

    c1, c2 = st.columns([1.25, 1])
    with c1:
        tz = cleaned["tz_validation"]
        fig = go.Figure()
        fig.add_trace(go.Scatter(name="app (IST)", x=tz["hour"], y=tz["app_ist_pct"], mode="lines+markers", line=dict(color=T["accent"], width=2.2)))
        fig.add_trace(go.Scatter(name="legacy_pos (converted to IST)", x=tz["hour"], y=tz["legacy_ist_pct"], mode="lines", line=dict(color=T["success"], width=2.2, dash="dash")))
        fig.add_trace(go.Scatter(name="legacy_pos (raw UTC — misaligned)", x=tz["hour"], y=tz["legacy_raw_utc_pct"], mode="lines", line=dict(color=T["danger"], width=1.7, dash="dot")))
        fig.update_layout(**_chart_layout(height=295, xaxis=dict(title="Hour of Day", tickmode="linear", dtick=2), yaxis=dict(title="% of orders")))
        _render_chart(
            "How do we know legacy_pos timestamps were in UTC?",
            "Hourly order share for app (naive IST) compared with legacy_pos before and after converting UTC to IST (+05:30).",
            fig,
            "After UTC→IST conversion, legacy_pos aligns almost identically with app across all 24 hours — including 0% orders in closed hours 04–05 IST.",
        )
    with c2:
        st.markdown('<div class="chart-header">City Spelling Normalisation (13 Raw → 4 Canonical)</div>', unsafe_allow_html=True)
        st.markdown('<div class="chart-desc">Whitespace trimmed, lowercased, and mapped before deduplicating.</div>', unsafe_allow_html=True)
        _render_table(cleaned["city_corrections"], formats={"raw_rows": "{:,.0f}"}, max_height=290)

    _section_header(
        "Official 12 Business Questions (DuckDB SQL)",
        "Every answer below is executed directly from analysis.sql against the full cleaned dataset.",
        fixed_scope=True,
    )
    _render_table(q_df[["Q#", "Business Question", "Final Answer", "Explanation"]])
    with st.expander("View executable SQL queries (Q1–Q12 from analysis.sql)"):
        for r in q_df.itertuples():
            st.markdown(f"**{r._1}: {r._2}** — `{r._3}`")
            st.code(r._4, language="sql")

    m1, m2 = st.columns(2)
    with m1:
        with st.expander("Cost-sheet assumptions & refund accounting", expanded=True):
            cs = cleaned["cost_sheet"]
            st.markdown(
                f"""
                - **Goods gross margin:** `{cs['gross_margin_on_goods'] * 100:.0f}%` of `(GMV − discount)`
                - **Packaging cost:** `₹{cs['packaging_cost_per_order']:.2f}` per order
                - **Rider cost by hour:** `₹58` (00–03 IST), `₹42` (04–05, 22–23 IST), `₹34` (06–21 IST)
                - **Night dark-store fixed cost:** `₹{cs['night_store_cost_per_store_per_night_inr']:,.0f}` per night-enabled store-night (16 stores × 56 nights = `896` store-nights, including zero-order nights)
                - **Official Net Revenue formula (`cost_sheet.json`):** `0.22 × (GMV − discount) + delivery_fee`
                - **Refund sensitivity:** Also reported side-by-side netting 22% goods margin on refunded GMV and 100% refund cash.
                """
            )
    with m2:
        with st.expander("Statistical, forecasting & integrity methodology", expanded=True):
            st.markdown(
                f"""
                - **Experiment unit:** Assigned customer (`n = 42,000`), avoiding pseudoreplication from repeat orders.
                - **Hypothesis tests:** Two-proportion z-test (conversion); Welch's t-test with 95% CIs (counts, AOV, margin).
                - **Forecasting (W17–W20):** Linear OLS on W9–W16 control-group weekly orders scaled to 42,000 users; 95% prediction intervals (`df = {bonus_res['bonus2_dof']}`, `t = {bonus_res['bonus2_t_crit']}`); cutoff **{bonus_res['bonus2_data_cutoff']}**.
                - **Integrity assertions:** Exact customer↔assignment set match, zero duplicate keys, valid `experiment_group` values, complete FK/cost joins, and negative-GMV matched refund records.
                """
            )

    st.markdown("---")
    _section_header(
        "Ask the Data (Bonus 3)",
        "Type a plain-English business question to run the matching DuckDB query against the full cleaned dataset.",
        fixed_scope=True,
    )
    user_q = st.text_input(
        "Question",
        key="ask_data_input",
        label_visibility="collapsed",
        placeholder="e.g., Which city has the worst night margin? / What is the refund rate? / Promo code breakdown?",
    )
    if user_q:
        ans_text, used_sql, res_df = _answer_natural_question(user_q, cleaned, queries)
        st.markdown(ans_text)
        if res_df is not None:
            _render_table(res_df)
            with st.expander("View SQL executed"):
                st.code(used_sql, language="sql")

    with st.expander("AI Assistance & Judgment Disclosure (M7)"):
        st.markdown(
            """
            **AI Assistance**

            AI tools were used as development assistants during selected parts of the project, including:
            - Supporting the implementation and refinement of DuckDB SQL queries.
            - Assisting with Python debugging and statistical analysis implementation.
            - Improving PDF report formatting and Plotly visualisations.
            - Assisting with Streamlit UI development, responsive layouts, and theme consistency.

            **My Role & Technical Judgment**

            I defined the project objective, business problem, and analytical requirements. I reviewed the generated implementations, made decisions about which changes were appropriate, tested the application, and refined the project based on identified issues. Particular attention was given to data integrity, experiment methodology, financial calculations, and the interpretation of business results.

            **Verification & Validation**

            AI-generated suggestions and code were not treated as automatically correct. The project was checked through:
            - **Data-integrity validations** inside `analysis.py` (exact customer–assignment match, duplicate keys, FK/cost mappings, refund linkage).
            - **22 automated unit and integrity tests** in `tests/test_analysis.py` (runnable via `python -m unittest discover -s tests -v` or `pytest`).
            - **SQL-to-Python reconciliation checks** run separately against `analysis.sql` (`Q1`, `Q3`, `Q6`, `Q7`, `Q8`, `Q9`, plus execution of `Q1–Q12`).
            - **Application-level checks** using Streamlit `AppTest` (verifying tabs, filter behaviour, fixed-scope isolation, and Light/Dark theme switching), distinct from the 22 automated unit and integrity tests and separate from manual browser visual review.

            Key issues caught and addressed during review include duplicate `order_id` rows differing in city/timezone, `+6h` refund timestamps, city-specific fixed-cost allocation for filtered views, flat vs widening OLS prediction intervals, consolidation retention sensitivity, PDF layout/glyph overflow, and Light/Dark theme contrast conflicts.

            **Development Philosophy**

            AI was used to accelerate development and assist with technical implementation, not as a substitute for analytical judgment. The goal was a reproducible analysis and business dashboard whose findings can be explained and defended.
            """
        )
