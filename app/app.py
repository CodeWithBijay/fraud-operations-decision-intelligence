"""Fraud Operations Decision Intelligence — Week 11 application.

Decision-maker: Fraud Operations Lead.
Decisions supported: which of today's fraud alerts the team reviews first (limited capacity),
and how much review capacity to plan for tomorrow.

Pages
    Alert queue            ranked alerts, filters, policy comparison, volume, trends, team performance
    Alert investigation    rules fired, customer history, model explanation, what-if + summary, decisions
    Fraud risk model       KPI 1, model performance, overall predictor importance
    Alert volume forecast  KPI 2, forecast with range, overall importance, what-if + summary

Data (PostgreSQL, database fraud_risk_db)
    transaction, transaction_features, alert_queue, alert_rule_config, ops_decision_log
Models (folder models/, built by src/modeling/evaluate_week11.py)
    fraud_model.joblib, alert_volume_model.joblib

Run:  streamlit run app/app.py
"""
import hashlib
import hmac
import html
import time
import json
import os
import sys

import altair as alt
import joblib
import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from scipy.stats import nbinom, poisson
from sqlalchemy import URL, create_engine, text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "modeling"))
from common import (MODEL_DIR, SOURCE_COLUMNS_ALL, fraud_design, linear_contributions,  # noqa: E402
                    sigmoid, volume_design, volume_lags)

st.set_page_config(page_title="FraudOps · Decision Intelligence", page_icon=":material/shield:",
                   layout="wide", initial_sidebar_state="expanded")

# LIGHT/DARK THEME: "case desk" look. Slate ink, paper grey, audit teal (inside capacity), signal red (beyond it).
THEME_MODE = "light" if st.context.theme.type == "light" else "dark"
PALETTES = {
    "light": {"bg": "#EDEFEC", "bg2": "#EDEFEC", "panel": "#FFFFFF", "panel2": "#F4F5F2",
              "line": "#D6DBD5", "line-strong": "#B9C1BA", "accent": "#0E6B66", "accent-soft": "rgba(14,107,102,.09)",
              "accent-line": "rgba(14,107,102,.35)", "rail": "#17212B", "rail-2": "#1F2B37", "rail-text": "#A9B6BF",
              "rose": "#B8322A", "rose-soft": "rgba(184,50,42,.08)", "green": "#0E6B66", "amber": "#9A6412",
              "amber-soft": "rgba(154,100,18,.10)", "text": "#17212B", "muted": "#5B6770", "shadow": "rgba(23,33,43,0)",
              "btn-text": "#FFFFFF", "hatch": "rgba(184,50,42,.16)"},
    "dark": {"bg": "#11171C", "bg2": "#11171C", "panel": "#182027", "panel2": "#1D262E",
             "line": "#2A353F", "line-strong": "#3A4753", "accent": "#4DB6AC", "accent-soft": "rgba(77,182,172,.12)",
             "accent-line": "rgba(77,182,172,.40)", "rail": "#0B1014", "rail-2": "#131A20", "rail-text": "#8E9BA5",
             "rose": "#EF7A6E", "rose-soft": "rgba(239,122,110,.12)", "green": "#4DB6AC", "amber": "#DDA752",
             "amber-soft": "rgba(221,167,82,.12)", "text": "#E3E8E6", "muted": "#94A1AA", "shadow": "rgba(0,0,0,0)",
             "btn-text": "#0B1014", "hatch": "rgba(239,122,110,.22)"},
}
THEME_VARS = ":root { " + " ".join(f"--{k}: {v};" for k, v in PALETTES[THEME_MODE].items()) + " }\n" + "\n".join(
    f':root[data-fo-theme="{m}"] {{ ' + " ".join(f"--{k}: {v};" for k, v in pal.items()) + " }"
    for m, pal in PALETTES.items())

APP_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Sans+Condensed:wght@500;600;700&display=swap');
__VARS__
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select, [data-testid="stWidgetLabel"] p {
    font-family: 'IBM Plex Sans', system-ui, sans-serif; font-variant-numeric: tabular-nums; }
.stApp { background: var(--bg); }
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer, header[data-testid="stHeader"] { display: none !important; }
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { display: none !important; }
.block-container { padding: 2rem 2.5rem 3rem calc(232px + 2.5rem) !important; max-width: 1500px; }
h1, h2, h3, h4 { color: var(--text); font-family: 'IBM Plex Sans', sans-serif; letter-spacing: -0.01em; }
h3 { font-size: 1.08rem !important; font-weight: 600 !important; margin-top: .6rem; }
h4 { font-size: .98rem !important; font-weight: 600 !important; }
a { color: var(--accent); }
:focus-visible { outline: 2px solid var(--accent) !important; outline-offset: 2px; }

/* Navigation rail: flush to the left edge, slate ink */
.st-key-topnav { position: fixed !important; left: 0; top: 0; bottom: 0; width: 232px !important; z-index: 1000;
                 background: var(--rail); padding: 20px 14px 0 14px; box-sizing: border-box; overflow: hidden;
                 border-right: 1px solid rgba(255,255,255,.06); }
.st-key-topnav [data-testid="stLayoutWrapper"] { flex: 1 1 auto; height: 100%; }
.st-key-topnav [data-testid="stHorizontalBlock"] { flex-direction: column; flex-wrap: nowrap; height: 100% !important;
                                                   gap: 0; align-items: stretch; }
.st-key-topnav [data-testid="stColumn"] { width: 100% !important; min-width: 0 !important; flex: 0 0 auto !important; }
.st-key-topnav [data-testid="stColumn"]:nth-child(1) { padding: 0 6px 18px 6px; border-bottom: 1px solid rgba(255,255,255,.08); }
.st-key-topnav [data-testid="stColumn"]:nth-child(2) { flex: 1 1 auto !important; padding-top: 8px; overflow-y: auto; }
.st-key-topnav [data-testid="stElementContainer"], .st-key-topnav .stRadio { width: 100% !important; }
.brand { display: flex; align-items: center; gap: 11px; }
.brand-logo { width: 34px; height: 34px; border-radius: 6px; display: flex; align-items: center; justify-content: center;
              background: var(--accent); color: #FFFFFF; flex-shrink: 0; }
.brand-logo svg { width: 20px; height: 20px; }
.brand-name { font-size: 1rem; font-weight: 700; color: #FFFFFF; line-height: 1.15; }
.brand-sub { font-size: .74rem; color: var(--rail-text); }
.st-key-topnav div[role="radiogroup"] { flex-direction: column; align-items: stretch; gap: 2px; margin-top: 0; width: 100%; }
.st-key-topnav div[role="radiogroup"] > :nth-child(1)::before,
.st-key-topnav div[role="radiogroup"] > :nth-child(3)::before { display: block; padding: 16px 10px 6px; font-size: .74rem;
    font-weight: 500; color: #6F7D88; }
.st-key-topnav div[role="radiogroup"] > :nth-child(1)::before { content: "Operations"; }
.st-key-topnav div[role="radiogroup"] > :nth-child(3)::before { content: "Models"; }
.st-key-topnav label[data-testid="stRadioOption"] { position: relative; width: 100% !important; height: 40px; margin: 0;
    padding: 0 10px !important; border-radius: 4px; display: flex; align-items: center; justify-content: flex-start;
    box-sizing: border-box; }
.st-key-topnav label[data-testid="stRadioOption"] > div > div:first-child:not([data-testid]) { display: none; }
.st-key-topnav label[data-testid="stRadioOption"]:hover { background: rgba(255,255,255,.05); }
.st-key-topnav label[data-testid="stRadioOption"] p { display: flex; flex-direction: row; align-items: center; gap: 11px;
    font-size: .9rem; font-weight: 500; color: var(--rail-text); text-align: left; white-space: nowrap; }
.st-key-topnav label[data-testid="stRadioOption"] p span { font-size: 1.2rem !important; }
.st-key-topnav label[data-testid="stRadioOption"]:hover p { color: #FFFFFF; }
.st-key-topnav label[data-testid="stRadioOption"][data-selected="true"] { background: rgba(255,255,255,.08); }
.st-key-topnav label[data-testid="stRadioOption"][data-selected="true"] p { color: #FFFFFF !important; font-weight: 600; }
.st-key-topnav label[data-testid="stRadioOption"][data-selected="true"]::before { content: ""; position: absolute;
    left: -14px; top: 8px; bottom: 8px; width: 3px; background: #4DB6AC; }
.st-key-topnav [data-testid="stColumn"]:nth-child(3) { margin: auto -14px 0 -14px !important; width: calc(100% + 28px) !important;
    flex: 0 0 auto !important; border-top: 1px solid rgba(255,255,255,.08); padding: 14px; }
.st-key-topnav [data-testid="stColumn"]:nth-child(3)::before { content: "Decision support only. Analysts make the final call.";
    display: block; margin: 0 2px 12px; font-size: .76rem; line-height: 1.45; color: var(--rail-text); }
.st-key-topnav iframe { display: block; width: 100% !important; height: 40px !important; }

/* Page header: title, one-line purpose, plain facts */
.hero { margin: 0 0 22px 0; padding: 0 0 18px 0; border-bottom: 1px solid var(--line); }
.hero h1 { color: var(--text) !important; font-size: 2rem; font-weight: 600; line-height: 1.15; margin: 0 0 6px 0; padding: 0; }
.hero p { color: var(--muted); margin: 0 0 12px 0; font-size: .98rem; max-width: 70ch; }
.facts { display: flex; flex-wrap: wrap; gap: 0; font-size: .85rem; color: var(--muted); }
.facts span { padding: 0 14px; border-left: 1px solid var(--line-strong); line-height: 1.2; }
.facts span:first-child { padding-left: 0; border-left: 0; }
.facts span.warn { color: var(--rose); font-weight: 600; }
.facts span.ok { color: var(--accent); font-weight: 600; }
.facts span.key { color: var(--text); font-weight: 500; }

/* Settings bar */
.st-key-toolbar { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 14px 18px 4px 18px;
                  margin-bottom: 22px; }
.toolbar-title { font-size: .84rem; font-weight: 500; color: var(--muted); margin-bottom: 2px; }

/* Today's decision: the capacity cut line */
.decision { margin: 0 0 14px 0; padding: 22px 24px 20px 24px; background: var(--panel); border: 1px solid var(--line);
            border-left: 4px solid var(--accent); border-radius: 8px; color: var(--text); }
.decision.over { border-left-color: var(--rose); }
.decision h2 { margin: 0 0 4px 0; padding: 0; font-size: 1.55rem; font-weight: 600; line-height: 1.2; color: var(--text) !important; }
.decision .advice { margin: 0 0 18px 0; font-size: .95rem; color: var(--muted); }
.cut { position: relative; display: flex; height: 30px; border-radius: 3px; overflow: visible; margin: 30px 0 44px 0; }
.cut .in { background: var(--accent); border-radius: 3px 0 0 3px; }
.cut .out { flex: 1; border-radius: 0 3px 3px 0; border: 1px solid var(--rose);
            background: repeating-linear-gradient(135deg, var(--hatch) 0 6px, transparent 6px 12px); }
.cut .in.full { border-radius: 3px; }
.cut .mark { position: absolute; top: -9px; bottom: -9px; width: 2px; background: var(--text); }
.cut .mark b { position: absolute; top: -20px; left: 50%; transform: translateX(-50%); white-space: nowrap; font-size: .78rem;
               font-weight: 600; color: var(--text); }
.cut .lab { position: absolute; top: 40px; font-size: .8rem; white-space: nowrap; }
.cut .lab.l { left: 0; color: var(--accent); font-weight: 600; }
.cut .lab.r { right: 0; color: var(--rose); font-weight: 600; }
.stats { display: flex; flex-wrap: wrap; gap: 14px 0; border-top: 1px solid var(--line); padding-top: 14px; }
.stat { padding: 0 26px; border-left: 1px solid var(--line); }
.stat:first-child { padding-left: 0; border-left: 0; }
.stat .lab { font-size: .8rem; color: var(--muted); }
.stat .val { font-family: 'IBM Plex Sans Condensed', sans-serif; font-size: 1.6rem; font-weight: 600; color: var(--text); line-height: 1.2; }
.stat .val.est { color: var(--amber); }
.stat .note { font-size: .74rem; color: var(--amber); }

/* Carry-over line */
.carry { margin: 4px 0 16px 0; padding: 10px 14px; border: 1px solid var(--line); border-left: 3px solid var(--amber);
         border-radius: 6px; background: var(--panel); font-size: .92rem; color: var(--text); }
.carry b { font-weight: 600; }

/* "Review these first" rows */
.first-row { font-size: .92rem; color: var(--text); line-height: 1.4; }
.first-row .muted { color: var(--muted); font-size: .82rem; }
.first-row .risk { color: var(--rose); font-weight: 600; }
.first-row .exp { color: var(--text); font-weight: 600; }
.rank { font-family: 'IBM Plex Sans Condensed', sans-serif; font-weight: 700; color: var(--accent); margin-right: 6px; }

/* Footer */
.site-footer { margin-top: 48px; padding: 18px 0 6px 0; border-top: 1px solid var(--line); display: flex;
               justify-content: space-between; gap: 16px; flex-wrap: wrap; font-size: .8rem; color: var(--muted); }
.site-footer b { color: var(--text); font-weight: 600; }

/* Metrics, tables, charts: flat panels with hairline borders */
[data-testid="stMetric"] { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 14px 16px; }
[data-testid="stMetricLabel"] p { font-size: .82rem !important; color: var(--muted) !important; font-weight: 500; }
[data-testid="stMetricValue"], [data-testid="stMetricValue"] * { font-family: 'IBM Plex Sans Condensed', 'IBM Plex Sans', sans-serif !important; }
[data-testid="stMetricValue"] { font-size: 1.7rem !important;
                                font-weight: 600; color: var(--text); }
[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 8px; }
[data-testid="stDataFrame"], [data-testid="stTable"] { border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
[data-testid="stExpander"] details { border-radius: 8px; border: 1px solid var(--line); background: var(--panel); }
[data-testid="stAlert"] { border-radius: 6px; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) { background: var(--panel) !important;
    border: 1px solid var(--line); border-left: 3px solid var(--accent); }
[data-testid="stAlertContentInfo"], [data-testid="stAlertContentInfo"] p { color: var(--text) !important; }
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"] { background: transparent; }
[data-testid="stCaptionContainer"] { color: var(--muted); }

/* Tabs: underline */
.stTabs [role="tablist"] { gap: 22px; border-bottom: 1px solid var(--line); margin-bottom: 14px; overflow-x: auto; }
.stTabs [data-testid="stTab"] { height: 40px; padding: 0 2px; background: transparent; }
.stTabs [data-testid="stTab"] p { font-size: .92rem; font-weight: 500; color: var(--muted); margin: 0; }
.stTabs [data-testid="stTab"]:hover p { color: var(--text); }
.stTabs [data-testid="stTab"][aria-selected="true"] p { color: var(--text) !important; font-weight: 600; }

/* Buttons */
.stButton > button, .stFormSubmitButton > button { border-radius: 4px; font-weight: 600; }
button[kind="primary"], [data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
    color: var(--btn-text) !important; background: var(--accent) !important; border-color: var(--accent) !important; }

@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }

/* Phones and tablets: the rail becomes a bottom tab bar */
@media (max-width: 900px) {
  .block-container { padding: 1rem 1rem 110px 1rem !important; }
  .st-key-topnav { top: auto; left: 0; right: 0; bottom: 0; width: auto !important; height: 72px; padding: 6px 8px;
                   border-right: 0; border-top: 1px solid rgba(255,255,255,.08); overflow: visible; }
  .st-key-topnav [data-testid="stLayoutWrapper"] { height: auto; }
  .st-key-topnav [data-testid="stHorizontalBlock"] { flex-direction: row; height: 60px !important; align-items: center; gap: 4px; }
  .st-key-topnav [data-testid="stColumn"]:nth-child(1),
  .st-key-topnav [data-testid="stColumn"]:nth-child(3)::before { display: none; }
  .st-key-topnav [data-testid="stColumn"]:nth-child(2) { flex: 1 1 auto !important; width: auto !important; padding-top: 0;
                                                         overflow: visible; }
  .st-key-topnav div[role="radiogroup"] { flex-direction: row; gap: 2px; }
  .st-key-topnav div[role="radiogroup"] > :nth-child(1)::before,
  .st-key-topnav div[role="radiogroup"] > :nth-child(3)::before,
  .st-key-topnav label[data-testid="stRadioOption"][data-selected="true"]::before { display: none; }
  .st-key-topnav label[data-testid="stRadioOption"] { flex: 1 1 0; min-width: 0; height: 54px; padding: 0 2px !important;
                                                      justify-content: center; }
  .st-key-topnav label[data-testid="stRadioOption"] p { flex-direction: column !important; gap: 2px !important; font-size: .62rem !important; }
  .st-key-topnav [data-testid="stColumn"]:nth-child(3) { margin: 0 !important; width: 84px !important; flex: 0 0 84px !important;
                                                         border-top: 0; padding: 0; }
  .st-key-topnav iframe { width: 84px !important; height: 44px !important; }
  .hero h1 { font-size: 1.5rem; }
  .decision { padding: 16px; }
  .decision h2 { font-size: 1.25rem; }
  .stats { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .stat, .stat:first-child { padding: 0; border-left: 0; }
  [data-testid="stMetricValue"] { font-size: 1.35rem !important; }
  .site-footer { flex-direction: column; }
}
</style>
""".replace("__VARS__", THEME_VARS)
st.markdown(APP_CSS, unsafe_allow_html=True)

PAGE_ICONS = {
    "Alert queue": ":material/inbox:",
    "Alert investigation": ":material/manage_search:",
    "Fraud risk model": ":material/psychology:",
    "Alert volume forecast": ":material/insights:",
    "Ask FraudOps": ":material/forum:",
}
SHIELD_SVG = ('<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
              'stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l7 3v6c0 4.5-3 7.7-7 9-4-1.3-7-4.5-7-9V6z"/>'
              '<circle cx="12" cy="11" r="2.2"/><path d="M12 13.2V16"/></svg>')

RADAR_SVG = """<svg class="radar" width="140" height="140" viewBox="0 0 140 140" aria-hidden="true">
<circle cx="70" cy="70" r="66" fill="currentColor" fill-opacity=".05" stroke="currentColor" stroke-opacity=".25"/>
<circle cx="70" cy="70" r="44" fill="none" stroke="currentColor" stroke-opacity=".18"/>
<circle cx="70" cy="70" r="22" fill="none" stroke="currentColor" stroke-opacity=".18"/>
<path class="sweep" d="M70 70 L70 4 A66 66 0 0 1 127 37 Z" fill="currentColor" fill-opacity=".16"/>
<circle class="blip" cx="98" cy="44" r="4" fill="currentColor"/>
<circle class="blip" cx="46" cy="96" r="3" style="fill:var(--green);animation-delay:.8s"/>
<circle class="blip" cx="104" cy="92" r="3.5" style="fill:var(--rose);animation-delay:1.4s"/>
<circle cx="70" cy="70" r="3" fill="currentColor"/></svg>"""

PAGE_ART = {
    "network": """<svg width="170" height="110" viewBox="0 0 170 110" aria-hidden="true">
<path d="M8 80 C30 70 38 30 58 42 S88 90 108 60 S140 20 162 34" fill="none" stroke="#4C6FFF" stroke-width="2.4"/>
<path d="M8 90 C28 86 40 60 62 66 S92 40 112 50 S144 78 162 62" fill="none" stroke="#5CD6A0" stroke-width="2.4"/>
<path d="M8 60 C26 64 44 84 64 74 S96 24 118 30 S146 50 162 46" fill="none" style="stroke:var(--rose)" stroke-width="2.4"/>
<circle cx="108" cy="60" r="5" fill="#FFFFFF" stroke="#4C6FFF" stroke-width="2.4"/></svg>""",
    "bars": """<svg width="170" height="110" viewBox="0 0 170 110" aria-hidden="true">
<path d="M10 98H160" stroke="currentColor" stroke-opacity=".2"/>
<g><rect x="16" y="62" width="16" height="36" rx="5" fill="#C7D2FE"/><rect x="40" y="48" width="16" height="50" rx="5" fill="#A5B4FC"/>
<rect x="64" y="70" width="16" height="28" rx="5" fill="#C7D2FE"/><rect x="88" y="36" width="16" height="62" rx="5" fill="#818CF8"/>
<rect x="112" y="18" width="16" height="80" rx="5" fill="currentColor"/>
<rect x="136" y="44" width="16" height="54" rx="5" fill="none" stroke="currentColor" stroke-dasharray="3 3"/></g>
<path d="M8 56H162" style="stroke:var(--rose)" stroke-dasharray="5 4" stroke-width="1.6"/>
<text x="10" y="51" style="fill:var(--rose)" font-size="9" font-weight="700" font-family="Plus Jakarta Sans">capacity</text></svg>""",
}


def gauge_svg(value, label, color="var(--accent)"):
    """Animated ring gauge for a 0-1 value."""
    v = max(0.0, min(1.0, float(value)))
    full = 2 * 3.14159 * 46
    return (f'<div class="gauge-wrap"><svg width="120" height="120" viewBox="0 0 120 120" aria-hidden="true">'
            f'<circle cx="60" cy="60" r="46" fill="none" stroke="currentColor" stroke-opacity=".12" stroke-width="11"/>'
            f'<circle class="gauge-arc" cx="60" cy="60" r="46" fill="none" stroke-width="11" '
            f'stroke-linecap="round" transform="rotate(-90 60 60)" stroke-dasharray="{full:.1f}" '
            f'style="stroke:{color};--full:{full:.1f};--target:{full * (1 - v):.1f};stroke-dashoffset:{full * (1 - v):.1f}"/>'
            f'<text x="60" y="67" text-anchor="middle" font-size="23" font-weight="800" style="fill:var(--text)" '
            f'font-family="Plus Jakarta Sans, sans-serif">{v * 100:.0f}%</text></svg>'
            f'<div class="gauge-label">{html.escape(label)}</div></div>')


def theme_switch_html(mode):
    """Light/Dark switch at the foot of the side panel. Switches Streamlit's theme in place - no page reload."""
    sun = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">'
           '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2'
           'M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>')
    moon = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">'
            '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>')
    return """<html><head><style>
html,body{margin:0;height:100%;background:transparent;font-family:'IBM Plex Sans',system-ui,sans-serif}
.sw{display:flex;gap:2px;height:100%;padding:3px;box-sizing:border-box;border-radius:5px;border:1px solid rgba(255,255,255,.12)}
button{flex:1;border:0;border-radius:3px;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:6px;
font:500 13px/1 inherit;background:transparent;color:#A9B6BF}
button:hover{color:#FFFFFF}
button[aria-pressed=true]{background:rgba(255,255,255,.12);color:#FFFFFF}\nbutton:focus-visible{outline:2px solid #4DB6AC}
@media (max-width:140px){button span{display:none}}
</style></head><body><div class="sw" role="group" aria-label="Colour theme">
<button data-t="Light" aria-pressed="__L__" title="Light mode">__SUN__<span>Light</span></button>
<button data-t="Dark" aria-pressed="__D__" title="Dark mode">__MOON__<span>Dark</span></button></div>
<script>
var P = window.parent;
function mark(t){ document.querySelectorAll('button').forEach(function(b){ b.setAttribute('aria-pressed', String(b.dataset.t === t)); }); }
function themeHook(){
  try {
    var el = P.document.querySelector('[data-testid="stApp"]') || P.document.querySelector('.stApp');
    var k = Object.keys(el).find(function(x){ return x.indexOf('__reactFiber$') === 0; });
    var f = el[k], n = 0;
    while (f && n < 600) {
      var v = f.memoizedProps && f.memoizedProps.value;
      if (v && typeof v === 'object' && typeof v.setTheme === 'function' && Array.isArray(v.availableThemes)) return v;
      f = f.return; n++;
    }
  } catch (e) {}
  return null;
}
function setTheme(t){
  mark(t);
  try { P.document.documentElement.setAttribute('data-fo-theme', t.toLowerCase()); } catch (e) {}
  var h = themeHook();
  var th = h && h.availableThemes.find(function(x){ return x.name === t || x.name.endsWith(' ' + t); });
  if (th) { h.setTheme(th); return; }
  try { P.localStorage.setItem('stActiveTheme-' + P.location.pathname + '-v2', JSON.stringify(t)); P.location.reload(); } catch (e) {}
}
document.querySelectorAll('button').forEach(function(b){ b.onclick = function(){ setTheme(b.dataset.t); }; });
try { var cur = P.document.documentElement.getAttribute('data-fo-theme'); if (cur) mark(cur === 'dark' ? 'Dark' : 'Light'); } catch (e) {}
</script></body></html>""".replace("__SUN__", sun).replace("__MOON__", moon) \
        .replace("__L__", str(mode == "light").lower()).replace("__D__", str(mode == "dark").lower())

def ticker_html(rows):
    """Scrolling strip of the highest-priority alerts (pauses on hover)."""
    items = "".join(
        f'<span><b>#{int(r["rank"])}</b> TXN {int(r["transaction_id"])} · ${r["transaction_amt"]:,.2f}'
        + (f' · <span class="hot">{r["fraud_prob"] * 100:.1f}% risk</span>' if "fraud_prob" in r else "")
        + f' · {html.escape(str(r["reasons"]))}</span>' for _, r in rows.iterrows())
    return (f'<div class="ticker"><div class="ticker-tag"><span class="live-dot"></span>PRIORITY</div>'
            f'<div class="ticker-window"><div class="ticker-track">{items}{items}</div></div></div>')


def page_header(eyebrow, title, subtitle, chips=(), art=None):
    """Page header card: eyebrow, title, purpose, status chips and an illustration or gauge."""
    target = globals().get("HERO", st)
    facts = [(eyebrow, "key")] + [(text, kind) for text, kind in chips]
    fact_html = "".join(f'<span class="{kind}">{html.escape(text)}</span>' for text, kind in facts)
    target.markdown(
        f'<div class="hero"><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p>'
        f'<div class="facts">{fact_html}</div></div>', unsafe_allow_html=True)

# ============================================================
# 1. SETTINGS
# ============================================================
PAGES = ["Alert queue", "Alert investigation", "Fraud risk model", "Alert volume forecast", "Ask FraudOps"]
NAV_LABELS = {"Alert queue": "Queue", "Alert investigation": "Investigate",
              "Fraud risk model": "Fraud model", "Alert volume forecast": "Volume", "Ask FraudOps": "Assistant"}
BASE_POLICIES = {
    "P2 · Rule risk score": "P2",
    "P1 · Largest amount": "P1",
    "P0 · Random baseline": "P0",
}
MODEL_POLICIES = {
    "P4 · Expected exposure": "P4",
    "P3 · Fraud probability": "P3",
}
ACTIONS = {
    "ASSIGN_REVIEW": "Assigned for review",
    "CONFIRM_FRAUD": "Confirmed fraud",
    "CLEAR_LEGITIMATE": "Cleared as legitimate",
    "ESCALATE": "Escalated",
    "DEFER": "Deferred",
}
DISPOSITIONS = ["CONFIRM_FRAUD", "CLEAR_LEGITIMATE"]
REASONS = ["High 24h velocity", "Amount spike", "Rapid repeat", "New customer", "Large amount", "New device"]
RULE_FLAGS = {"R1": "r1_velocity", "R2": "r2_amount_spike", "R3": "r3_rapid_repeat",
              "R4": "r4_new_customer", "R5": "r5_large_amount", "R6": "r6_new_device"}
RULE_NAMES = {"r1": "High 24h velocity", "r2": "Amount spike", "r3": "Rapid repeat",
              "r4": "New customer", "r5": "Large amount", "r6": "New device"}
SOURCE_COLS = SOURCE_COLUMNS_ALL
TEXT_COLS = {"product_cd", "card6", "card4", "p_emaildomain"}
EVAL_PATH = os.path.join(ROOT, "reports", "week11", "evaluation_results.json")
RAISES, LOWERS = "#C2453B", "#2E8C84"
CHART = {"accent": PALETTES[THEME_MODE]["accent"], "red": PALETTES[THEME_MODE]["rose"], "ink": PALETTES[THEME_MODE]["text"],
         # P0 random, P1 largest amount, P2 rule score, P3 model probability, P4 expected exposure (the selected policy)
         "policies": ["#C3CAC4", "#8A969E", "#B08D57", "#5C7A99", PALETTES[THEME_MODE]["accent"]]}
NOT_CAUSAL = ("These are associations the model learned from historical data. They show what the model "
              "relies on, not what causes fraud.")


# ============================================================
# 2. DATABASE AND MODELS
# ============================================================
@st.cache_resource
def get_engine():
    """Connect to PostgreSQL and make sure the decision-log table exists."""
    def setting(key, default=""):
        try:
            if key in st.secrets:  # Streamlit Cloud: values from the app's Secrets
                return str(st.secrets[key])
        except Exception:  # no secrets file when running locally
            pass
        return os.environ.get(key, default)

    url = URL.create("postgresql+psycopg2", username=setting("PGUSER", "fraud_app"),
                     password=setting("PGPASSWORD") or None, host=setting("PGHOST", "localhost"),
                     database=setting("PGDATABASE", "fraud_risk_db"))
    engine = create_engine(url, pool_pre_ping=True,
                           connect_args={"sslmode": setting("PGSSLMODE", "prefer")})
    with open(os.path.join(ROOT, "sql", "ops", "create_decision_log.sql")) as f:
        ddl = f.read()
    with engine.begin() as conn:
        conn.exec_driver_sql(ddl)
    return engine


@st.cache_resource
def load_models():
    out = {}
    for key, name in [("fraud", "fraud_model.joblib"), ("volume", "alert_volume_model.joblib")]:
        path = os.path.join(MODEL_DIR, name)
        out[key] = joblib.load(path) if os.path.exists(path) else None
    return out


@st.cache_data
def query(sql, params=None):
    """Cached read for data that does not change while the app runs."""
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})


def query_live(sql, params=None):
    """Uncached read for the decision log, which changes as decisions are recorded."""
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})


def record_decision(row, day, policy, capacity, action, analyst, note):
    with get_engine().begin() as conn:
        conn.execute(
            text("""
                INSERT INTO ops_decision_log
                    (transaction_id, sim_day, policy_code, queue_rank, capacity, action, analyst_name, note)
                VALUES (:tid, :day, :policy, :rank, :cap, :action, :analyst, :note)
            """),
            {"tid": int(row["transaction_id"]), "day": int(day), "policy": policy,
             "rank": int(row["rank"]), "cap": int(capacity), "action": action,
             "analyst": analyst.strip(), "note": note.strip() or None},
        )


# ============================================================
# 3. DATA LOADERS
# ============================================================
def load_days():
    return query("SELECT sim_day, COUNT(*) AS n FROM alert_queue GROUP BY sim_day ORDER BY sim_day")


def load_day(day):
    src = ", ".join(f"t.{c}" + ("::float8" if c not in TEXT_COLS else "") + f" AS {c}" for c in SOURCE_COLS)
    return query(
        f"""
        SELECT a.transaction_id, a.customer_id, a.device_id, a.transaction_dt,
               a.transaction_amt::float8            AS transaction_amt,
               a.hours_since_previous_txn::float8   AS hours_since_previous_txn,
               a.txn_count_24h,
               a.customer_avg_amt_30d::float8       AS customer_avg_amt_30d,
               a.customer_amount_zscore::float8     AS customer_amount_zscore,
               f.customer_std_amt_30d::float8       AS customer_std_amt_30d,
               f.prior_txn_count, f.cold_start_flag,
               a.risk_score, a.reasons,
               a.r1_velocity, a.r2_amount_spike, a.r3_rapid_repeat,
               a.r4_new_customer, a.r5_large_amount, a.r6_new_device,
               {src}
        FROM alert_queue a
        JOIN transaction_features f USING (transaction_id)
        JOIN transaction t USING (transaction_id)
        WHERE a.sim_day = :day
        ORDER BY a.transaction_id
        """,
        {"day": int(day)},
    )


def load_rules():
    return query(
        "SELECT rule_code, rule_name, rule_text, ROUND(threshold, 4)::float8 AS threshold, basis "
        "FROM alert_rule_config ORDER BY rule_code"
    )


def load_history(customer_id, dt):
    """Customer's transactions in the 30 days up to and including this one (point-in-time)."""
    return query(
        """
        SELECT transaction_id, transaction_dt, transaction_amt::float8 AS transaction_amt, device_id
        FROM transaction_features
        WHERE customer_id = :c AND transaction_dt <= :dt AND transaction_dt >= :dt - 2592000
        ORDER BY transaction_dt
        """,
        {"c": customer_id, "dt": int(dt)},
    )


def daily_stats():
    return query(
        """
        SELECT sim_day, COUNT(*) AS alerts,
               SUM(r1_velocity::int)     AS r1, SUM(r2_amount_spike::int) AS r2,
               SUM(r3_rapid_repeat::int) AS r3, SUM(r4_new_customer::int) AS r4,
               SUM(r5_large_amount::int) AS r5, SUM(r6_new_device::int)   AS r6
        FROM alert_queue GROUP BY sim_day ORDER BY sim_day
        """
    )


def score_distribution(day):
    return query(
        """
        SELECT risk_score, COUNT(*) FILTER (WHERE sim_day = :day) AS today, COUNT(*) AS all_days
        FROM alert_queue GROUP BY risk_score ORDER BY risk_score
        """,
        {"day": int(day)},
    )


def latest_status(day):
    return query_live(
        """
        SELECT DISTINCT ON (transaction_id) transaction_id, action AS last_action, analyst_name, decided_at
        FROM ops_decision_log WHERE sim_day = :day
        ORDER BY transaction_id, decided_at DESC
        """,
        {"day": int(day)},
    )


def decision_history(tid):
    return query_live(
        """
        SELECT decided_at, action, analyst_name, policy_code, queue_rank, note
        FROM ops_decision_log WHERE transaction_id = :tid ORDER BY decided_at DESC
        """,
        {"tid": int(tid)},
    )


def team_metrics():
    log = query_live(
        "SELECT decision_id, transaction_id, sim_day, action, analyst_name, decided_at "
        "FROM ops_decision_log ORDER BY decided_at"
    )
    handled = query_live(
        """
        WITH a AS (
            SELECT transaction_id, MIN(decided_at) AS assigned_at
            FROM ops_decision_log WHERE action = 'ASSIGN_REVIEW' GROUP BY transaction_id
        ),
        d AS (
            SELECT DISTINCT ON (l.transaction_id) l.transaction_id, l.analyst_name, l.action, l.decided_at
            FROM ops_decision_log l JOIN a USING (transaction_id)
            WHERE l.action IN ('CONFIRM_FRAUD', 'CLEAR_LEGITIMATE') AND l.decided_at >= a.assigned_at
            ORDER BY l.transaction_id, l.decided_at
        )
        SELECT d.transaction_id, d.analyst_name, d.action,
               (EXTRACT(EPOCH FROM d.decided_at - a.assigned_at) / 60.0)::float8 AS handle_minutes
        FROM d JOIN a USING (transaction_id)
        """
    )
    return log, handled


# ============================================================
# 4. MODEL FUNCTIONS
# ============================================================
def fraud_scores(df, fm):
    """Probability, 90% range (bootstrap refits) and contributions for each row."""
    X, _ = fraud_design(df, fm["fill"], fm.get("feature_set", "week10"))
    Z = (X - fm["scaler_mean"]) / fm["scaler_sd"]
    logit = fm["intercept"] + Z @ fm["coef"]
    boot = fm["boot_intercept"][None, :] + Z @ fm["boot_coef"].T
    base, contrib = linear_contributions(Z, fm["coef"], fm["intercept"], fm["train_mean"])
    return {"p": sigmoid(logit), "lo": sigmoid(np.percentile(boot, 5, axis=1)),
            "hi": sigmoid(np.percentile(boot, 95, axis=1)), "base": base, "contrib": contrib}


def count_dist(mu, phi):
    """Predictive distribution for a daily count (negative binomial when overdispersed)."""
    if phi <= 1.0001:
        return poisson(mu)
    r = mu / (phi - 1.0)
    return nbinom(r, r / (r + mu))


def volume_forecast(vm, inp, day, capacity):
    """Forecast for `day` from the inputs known the evening before (dict with lag1, lag7_mean, lag2, lag7)."""
    X = volume_design([inp["lag1"]], [inp["lag7_mean"]], [day], [inp.get("lag2", np.nan)],
                      [inp.get("lag7", np.nan)], feature_set=vm.get("feature_set", "week10"))
    base, contrib = linear_contributions(X, vm["coef"], vm["intercept"], vm["train_mean"])
    mu = float(np.exp(vm["intercept"] + X[0] @ vm["coef"]))
    dist = count_dist(mu, vm["phi"])
    q = (1 - vm["interval"]) / 2
    k = np.arange(capacity + 1, int(dist.ppf(0.9999)) + 2)
    return {"mu": mu, "lo": float(dist.ppf(q)), "hi": float(dist.ppf(1 - q)),
            "p_over": float(1 - dist.cdf(capacity)),
            "exp_over": float(np.sum((k - capacity) * dist.pmf(k))),
            "base": base, "contrib": contrib[0]}


@st.cache_data
def load_evaluation():
    """Week 11 evaluation results written by src/modeling/evaluate_week11.py (if it has been run)."""
    if os.path.exists(EVAL_PATH):
        with open(EVAL_PATH) as f:
            return json.load(f)
    return None


def similar_case_rate(metrics, p):
    """Observed fraud rate on test days among transactions scored at a similar level (calibration tenth)."""
    cal = pd.DataFrame(metrics.get("calibration", []))
    if cal.empty:
        return None
    row = cal.iloc[(cal["mean_predicted"] - p).abs().argmin()]
    return float(row["observed_rate"]), int(row["n"])


def out_of_range(value, rng, label, fmt_):
    if rng is None or pd.isna(value):
        return None
    if value < rng["p01"] or value > rng["p99"]:
        return (f"{label} ({fmt_.format(value)}) is outside the range the model saw in 98% of training cases "
                f"({fmt_.format(rng['p01'])}–{fmt_.format(rng['p99'])}). Treat the prediction as an extrapolation.")
    return None


def check_fraud_inputs(inp, ranges, baseline=None):
    """Hard constraints (block the scenario) and plausibility warnings (allow, but flag)."""
    errors, warnings = [], []
    new, amt, cnt, hrs, avg, prior = (inp["new_customer"], inp["amount"], inp["count_24h"], inp["hours_prev"],
                                      inp["avg_30d"], inp["prior"])
    if amt <= 0:
        errors.append("Amount must be greater than $0.")
    if new:
        if prior > 0 or avg > 0 or cnt > 0:
            errors.append("A new customer has no history. Set prior transactions, 30-day average and transactions "
                          "in prior 24h to 0, or untick 'New customer'.")
    else:
        if prior < 1:
            errors.append("An existing customer needs at least 1 prior transaction (or tick 'New customer').")
        if hrs <= 0:
            errors.append("Hours since the previous transaction must be greater than 0.")
        if cnt > prior:
            errors.append("Transactions in the prior 24h cannot exceed the customer's prior transaction count.")
        if cnt >= 1 and hrs > 24:
            errors.append("There were transactions in the prior 24h, so hours since the previous transaction must "
                          "be 24 or less.")
        if cnt == 0 and 0 < hrs <= 24:
            errors.append("The previous transaction was within 24 hours, so transactions in the prior 24h must be "
                          "at least 1.")
        if hrs <= 720 and avg <= 0:
            errors.append("The previous transaction was within 30 days, so the customer's 30-day average must be "
                          "above $0.")
        if hrs > 720 and avg > 0:
            errors.append("The previous transaction was more than 30 days ago, so there is no 30-day average; "
                          "set it to 0.")
    if ranges:
        for key, col, label, f_ in [("amount", "transaction_amt", "Amount", "${:,.2f}"),
                                    ("count_24h", "txn_count_24h", "Transactions in prior 24h", "{:.0f}"),
                                    ("hours_prev", "hours_since_previous_txn", "Hours since previous", "{:,.1f}"),
                                    ("avg_30d", "customer_avg_amt_30d", "Customer 30-day average", "${:,.2f}"),
                                    ("prior", "prior_txn_count", "Prior transactions", "{:,.0f}")]:
            if new and key != "amount":
                continue
            if key == "avg_30d" and inp[key] == 0:
                continue
            if baseline is not None and abs(float(inp[key]) - float(baseline.get(key, np.nan))) < 1e-6:
                continue  # unchanged from the recorded case: no scenario warning
            w = out_of_range(inp[key], ranges.get(col), label, f_)
            if w:
                warnings.append(w)
    z = inp.get("zscore")
    if z is not None and not pd.isna(z) and abs(z) > 10:
        warnings.append(f"The amount is {z:.0f} standard deviations from this customer's usual spend; the model "
                        f"caps this signal at 10, so larger differences do not raise the prediction further.")
    return errors, warnings


def check_volume_inputs(inp, capacity, ranges, uses_lags, baseline=None):
    errors, warnings = [], []
    for k, label in [("lag1", "Alerts yesterday"), ("lag7_mean", "7-day average"), ("lag2", "Alerts two days ago"),
                     ("lag7", "Alerts same weekday last week")]:
        if k in inp and inp[k] < 0:
            errors.append(f"{label} cannot be negative.")
    if capacity < 1:
        errors.append("Review capacity must be at least 1.")
    in_window = inp["lag1"] + (inp["lag2"] + inp["lag7"] if uses_lags else 0)
    if inp["lag7_mean"] * 7 + 1e-9 < in_window:
        errors.append("The 7-day average includes yesterday" + (", two days ago and the same weekday last week"
                                                                if uses_lags else "") +
                      f", so it must be at least {in_window / 7:.1f} (their total ÷ 7).")
    if ranges:
        for k, label in [("lag1", "Alerts yesterday"), ("lag7_mean", "7-day average"), ("lag2", "Alerts two days ago"),
                         ("lag7", "Alerts same weekday last week")]:
            if baseline is not None and abs(inp[k] - baseline.get(k, np.nan)) < 1e-6:
                continue  # unchanged from the actual history: no scenario warning
            if k in ranges and (uses_lags or k in ("lag1", "lag7_mean")):
                w = out_of_range(inp[k], ranges[k], label, "{:,.0f}")
                if w:
                    warnings.append(w)
    return errors, warnings


def volume_ranges_from_history(history):
    s = pd.Series(history).sort_index()
    cols = {"lag1": s.shift(1), "lag2": s.shift(2), "lag7": s.shift(7), "lag7_mean": s.shift(1).rolling(7).mean()}
    return {k: {"p01": float(v.quantile(0.01)), "p99": float(v.quantile(0.99))} for k, v in cols.items()}


def contribution_chart(labels, values, value_title):
    df = pd.DataFrame({"Predictor": labels, "Contribution": values})
    df["Direction"] = np.where(df["Contribution"] >= 0, "Raises prediction", "Lowers prediction")
    return (alt.Chart(df).mark_bar()
            .encode(x=alt.X("Contribution:Q", title=value_title),
                    y=alt.Y("Predictor:N", sort=alt.EncodingSortField("Contribution", op="sum", order="descending"),
                            title=None, axis=alt.Axis(labelLimit=340)),
                    color=alt.Color("Direction:N", scale=alt.Scale(domain=["Raises prediction", "Lowers prediction"],
                                                                   range=[RAISES, LOWERS]),
                                    legend=alt.Legend(orient="bottom", title=None)),
                    tooltip=["Predictor", alt.Tooltip("Contribution:Q", format=".3f")])
            .properties(height=max(160, 26 * len(df))))


# ============================================================
# 5. QUEUE LOGIC AND HELPERS
# ============================================================
def sim_time(dt):
    dt = int(dt)
    return f"Day {dt // 86400}  {(dt % 86400) // 3600:02d}:{(dt % 3600) // 60:02d}"


def rank_queue(df, policy, day):
    df = df.copy()
    if policy == "P0":
        df["priority"] = np.random.default_rng(1000 + int(day)).random(len(df))
    elif policy == "P1":
        df["priority"] = df["transaction_amt"]
    elif policy == "P3":
        df["priority"] = df["fraud_prob"]
    elif policy == "P4":
        df["priority"] = df["exposure"]
    else:
        df["priority"] = df["risk_score"] + df["transaction_amt"] / (df["transaction_amt"].max() + 1)
    df = df.sort_values("priority", ascending=False).reset_index(drop=True)
    df.insert(0, "rank", df.index + 1)
    return df


def policy_comparison(raw, day, k, policies):
    total = raw["transaction_amt"].sum()
    steps = sorted(set(np.linspace(1, len(raw), num=min(40, len(raw))).astype(int)))
    rows, curves = [], {}
    for label, code in policies.items():
        ranked = rank_queue(raw, code, day)
        top = ranked.head(k)
        row = {"Policy": label, "Alerts reviewed": len(top),
               "Amount reviewed": top["transaction_amt"].sum(),
               "Share of alert amount": top["transaction_amt"].sum() / total,
               "Avg rule score": top["risk_score"].mean()}
        if "exposure" in ranked:
            row["Model-estimated fraud $ reviewed"] = top["exposure"].sum()
        rows.append(row)
        cum = ranked["transaction_amt"].cumsum().to_numpy()
        curves[label] = [cum[s - 1] / total * 100 for s in steps]
    curve = pd.DataFrame(curves, index=steps)
    curve.index.name = "Capacity (alerts reviewed)"
    return pd.DataFrame(rows), curve


def go_to_detail(tid):
    st.session_state["page"] = "Alert investigation"
    st.session_state["detail_txn"] = int(tid)


def set_detail(tid):
    st.session_state["detail_txn"] = int(tid)


def fmt(value, pattern):
    return "n/a (no history)" if pd.isna(value) else pattern.format(value)


def pct(x):
    return f"{x * 100:.1f}%"


def scored_day(d):
    """One day's alerts with model scores (if the fraud model is available)."""
    df = load_day(d)
    if fm is not None and not df.empty:
        sc = fraud_scores(df, fm)
        df = df.assign(fraud_prob=sc["p"], exposure=sc["p"] * df["transaction_amt"])
    return df


def carry_over(prev_day, policy, capacity):
    """View only: yesterday's alerts ranked beyond capacity that were not closed or deferred."""
    q = rank_queue(scored_day(prev_day), policy, prev_day)
    left = q[q["rank"] > capacity]
    st_prev = latest_status(prev_day)
    handled = set(st_prev.loc[st_prev["last_action"].isin(CLOSING_ACTIONS), "transaction_id"].astype(int))
    left = left[~left["transaction_id"].astype(int).isin(handled)]
    return len(left), float(left["transaction_amt"].sum())


CLOSING_ACTIONS = ["CONFIRM_FRAUD", "CLEAR_LEGITIMATE", "DEFER"]  # an alert with one of these as latest action is done
SECOND_REVIEW_EXPOSURE = 250.0  # final decisions on alerts with expected loss at least this need two analysts


def assignments():
    """Latest assignee per alert (from 'Assigned for review' decisions)."""
    return query_live(
        """
        SELECT DISTINCT ON (transaction_id) transaction_id, analyst_name AS assignee
        FROM ops_decision_log WHERE action = 'ASSIGN_REVIEW'
        ORDER BY transaction_id, decided_at DESC
        """
    )


def record_many(rows, day, policy, capacity, action, analysts, notes):
    """Save one decision per row in a single transaction (bulk defer or auto-assign)."""
    with get_engine().begin() as conn:
        for (_, r), who, note in zip(rows.iterrows(), analysts, notes):
            conn.execute(
                text("""
                    INSERT INTO ops_decision_log
                        (transaction_id, sim_day, policy_code, queue_rank, capacity, action, analyst_name, note)
                    VALUES (:tid, :day, :policy, :rank, :cap, :action, :analyst, :note)
                """),
                {"tid": int(r["transaction_id"]), "day": int(day), "policy": policy, "rank": int(r["rank"]),
                 "cap": int(capacity), "action": action, "analyst": who, "note": note})


def connected_alerts(customer_id, dt):
    """This customer's alerts in the 30 days up to and including this one, with account and device."""
    return query(
        """
        SELECT a.transaction_id, a.sim_day, a.transaction_dt, a.transaction_amt::float8 AS transaction_amt,
               a.reasons, a.device_id, f.account_id
        FROM alert_queue a JOIN transaction_features f USING (transaction_id)
        WHERE a.customer_id = :c AND a.transaction_dt BETWEEN :dt - 2592000 AND :dt
        ORDER BY a.transaction_dt
        """,
        {"c": customer_id, "dt": int(dt)},
    )


def second_review(tid, exposure):
    """Two-person rule for high expected loss: None, or a status sentence."""
    if exposure is None or exposure < SECOND_REVIEW_EXPOSURE:
        return None
    log = decision_history(tid)
    final = log[log["action"].isin(DISPOSITIONS)]
    if final.empty:
        return ("needed", f"Expected loss is at least ${SECOND_REVIEW_EXPOSURE:,.0f}, so a final decision needs two "
                          "different analysts.")
    first = final.iloc[-1]
    agree = final[(final["action"] == first["action"]) & (final["analyst_name"] != first["analyst_name"])]
    if len(agree):
        return ("done", f"Second review complete: {ACTIONS[first['action']].lower()} by "
                        f"{first['analyst_name']} and {agree.iloc[0]['analyst_name']}.")
    return ("waiting", f"Awaiting second review: {first['analyst_name']} recorded "
                       f"'{ACTIONS[first['action']]}'. A different analyst must record the same decision.")


def closed_alerts():
    """Latest final decision (confirmed or cleared) per alert, with the rank it had when decided."""
    return query_live(
        """
        SELECT DISTINCT ON (transaction_id) transaction_id, sim_day, queue_rank, action
        FROM ops_decision_log WHERE action IN ('CONFIRM_FRAUD', 'CLEAR_LEGITIMATE')
        ORDER BY transaction_id, decided_at DESC
        """
    )


# ============================================================
# 6. AUTOMATIC WHAT-IF SUMMARIES
# ============================================================
def fraud_summary(changes, b, s, queue_info, capacity, metrics, warnings, caution):
    """Five-part summary of a fraud what-if comparison."""
    lead = ("No inputs were changed, so the scenario equals the baseline." if not changes else
            "Changed: " + "; ".join(f"{k} {a} → {c}" for k, a, c in changes) + ".")
    diff = (s["p"] - b["p"]) * 100
    direction = "no change" if abs(diff) < 0.05 else (f"{abs(diff):.1f} points higher" if diff > 0
                                                      else f"{abs(diff):.1f} points lower")
    pos_b, pos_s, displaced, cutoff = (queue_info["pos_base"], queue_info["pos_scen"], queue_info["displaced"],
                                       queue_info["cutoff"])
    if pos_s <= capacity and pos_b > capacity:
        trade = (f"The scenario moves this case inside today's capacity (rank #{pos_b} → #{pos_s}). Reviewing it "
                 f"would push out the alert now at rank #{capacity}, whose expected exposure is ${displaced:,.2f}.")
    elif pos_s > capacity and pos_b <= capacity:
        trade = (f"The scenario moves this case outside today's capacity (rank #{pos_b} → #{pos_s}), freeing a "
                 f"review slot for the next alert in the queue.")
    elif pos_s <= capacity:
        trade = (f"The case stays inside today's capacity (rank #{pos_b} → #{pos_s}); no other alert is displaced.")
    else:
        trade = (f"The case stays outside today's capacity (rank #{pos_b} → #{pos_s}). Reviewing it anyway means "
                 f"skipping an alert with expected exposure of at least ${cutoff:,.2f}.")
    pr = metrics["comparison"]["Logistic regression (selected)"]["pr_auc"]
    lines = [
        f"**Inputs.** {lead} IEEE-CIS source attributes were held at their recorded values.",
        f"**Comparison.** Fraud probability {pct(b['p'])} → {pct(s['p'])} ({direction}); 90% model range "
        f"{pct(s['lo'])}–{pct(s['hi'])}. Expected exposure ${b['exp']:,.2f} → ${s['exp']:,.2f}."
        + (f" Largest drivers of the change: {queue_info['moves']}." if queue_info["moves"] else ""),
        f"**Trade-off.** {trade}",
        "**Implication.** " + ("Under the expected-exposure policy this scenario would be reviewed today."
                               if pos_s <= capacity else
                               "Under the expected-exposure policy this scenario would wait or expire unless "
                               "capacity rises or the Lead overrides the ranking."),
        f"**Limitations.** A model-based scenario: it shows how the model's estimate responds, not what would happen "
        f"if the transaction or customer were different, and not proof of fraud or of cause. On later test days the "
        f"model reached PR-AUC {pr:.2f}, so many high-probability alerts are still legitimate. The range covers "
        f"uncertainty in the model's coefficients only."
        + (" " + " ".join(warnings) if warnings else "") + (f" {caution}" if caution else ""),
    ]
    return "\n\n".join(lines)


def volume_summary(changes, base, new, base_cap, new_cap, metrics, warnings, busy_bias):
    lead = ("No inputs were changed, so the scenario equals the baseline." if not changes else
            "Changed: " + "; ".join(f"{k} {a} → {c}" for k, a, c in changes) + ".")
    diff = new["mu"] - base["mu"]
    if new_cap != base_cap:
        saved = base["exp_over_newcap_base"] - new["exp_over"]
        per_slot = saved / (new_cap - base_cap) if new_cap != base_cap else 0
        trade = (f"Changing capacity from {base_cap} to {new_cap} reviews changes expected overflow from "
                 f"{base['exp_over_newcap_base']:.0f} to {new['exp_over']:.0f} alerts under the scenario inputs "
                 f"(about {abs(per_slot):.2f} fewer unreviewed alerts per extra review slot), at the cost of "
                 f"{abs(new_cap - base_cap)} {'more' if new_cap > base_cap else 'fewer'} reviews of analyst time.")
    else:
        trade = ("Capacity was unchanged; the comparison shows how the forecast responds to different alert "
                 "conditions, not to a staffing decision.")
    lines = [
        f"**Inputs.** {lead}",
        f"**Comparison.** Forecast {base['mu']:.0f} → {new['mu']:.0f} alerts ({diff:+.0f}); 90% range "
        f"{new['lo']:.0f}–{new['hi']:.0f}. Chance of overflow {pct(base['p_over'])} → {pct(new['p_over'])}; "
        f"expected alerts beyond capacity {base['exp_over']:.0f} → {new['exp_over']:.0f}.",
        f"**Trade-off.** {trade}",
        "**Implication.** "
        + ("Overflow is more likely than not: consider adding review capacity or deferring low-exposure alerts."
           if new["p_over"] > 0.5 else
           "Capacity is likely sufficient; the remaining risk is a busy day in the upper part of the range."),
        f"**Limitations.** A model-based scenario, not a guarantee. The forecast assumes the alerting rules and "
        f"transaction mix stay as they were in training. Its 90% range contained the actual count on "
        f"{metrics['interval_coverage_test']:.0%} of test days."
        + (f" On the busiest test days it under-forecast by about {busy_bias:.0f} alerts on average, so plan for "
           f"the upper part of the range." if busy_bias and busy_bias > 1 else "")
        + " Changing yesterday's count shows how the model responds; it does not cause tomorrow's volume."
        + (" " + " ".join(warnings) if warnings else ""),
    ]
    return "\n\n".join(lines)


# ============================================================
# 7. TOP NAVIGATION AND SETTINGS TOOLBAR
# ============================================================
models = load_models()
fm, vm = models["fraud"], models["volume"]
policies = {**(MODEL_POLICIES if fm else {}), **BASE_POLICIES}

# ============================================================
# 6b. SIGN-IN AND ROLES
# ============================================================
ROLE_NAMES = {"lead": "Fraud Ops Lead", "analyst": "Fraud Analyst"}
ROLE_PAGES = {"lead": PAGES, "analyst": ["Alert queue", "Alert investigation", "Ask FraudOps"]}


def app_users():
    """Accounts from Streamlit Secrets ([users.<name>] role, salt, hash). Only PBKDF2 hashes are stored."""
    try:
        return {name.lower(): dict(acc) for name, acc in st.secrets["users"].items()}
    except Exception:
        return {}


def check_login(username, password):
    acc = app_users().get(username.strip().lower())
    if not acc or acc.get("role") not in ROLE_NAMES:
        return None
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(acc["salt"]), 200_000).hex()
    return acc["role"] if hmac.compare_digest(digest, acc["hash"]) else None


def sign_out():
    for k in ("auth_user", "auth_role", "page"):
        st.session_state.pop(k, None)


if "auth_role" not in st.session_state:
    _, mid, _ = st.columns([1, 1.3, 1])
    with mid:
        st.markdown(f'<div style="display:flex;gap:14px;align-items:center;margin:8vh 0 18px"><div style="width:48px;'
                    f'height:48px;border-radius:6px;background:#0E6B66;color:#FFFFFF;display:flex;align-items:center;'
                    f'justify-content:center">{SHIELD_SVG}</div>'
                    f'<div><div style="font-size:1.6rem;font-weight:600">FraudOps</div>'
                    f'<div style="color:var(--muted)">Sign in to the fraud operations desk</div></div></div>',
                    unsafe_allow_html=True)
        locked = time.time() < st.session_state.get("login_locked_until", 0)
        with st.form("login"):
            user = st.text_input("Username")
            pw = st.text_input("Password", type="password")
            ok = st.form_submit_button("Sign in", type="primary", width="stretch", disabled=locked)
        if locked:
            st.error("Too many failed attempts. Wait one minute, then try again.")
        elif ok:
            role = check_login(user, pw)
            if role:
                st.session_state["auth_user"], st.session_state["auth_role"] = user.strip().lower(), role
                st.session_state["login_failures"] = 0
                st.rerun()
            st.session_state["login_failures"] = st.session_state.get("login_failures", 0) + 1
            if st.session_state["login_failures"] >= 5:
                st.session_state["login_locked_until"], st.session_state["login_failures"] = time.time() + 60, 0
            st.error("Wrong username or password.")
        if not app_users():
            st.warning("No accounts are set up yet. Create one with scripts/make_user.py and add it to the secrets.")
        st.caption("Two roles. The Fraud Ops Lead sees every page and sets the queue policy and review capacity. "
                   "A Fraud Analyst works the queue and investigates alerts.")
    st.stop()

ROLE = st.session_state["auth_role"]
ALLOWED_PAGES = ROLE_PAGES[ROLE]
if st.session_state.get("page") not in ALLOWED_PAGES:
    st.session_state["page"] = ALLOWED_PAGES[0]
_help_slot = len(ALLOWED_PAGES)  # the last menu item gets a "Help" heading
st.markdown(f"""<style>
.st-key-topnav div[role="radiogroup"] > :nth-child({_help_slot})::before {{ content: "Help"; display: block;
    padding: 16px 10px 6px; font-size: .74rem; font-weight: 500; color: #6F7D88; }}
@media (max-width: 900px) {{ .st-key-topnav div[role="radiogroup"] > :nth-child({_help_slot})::before {{ display: none; }} }}
</style>""", unsafe_allow_html=True)


def tested_capture(k, prefix="P4"):
    """Real fraud-dollar share caught at k reviews a day in the final test (None if not evaluated)."""
    for r in (fm["metrics"].get("capture_at_capacity", []) if fm else []):
        if r["policy"].startswith(prefix) and r["capacity"] == k:
            return float(r["fraud_value_captured"])
    return None


with st.container(key="topnav"):
    n1, n2, n3 = st.columns([2.2, 6, 2.2])
    n1.markdown(f'<div class="brand"><div class="brand-logo">{SHIELD_SVG}</div><div><div class="brand-name">'
                f'FraudOps</div><div class="brand-sub">Decision Intelligence</div></div></div>',
                unsafe_allow_html=True)
    with n2:
        page = st.radio("Navigation", ALLOWED_PAGES, key="page", horizontal=True, label_visibility="collapsed",
                        format_func=lambda p: f"{PAGE_ICONS[p]}&nbsp;{NAV_LABELS[p]}")
    with n3:
        components.html(theme_switch_html(THEME_MODE), height=44)

days = load_days()
HERO = st.container()  # the page banner is drawn here, above the settings toolbar
with st.container(key="toolbar"):
    tb1, tb2 = st.columns([5, 1.2], vertical_alignment="center")
    tb1.markdown(f'<div class="toolbar-title">Signed in as <b>{html.escape(st.session_state["auth_user"])}</b>, '
                 f'{ROLE_NAMES[ROLE]}</div>', unsafe_allow_html=True)
    tb2.button("Sign out", on_click=sign_out, width="stretch")
    t1, t2, t3 = st.columns([1.2, 1.4, 1.6])
    day = t1.selectbox(
        "Simulated day", days["sim_day"].tolist(),
        format_func=lambda d: f"Day {d}  ({int(days.loc[days.sim_day == d, 'n'].iloc[0])} alerts)")
    policy_label = t2.selectbox("Queue policy", list(policies.keys()), disabled=ROLE != "lead",
                                help=None if ROLE == "lead" else "Set by the Fraud Ops Lead.")
    capacity = t3.slider("Review capacity (alerts per day)", 5, 300, 50, 5, disabled=ROLE != "lead",
                         help="Assumption: how many alerts the analyst team can review today."
                              + ("" if ROLE == "lead" else " Set by the Fraud Ops Lead."))
policy = policies[policy_label]
if not fm or not vm:
    st.warning("Model files not found. Run the scripts in src/modeling/ to enable the model pages.")
POLICY_SHORT = {v: k.split(" · ")[1] for k, v in policies.items()}

raw = load_day(day)
if fm:
    sc = fraud_scores(raw, fm)
    raw = raw.assign(fraud_prob=sc["p"], prob_lo=sc["lo"], prob_hi=sc["hi"],
                     exposure=sc["p"] * raw["transaction_amt"])
queue = rank_queue(raw, policy, day)
queue["action"] = np.where(queue["rank"] <= capacity, "Review today", "Wait / expire")
queue = queue.merge(latest_status(day), on="transaction_id", how="left")
queue["status"] = queue["last_action"].map(ACTIONS).fillna("Open")

# ============================================================
# 8. PAGE — ALERT QUEUE
# ============================================================
if page == "Alert queue":
    over = len(queue) - capacity
    page_header(f"Day {day}", "Alert queue",
                "Today's alerts ranked by the selected policy, with what fits inside review capacity.",
                [(f"Policy: {POLICY_SHORT[policy]}", ""), (f"Capacity {capacity}", "neutral"),
                 (f"{over} over capacity", "warn") if over > 0 else ("Within capacity", "ok")],
                art=(gauge_svg(queue.loc[queue["rank"] <= capacity, "exposure"].sum() / max(queue["exposure"].sum(), 1e-9),
                               "Est. fraud $ covered") if fm else
                     gauge_svg(min(capacity, len(queue)) / max(len(queue), 1), "Alerts covered")))

    selected = queue[queue["action"] == "Review today"]
    waiting = queue[queue["action"] != "Review today"]
    n_rev, n_wait = len(selected), len(waiting)
    if fm:
        cov = selected["exposure"].sum() / max(queue["exposure"].sum(), 1e-9)
        cov_lab, cov_val = "Est. fraud $ covered", f"{cov:.0%}"
    else:
        cov_lab, cov_val = "Alerts covered", f"{n_rev / max(len(queue), 1):.0%}"
    if n_wait == 0:
        advice = f"All {len(queue)} alerts fit inside today's capacity of {capacity}."
    else:
        advice = (f"{n_wait} alerts (&#36;{waiting['transaction_amt'].sum():,.0f}) will not be reviewed. "
                  f"A capacity of {len(queue)} would cover them all.")
    share = n_rev / max(len(queue), 1)
    if n_wait:
        cut = (f'<div class="cut" role="img" aria-label="{n_rev} of {len(queue)} alerts fit inside capacity">'
               f'<div class="in" style="width:{share * 100:.2f}%"></div><div class="out"></div>'
               f'<div class="mark" style="left:calc({share * 100:.2f}% - 1px)"><b>Capacity {capacity}</b></div>'
               f'<div class="lab l">Reviewed today: {n_rev}</div>'
               f'<div class="lab r">Not reviewed: {n_wait} (&#36;{waiting["transaction_amt"].sum():,.0f})</div></div>')
    else:
        cut = (f'<div class="cut" role="img" aria-label="All {len(queue)} alerts fit inside capacity">'
               f'<div class="in full" style="width:100%"></div>'
               f'<div class="lab l">All {len(queue)} alerts reviewed today</div></div>')
    est = ' est' if fm else ''
    note = '<div class="note">Model estimate</div>' if fm else ''
    st.markdown(
        f'<div class="decision{" over" if n_wait else ""}"><h2>Review the top {n_rev} alerts today</h2>'
        f'<p class="advice">{advice}</p>{cut}<div class="stats">'
        f'<div class="stat"><div class="lab">Alerts today</div><div class="val">{len(queue)}</div></div>'
        f'<div class="stat"><div class="lab">Amount in review</div>'
        f'<div class="val">&#36;{selected["transaction_amt"].sum():,.0f}</div></div>'
        f'<div class="stat"><div class="lab">{cov_lab}</div><div class="val{est}">{cov_val}</div>{note}</div>'
        f'<div class="stat"><div class="lab">Not reviewed</div><div class="val">{n_wait}</div></div></div></div>',
        unsafe_allow_html=True)
    if fm:
        t50 = tested_capture(50)
        st.caption("**Estimate vs. actual.** Est. fraud $ covered is the model's own estimate, and it counts only today's "
                   "alerts. The tested KPI on the Fraud risk model page counts real fraud dollars across all of a day's "
                   "transactions, so it is lower"
                   + (f": about {t50:.0%} at 50 reviews a day in the final test." if t50 is not None else "."))
        if ROLE == "lead":
            exp_sorted = queue["exposure"].sort_values(ascending=False)
            total_exp, more = max(exp_sorted.sum(), 1e-9), min(capacity + 50, len(queue))
            if more > capacity:
                gain = (exp_sorted.head(more).sum() - exp_sorted.head(capacity).sum()) / total_exp
                line = (f"Reviewing {more} alerts instead of {capacity} today (+{more - capacity} reviews) would raise "
                        f"estimated fraud covered by {gain * 100:.0f} percentage points.")
            else:
                line = (f"All {len(queue)} of today's alerts already fit inside a capacity of {capacity}, so extra "
                        f"reviewers would not add coverage today.")
            tested = " · ".join(f"{k} a day: {tested_capture(k):.0%}" for k in (25, 50, 100, 200)
                                if tested_capture(k) is not None)
            st.info(f"**Capacity trade-off.** {line}"
                    + (f" In the final test, real fraud dollars caught by capacity: {tested}." if tested else ""))

    if fm:
        st.subheader("Today's queue at a glance")
        g1, g2 = st.columns(2, gap="large")
        pts = queue.assign(Group=np.where(queue["rank"] <= capacity, "Reviewed today", "Not reviewed"),
                           risk=queue["fraud_prob"], amount=queue["transaction_amt"].clip(lower=1))
        with g1:
            st.markdown("**Risk and amount: why the queue is in this order**")
            lo, hi = float(pts["amount"].min()), float(pts["amount"].max())
            top_p = float(min(1.0, pts["risk"].max() * 1.1))
            grid = np.geomspace(lo, hi, 60)
            levels = [lv for lv in (25, 100, 400) if lv / hi <= top_p]
            iso = pd.DataFrame([{"amount": a, "risk": lv / a, "level": f"${lv}"}
                                for lv in levels for a in grid if lv / a <= top_p])
            base = alt.Chart(pts).encode(
                x=alt.X("amount:Q", title="Amount ($, log scale)", scale=alt.Scale(type="log"),
                        axis=alt.Axis(format="$,.0f", grid=False)),
                y=alt.Y("risk:Q", title="Fraud probability", axis=alt.Axis(format="%"),
                        scale=alt.Scale(domain=[0, top_p])))
            dots = base.mark_circle(size=70, opacity=.85).encode(
                color=alt.Color("Group:N", scale=alt.Scale(domain=["Reviewed today", "Not reviewed"],
                                                           range=[CHART["accent"], CHART["red"]]),
                                legend=alt.Legend(orient="bottom", title=None)),
                tooltip=[alt.Tooltip("rank:Q", title="Rank"), alt.Tooltip("transaction_id:Q", title="Txn", format="d"),
                         alt.Tooltip("transaction_amt:Q", title="Amount", format="$,.2f"),
                         alt.Tooltip("fraud_prob:Q", title="Risk", format=".1%"),
                         alt.Tooltip("exposure:Q", title="Expected loss", format="$,.2f")])
            layers = [dots]
            if not iso.empty:
                curves = alt.Chart(iso).mark_line(strokeDash=[4, 4], strokeWidth=1, color=CHART["ink"], opacity=.45) \
                    .encode(x="amount:Q", y="risk:Q", detail="level:N")
                ends = iso.groupby("level", as_index=False).first()
                labels = alt.Chart(ends).mark_text(align="left", dx=4, dy=-6, fontSize=11, color=CHART["ink"],
                                                   opacity=.7).encode(x="amount:Q", y="risk:Q", text="level:N")
                layers = [curves, labels, dots]
            st.altair_chart(alt.layer(*layers).properties(height=320), width="stretch")
            st.caption("Each dot is one of today's alerts. Dashed lines join points with the same expected loss "
                       "(probability × amount): $25, $100 and $400. A large payment with moderate risk can rank above a small payment "
                       "with high risk because more money is at stake.")
        with g2:
            st.markdown("**What each extra review adds**")
            exp_sorted = queue["exposure"].sort_values(ascending=False).to_numpy()
            cum = pd.DataFrame({"reviews": np.arange(1, len(exp_sorted) + 1),
                                "covered": exp_sorted.cumsum() / max(exp_sorted.sum(), 1e-9)})
            at_cap = cum.iloc[min(capacity, len(cum)) - 1]
            line = alt.Chart(cum).mark_line(color=CHART["accent"], strokeWidth=2.5).encode(
                x=alt.X("reviews:Q", title="Alerts reviewed today"),
                y=alt.Y("covered:Q", title="Est. fraud $ covered", axis=alt.Axis(format="%"),
                        scale=alt.Scale(domain=[0, 1])),
                tooltip=[alt.Tooltip("reviews:Q", title="Reviews"), alt.Tooltip("covered:Q", title="Covered", format=".0%")])
            rule = alt.Chart(pd.DataFrame({"x": [min(capacity, len(cum))]})).mark_rule(
                color=CHART["ink"], strokeWidth=1.5).encode(x="x:Q")
            dot = alt.Chart(pd.DataFrame([at_cap])).mark_point(filled=True, size=90, color=CHART["ink"]).encode(
                x="reviews:Q", y="covered:Q")
            note = alt.Chart(pd.DataFrame([{**at_cap.to_dict(),
                                            "t": f"Capacity {capacity}: {at_cap['covered']:.0%}"}])).mark_text(
                align="left", dx=8, dy=14, fontSize=12, fontWeight=600, color=CHART["ink"]).encode(
                x="reviews:Q", y="covered:Q", text="t:N")
            st.altair_chart((line + rule + dot + note).properties(height=320), width="stretch")
            st.caption("Alerts sorted by expected loss. The curve flattens: after the first reviews, each extra "
                       "review adds less. This is the model's own estimate for today's alerts; the tested result "
                       "is lower (Fraud model page).")

    day_list = days["sim_day"].tolist()
    prev_day = day_list[day_list.index(day) - 1] if day_list.index(day) > 0 else None
    carry_n, carry_amt = carry_over(prev_day, policy, capacity) if prev_day is not None else (0, 0.0)
    if prev_day is not None:
        st.markdown(
            f'<div class="carry"><b>Carried over from Day {prev_day}:</b> '
            + (f'{carry_n} alerts (&#36;{carry_amt:,.0f}) ranked beyond yesterday\'s capacity of {capacity} '
               f'were not closed or deferred. They are shown here for awareness and are not part of today\'s ranking.'
               if carry_n else f'no backlog. Every alert inside or beyond capacity on Day {prev_day} was '
                               f'handled or fits the capacity of {capacity}.')
            + '</div>', unsafe_allow_html=True)

    status_today = latest_status(day)
    decided = status_today["last_action"].map(ACTIONS).value_counts()
    top = selected.head(10)
    def row(label, value):
        return f"  {(label + ':').ljust(22)}{value}"

    def money(x):
        return f"${x:,.2f}"

    lines = [
        f"FraudOps daily summary - Day {day}",
        "=" * 44,
        f"Signed in as: {st.session_state['auth_user']} ({ROLE_NAMES[ROLE]})",
        f"Queue policy: {POLICY_SHORT[policy]}    Review capacity: {capacity} alerts",
        "",
        "TODAY'S DECISION",
        f"  Review the top {n_rev} alerts today.",
        row("Alerts today", len(queue)),
        row("Reviewed today", f"{n_rev}  (amount ${selected['transaction_amt'].sum():,.0f})"),
        row("Not reviewed", f"{n_wait}  (amount ${waiting['transaction_amt'].sum():,.0f})"),
        row(cov_lab, cov_val + ("  (model estimate for today's alerts)" if fm else "")),
    ]
    if fm and tested_capture(50) is not None:
        lines.append(row("Tested result", f"about {tested_capture(50):.0%} of fraud dollars at 50 reviews a day "
                                          "(final test, 53 days)"))
    if prev_day is not None:
        lines.append(row("Carried over", f"{carry_n} alerts (${carry_amt:,.0f}) from Day {prev_day} not closed or deferred"))
    lines += ["", "DECISIONS RECORDED FOR THIS DAY"]
    lines += [f"  {k}: {v}" for k, v in decided.items()] or ["  None yet."]
    lines += ["", "TOP 10 ALERTS TO REVIEW",
              "  Rank  Txn             Amount  " + ("  Risk   Exp. loss  " if fm else "") + "Rules fired"]
    for _, r in top.iterrows():
        lines.append(f"  #{int(r['rank']):<4d}{int(r['transaction_id']):<11d}{money(r['transaction_amt']):>11}  "
                     + (f"{r['fraud_prob'] * 100:5.1f}%  {money(r['exposure']):>10}  " if fm else "")
                     + str(r["reasons"]))
    lines += ["", "Decision support only: analysts make the final call. Results are model-based, not guarantees."]
    st.download_button("Download today's summary", "\n".join(lines) + "\n",
                        file_name=f"fraudops_day{day}_summary.txt", mime="text/plain", icon=":material/download:")

    st.subheader("Review these first")
    st.caption("The highest-priority open alerts under the selected policy. Open one to see why it was raised and decide.")
    owners = assignments().set_index("transaction_id")["assignee"].to_dict()
    for _, r in selected[selected["status"].isin(["Open", ACTIONS["ASSIGN_REVIEW"]])].head(5).iterrows():
        tid = int(r["transaction_id"])
        with st.container(border=True):
            q1, q2, q3, q4 = st.columns([1.3, 1.2, 2.6, 0.9], vertical_alignment="center")
            q1.markdown(f'<div class="first-row"><span class="rank">#{int(r["rank"])}</span><b>Txn {tid}</b><br>'
                        f'<span class="muted">{html.escape(str(r["customer_id"]))}</span></div>', unsafe_allow_html=True)
            risk = (f'<br><span class="risk">{r["fraud_prob"] * 100:.1f}% risk</span>'
                    f'<span class="muted">, expected loss </span><span class="exp">&#36;{r["exposure"]:,.2f}</span>'
                    if fm else "")
            q2.markdown(f'<div class="first-row"><b>&#36;{r["transaction_amt"]:,.2f}</b>{risk}</div>',
                        unsafe_allow_html=True)
            who = owners.get(tid)
            q3.markdown(f'<div class="first-row"><span class="muted">{html.escape(str(r["reasons"]))}</span>'
                        + (f'<br><span class="muted">Assigned to </span><b>{html.escape(who)}</b>' if who else "")
                        + '</div>',
                        unsafe_allow_html=True)
            q4.button("Open", key=f"open_{tid}", on_click=go_to_detail, args=(tid,), type="primary", width="stretch")

    tab_queue, tab_triage, tab_compare, tab_volume, tab_trends, tab_team = st.tabs(
        ["Queue", "Triage and assignment", "Compare policies", "Alert volume", "Trends and rules", "Team performance"])

    with tab_triage:
        st_day = latest_status(day)
        handled_ids = set(st_day.loc[st_day["last_action"].isin(CLOSING_ACTIONS), "transaction_id"].astype(int))
        open_q = queue[~queue["transaction_id"].astype(int).isin(handled_ids)].copy()
        open_q["due"] = (open_q["transaction_dt"] + 86400).map(sim_time)
        st.subheader("Suggested to defer")
        if fm:
            limit = st.number_input("Suggest deferring alerts beyond capacity with an expected loss below ($)",
                                    0.0, 500.0, 10.0, 5.0)
            sugg = open_q[(open_q["rank"] > capacity) & (open_q["exposure"] < limit)].copy()
            sugg["reason"] = [f"Beyond capacity (rank #{int(r['rank'])} of {len(queue)}); expected loss "
                              f"${r['exposure']:,.2f} is below ${limit:,.0f}; rules: {r['reasons']}"
                              for _, r in sugg.iterrows()]
            st.caption("A suggestion, not an action. Each row states why. Nothing is closed until the Lead "
                       "confirms; deferred alerts stay in the decision log and can be reopened.")
            if sugg.empty:
                st.info("No open alerts meet this rule today.")
            else:
                st.dataframe(sugg[["rank", "transaction_id", "transaction_amt", "fraud_prob", "exposure", "reason"]],
                             hide_index=True, width="stretch", column_config={
                                 "rank": "Rank", "transaction_id": st.column_config.NumberColumn("Txn", format="%d"),
                                 "transaction_amt": st.column_config.NumberColumn("Amount", format="$%.2f"),
                                 "fraud_prob": st.column_config.NumberColumn("Risk", format="percent"),
                                 "exposure": st.column_config.NumberColumn("Expected loss", format="$%.2f"),
                                 "reason": st.column_config.TextColumn("Why it is suggested", width="large")})
                if ROLE == "lead":
                    if st.button(f"Defer these {len(sugg)} alerts", key="bulk_defer"):
                        record_many(sugg, day, policy, capacity, "DEFER", [st.session_state["auth_user"]] * len(sugg),
                                    ["Triage suggestion accepted: " + r for r in sugg["reason"]])
                        st.toast(f"Deferred {len(sugg)} alerts. The reasons are saved in the decision log.")
                        st.rerun()
                else:
                    st.caption("The Fraud Ops Lead confirms deferrals.")
        else:
            st.info("Triage suggestions need the fraud model.")

        st.subheader("Assignment and deadlines")
        team = sorted(u for u, a in app_users().items() if a.get("role") == "analyst") or [st.session_state["auth_user"]]
        assigned = assignments()
        inside = open_q[open_q["rank"] <= capacity].merge(assigned, on="transaction_id", how="left")
        unassigned = inside[inside["assignee"].isna()]
        a1, a2 = st.columns([3, 1.2], vertical_alignment="bottom")
        a1.caption(f"Open alerts inside today's capacity: {len(inside)}, of which {len(unassigned)} are unassigned. "
                   f"Each alert is due 24 hours after the transaction. Analysts: {', '.join(team)}.")
        if ROLE == "lead" and len(unassigned):
            if a2.button(f"Auto-assign {len(unassigned)} alerts", key="auto_assign", width="stretch"):
                load = inside["assignee"].value_counts().reindex(team, fill_value=0).to_dict()
                who = []
                for _ in range(len(unassigned)):  # next alert goes to the analyst with the fewest open alerts
                    pick = min(team, key=lambda u: load[u])
                    who.append(pick); load[pick] += 1
                record_many(unassigned.sort_values("rank"), day, policy, capacity, "ASSIGN_REVIEW", who,
                            ["Auto-assigned by queue rank to the analyst with the fewest open alerts"] * len(who))
                st.toast(f"Assigned {len(who)} alerts.")
                st.rerun()
        if len(inside):
            work = inside.assign(assignee=inside["assignee"].fillna("Unassigned"))
            w1, w2 = st.columns([1, 2.2])
            w1.dataframe(work.groupby("assignee").agg(open_alerts=("transaction_id", "size"),
                                                      expected_loss=("exposure" if fm else "transaction_amt", "sum"))
                         .reset_index(), hide_index=True, width="stretch", column_config={
                             "assignee": "Analyst", "open_alerts": "Open alerts",
                             "expected_loss": st.column_config.NumberColumn(
                                 "Expected loss" if fm else "Amount", format="$%.0f")})
            w2.dataframe(work.sort_values("transaction_dt")[["rank", "transaction_id", "assignee", "due",
                                                              "transaction_amt"]].head(50),
                         hide_index=True, width="stretch", column_config={
                             "rank": "Rank", "transaction_id": st.column_config.NumberColumn("Txn", format="%d"),
                             "assignee": "Assigned to", "due": "Due by (24 h)",
                             "transaction_amt": st.column_config.NumberColumn("Amount", format="$%.2f")})
            st.caption("Sorted by deadline: alerts from earlier in the day are due first.")

    with tab_queue:
        f1, f2, f3, f4 = st.columns([1, 2, 1, 1])
        min_score = f1.slider("Min rule score", 2, 6, 2)
        reasons = f2.multiselect("Reason contains any of", REASONS)
        action_filter = f3.selectbox("Action", ["All", "Review today", "Wait / expire"])
        search = f4.text_input("Search transaction or customer")

        view = queue[queue["risk_score"] >= min_score]
        if reasons:
            view = view[view["reasons"].apply(lambda r: any(x in r for x in reasons))]
        if action_filter != "All":
            view = view[view["action"] == action_filter]
        if search.strip():
            s = search.strip()
            view = view[view["transaction_id"].astype(str).str.contains(s)
                        | view["customer_id"].astype(str).str.contains(s, case=False)]
        view = view.reset_index(drop=True)

        st.caption(f"Showing {len(view)} of {len(queue)} alerts. Click a row to open it.")
        cols = ["rank", "action", "status", "transaction_id", "time", "transaction_amt"]
        cols += ["fraud_pct", "exposure"] if fm else []
        cols += ["risk_score", "reasons", "customer_id"]
        table = view.assign(time=view["transaction_dt"].map(sim_time))
        if fm:
            table = table.assign(fraud_pct=table["fraud_prob"] * 100)
        event = st.dataframe(
            table[cols], hide_index=True, width="stretch",
            on_select="rerun", selection_mode="single-row", key="queue_table",
            column_config={
                "rank": "Rank", "action": "Action", "status": "Status", "time": "Time",
                "customer_id": "Customer", "reasons": "Rules fired",
                "transaction_amt": st.column_config.NumberColumn("Amount", format="$%.2f"),
                "fraud_pct": st.column_config.NumberColumn("Fraud probability", format="%.1f%%"),
                "exposure": st.column_config.NumberColumn("Expected exposure", format="$%.2f",
                                                          help="Fraud probability × amount"),
                "risk_score": st.column_config.ProgressColumn("Rule score", min_value=0, max_value=6,
                                                              format="%d / 6"),
                "transaction_id": st.column_config.NumberColumn("Transaction", format="%d"),
            },
        )
        if event.selection.rows:
            tid = int(view.iloc[event.selection.rows[0]]["transaction_id"])
            st.button(f"Investigate transaction {tid} →", type="primary", on_click=go_to_detail, args=(tid,))

        with st.expander("How alerts are created"):
            st.dataframe(load_rules(), hide_index=True, width="stretch")
            st.caption("A transaction becomes an alert when 2 or more rules fire. Thresholds come from feature "
                       "percentiles; the fraud label is never used to set them. The fraud model then estimates "
                       "each alert's probability so the queue can be ranked by expected exposure.")

    with tab_compare:
        summary, curve = policy_comparison(raw, day, capacity, policies)
        st.subheader(f"What each policy would review today at capacity {capacity}")
        st.dataframe(summary, hide_index=True, width="stretch",
                     column_config={
                         "Amount reviewed": st.column_config.NumberColumn(format="$%.0f"),
                         "Share of alert amount": st.column_config.NumberColumn(format="%.1%"),
                         "Avg rule score": st.column_config.NumberColumn(format="%.2f"),
                         "Model-estimated fraud $ reviewed": st.column_config.NumberColumn(format="$%.0f"),
                     })
        st.subheader("Share of today's alert amount covered as capacity grows (%)")
        st.line_chart(curve)
        st.caption("Model-estimated fraud dollars use the fraud model's probabilities, not confirmed outcomes. "
                   "Measured performance on held-out days is on the Fraud risk model page.")

    with tab_volume:
        vol = days.set_index("sim_day")["n"]
        chart = pd.DataFrame({"Within capacity": vol.clip(upper=capacity),
                              "Overflow": (vol - capacity).clip(lower=0)})
        chart.index.name = "Simulated day"
        st.subheader(f"Alerts per day vs. capacity of {capacity}")
        st.bar_chart(chart)
        st.caption(f"{int((vol > capacity).sum())} of {len(vol)} days exceed capacity "
                   f"({int(chart['Overflow'].sum()):,} alerts in total would go unreviewed).")

    with tab_trends:
        stats = daily_stats().set_index("sim_day")
        rule_cols = list(RULE_NAMES)
        trend = pd.DataFrame({"Alerts": stats["alerts"],
                              "7-day average": stats["alerts"].rolling(7, min_periods=1).mean(),
                              "Capacity": capacity})
        trend.index.name = "Simulated day"
        st.subheader("Alert volume trend")
        st.line_chart(trend)
        peak = int(stats["alerts"].idxmax())
        st.caption(f"Busiest day: Day {peak} ({int(stats.loc[peak, 'alerts'])} alerts). "
                   f"Average {stats['alerts'].mean():.0f} alerts per day.")
        r_left, r_right = st.columns(2)
        with r_left:
            st.subheader("Which rules trigger alerts")
            totals = pd.DataFrame({f"Day {day}": stats.loc[day, rule_cols].astype(float),
                                   "All days": stats[rule_cols].sum().astype(float)})
            totals.index = [RULE_NAMES[c] for c in totals.index]
            st.bar_chart(totals / totals.sum() * 100, stack=False)
            st.caption("Share of rule firings (%). One alert can fire several rules.")
        with r_right:
            st.subheader("Rule score distribution")
            dist = score_distribution(day).set_index("risk_score").astype(float)
            dist.columns = [f"Day {day}", "All days"]
            st.bar_chart(dist / dist.sum() * 100, stack=False)
            st.caption("Percentage of alerts at each rule score (2–6).")
        st.subheader("Rule firings over time (7-day average)")
        over_time = stats[rule_cols].rename(columns=RULE_NAMES).rolling(7, min_periods=1).mean()
        over_time.index.name = "Simulated day"
        st.area_chart(over_time)

    with tab_team:
        log, handled = team_metrics()
        if log.empty:
            st.info("No decisions recorded yet. Record decisions on the Alert investigation page.")
        else:
            disp = log[log["action"].isin(DISPOSITIONS)]
            confirmed = int((disp["action"] == "CONFIRM_FRAUD").sum())
            resolved_today = disp.loc[disp["sim_day"] == day, "transaction_id"].nunique()
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Decisions recorded", len(log))
            m2.metric("Alerts resolved", disp["transaction_id"].nunique())
            m3.metric("Avg handle time",
                      f"{handled['handle_minutes'].mean():.1f} min" if not handled.empty else "—",
                      help="First 'Assigned for review' to first final decision, per alert.")
            m4.metric("Fraud confirmation rate", f"{confirmed / len(disp):.0%}" if len(disp) else "—")
            m5.metric(f"Capacity used (Day {day})", f"{resolved_today / capacity:.0%}")
            t_left, t_right = st.columns([3, 2])
            with t_left:
                st.subheader("By analyst")
                per = log.groupby("analyst_name").agg(decisions=("decision_id", "count"),
                                                      alerts_touched=("transaction_id", "nunique"))
                per = per.join(disp.groupby("analyst_name").agg(
                    resolved=("transaction_id", "nunique"),
                    confirmed_fraud=("action", lambda s: int((s == "CONFIRM_FRAUD").sum()))), how="left")
                per = per.join(handled.groupby("analyst_name")["handle_minutes"].mean()
                               .rename("avg_handle_min"), how="left")
                per[["resolved", "confirmed_fraud"]] = per[["resolved", "confirmed_fraud"]].fillna(0)
                st.dataframe(per.reset_index(), hide_index=True, width="stretch",
                             column_config={"avg_handle_min": st.column_config.NumberColumn(
                                 "Avg handle (min)", format="%.1f")})
            with t_right:
                st.subheader("Decisions by action")
                st.bar_chart(log["action"].map(ACTIONS).value_counts(), color=CHART["accent"])
            st.caption("Computed from decisions recorded in this app (ops_decision_log).")

            st.subheader("Feedback: what reviews confirmed")
            closed = closed_alerts()
            if closed.empty:
                st.caption("No alerts closed yet. Mark alerts as Confirmed fraud or Cleared on the Alert "
                           "investigation page to compare outcomes with the model.")
            else:
                if fm is not None:
                    probs = pd.concat([scored_day(int(d))[["transaction_id", "fraud_prob"]]
                                       for d in closed["sim_day"].unique()])
                    closed = closed.merge(probs, on="transaction_id", how="left")
                closed["fraud"] = (closed["action"] == "CONFIRM_FRAUD").astype(int)
                n_closed, n_fraud = len(closed), int(closed["fraud"].sum())
                k1, k2, k3 = st.columns(3)
                k1.metric("Alerts closed", n_closed)
                k2.metric("Confirmed fraud", f"{n_fraud} ({n_fraud / n_closed:.0%})")
                if fm is not None and closed["fraud_prob"].notna().any():
                    exp_fraud = float(closed["fraud_prob"].sum())
                    k3.metric("Model expected", f"{exp_fraud:.1f} ({exp_fraud / n_closed:.1%})",
                              help="Sum of the model's fraud probabilities for the same closed alerts.")
                closed["Rank when decided"] = pd.cut(closed["queue_rank"], [0, 10, 50, np.inf],
                                                     labels=["#1-10", "#11-50", "#51 and below"])
                agg = {"Closed": ("fraud", "size"), "Confirmed fraud": ("fraud", "sum")}
                if fm is not None:
                    agg["Model expected"] = ("fraud_prob", "mean")
                band = closed.groupby("Rank when decided", observed=False).agg(**agg).reset_index()
                band["Confirmation rate"] = band["Confirmed fraud"] / band["Closed"].where(band["Closed"] > 0)
                st.dataframe(band, hide_index=True, width="stretch", column_config={
                    "Confirmation rate": st.column_config.NumberColumn(format="percent"),
                    "Model expected": st.column_config.NumberColumn("Model expected rate", format="percent")})
                st.caption("Analysts' final decisions compared with the model. With few closed alerts this is a "
                           "check, not a measurement. Using these outcomes to retrain the model is future work.")

# ============================================================
# 9. PAGE — ALERT INVESTIGATION
# ============================================================
elif page == "Alert investigation":
    ids = queue["transaction_id"].astype(int).tolist()
    if st.session_state.get("detail_txn") not in ids:
        st.session_state["detail_txn"] = ids[0]

    def label(t):
        r = queue[queue.transaction_id == t].iloc[0]
        extra = f" · {pct(r['fraud_prob'])} fraud" if fm else f" · rule score {r['risk_score']}"
        return f"#{r['rank']} · Txn {t} · ${r['transaction_amt']:,.2f}{extra} · {r['status']}"

    pos = ids.index(st.session_state["detail_txn"])
    n1, n2, n3 = st.columns([1, 6, 1])
    n1.button("← Previous", disabled=pos == 0, on_click=set_detail,
              args=(ids[max(pos - 1, 0)],), width="stretch")
    n2.selectbox("Alert (in queue rank order)", ids, key="detail_txn", format_func=label,
                 label_visibility="collapsed")
    n3.button("Next →", disabled=pos == len(ids) - 1, on_click=set_detail,
              args=(ids[min(pos + 1, len(ids) - 1)],), width="stretch")

    choice = st.session_state["detail_txn"]
    row = queue[queue.transaction_id == choice].iloc[0]
    page_header(f"Day {day}", "Alert investigation",
                "Why an alert was raised, what the model sees, how it responds to change, and the decision.",
                [(f"Policy: {POLICY_SHORT[policy]}", ""), (f"{len(queue)} alerts in queue", "neutral"),
                 (f"Txn {choice}", "neutral")],
                art=(gauge_svg(row["fraud_prob"], "Fraud probability",
                               "var(--rose)" if row["fraud_prob"] >= 0.3 else "var(--accent)") if fm else "")
                    + PAGE_ART["network"])

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Amount", f"${row['transaction_amt']:,.2f}")
    if fm:
        c2.metric("Fraud probability", pct(row["fraud_prob"]),
                  help=f"90% model range {pct(row['prob_lo'])}–{pct(row['prob_hi'])}")
        c4.metric("Expected exposure", f"${row['exposure']:,.2f}", help="Fraud probability × amount")
    else:
        c2.metric("Rule score", f"{row['risk_score']} / 6")
        c4.metric("Rule score", f"{row['risk_score']} / 6")
    c3.metric("Queue rank", f"#{row['rank']} of {len(queue)}")
    in_cap = row["action"] == "Review today"
    st.markdown(
        '<div class="facts" style="margin:4px 0 16px 0">'
        f'<span class="{"ok" if in_cap else "warn"}">Recommended: {html.escape(row["action"])}</span>'
        f'<span>Status: {html.escape(row["status"])}</span>'
        f'<span>Customer {html.escape(str(row["customer_id"]))}</span>'
        f'<span>{html.escape(sim_time(row["transaction_dt"]))}</span></div>',
        unsafe_allow_html=True)

    conn_df = connected_alerts(row["customer_id"], row["transaction_dt"])
    others = conn_df[conn_df["transaction_id"] != choice]
    owner = assignments()
    owner = owner.loc[owner["transaction_id"] == choice, "assignee"]
    rules_fired = [RULE_NAMES[k[:2]] for k in RULE_FLAGS.values() if bool(row[k])]
    hist_txt = ("This is the customer's first transaction (no history)." if bool(row["cold_start_flag"]) else
                f"The customer had {int(row['prior_txn_count'])} earlier transactions, averaging "
                f"${row['customer_avg_amt_30d']:,.2f} over the prior 30 days" +
                (f"; this amount is {row['customer_amount_zscore']:.1f} standard deviations from that."
                 if pd.notna(row["customer_amount_zscore"]) else "."))
    sr = second_review(choice, row["exposure"] if fm else None)
    summary = [
        f"Transaction {choice} for ${row['transaction_amt']:,.2f} on {sim_time(row['transaction_dt'])} was flagged by "
        f"{len(rules_fired)} rules: {', '.join(rules_fired)}.",
        (f"The model gives it a {pct(row['fraud_prob'])} fraud probability (90% range {pct(row['prob_lo'])}"
         f"–{pct(row['prob_hi'])}), an expected loss of ${row['exposure']:,.2f}. " if fm else "")
        + f"It ranks #{row['rank']} of {len(queue)} under {POLICY_SHORT[policy].lower()}, "
        + ("inside" if in_cap else "beyond") + f" today's capacity of {capacity}.",
        hist_txt,
        (f"The same customer has {len(others)} other alerts in the last 30 days." if len(others)
         else "No other alerts for this customer in the last 30 days."),
        f"Status: {row['status']}" + (f", assigned to {owner.iloc[0]}." if len(owner) else ", not assigned.")
        + (f" {sr[1]}" if sr else ""),
    ]
    with st.container(border=True):
        st.markdown("**Case summary**")
        st.markdown(" ".join(summary))
        st.caption("Written from this alert's recorded facts; no AI service is used and nothing leaves the app.")

    tab_why, tab_model, tab_whatif, tab_links, tab_decide = st.tabs(
        ["Rules and history", "Model explanation", "What-if analysis", "Connections", "Record decision"])

    with tab_links:
        st.subheader("How this alert connects to the customer's other activity")
        g = conn_df.tail(12)
        ink, teal, red, line = (PALETTES[THEME_MODE][k] for k in ("text", "accent", "rose", "line-strong"))
        dot = [f'digraph G {{ rankdir=LR; bgcolor="transparent"; nodesep=.25; ranksep=.6;',
               f'node [fontname="IBM Plex Sans" fontsize=11 color="{line}" fontcolor="{ink}" shape=box style=rounded];',
               f'edge [color="{line}" arrowsize=.6];',
               f'C [label="Customer\\n{row["customer_id"]}" color="{ink}" penwidth=1.6];']
        for acct in g["account_id"].dropna().unique():
            dot.append(f'"{acct}" [label="Account\\n{acct}"]; C -> "{acct}";')
        for dev in g["device_id"].dropna().unique():
            dot.append(f'"{dev}" [label="Device\\n{dev}" shape=ellipse];')
        for _, r in g.iterrows():
            me = int(r["transaction_id"]) == choice
            dot.append(f'T{int(r["transaction_id"])} [label="Txn {int(r["transaction_id"])}\\n${r["transaction_amt"]:,.0f} '
                       f'· {sim_time(r["transaction_dt"])}" color="{red if me else teal}" penwidth={2 if me else 1}'
                       + (f' fontcolor="{red}"' if me else '') + '];')
            src = f'"{r["account_id"]}"' if pd.notna(r["account_id"]) else "C"
            dot.append(f'{src} -> T{int(r["transaction_id"])};')
            if pd.notna(r["device_id"]):
                dot.append(f'"{r["device_id"]}" -> T{int(r["transaction_id"])} [style=dashed];')
        dot.append("}")
        st.graphviz_chart("\n".join(dot), width="stretch")
        st.caption(f"Red: this alert. Teal: the customer's other alerts in the last 30 days"
                   + (f" (latest 12 of {len(conn_df)})" if len(conn_df) > 12 else "")
                   + ". Solid lines: account used. Dashed lines: device used.")
        if len(others):
            status = query_live(
                "SELECT DISTINCT ON (transaction_id) transaction_id, action FROM ops_decision_log "
                "WHERE transaction_id = ANY(:ids) ORDER BY transaction_id, decided_at DESC",
                {"ids": [int(t) for t in others["transaction_id"]]})
            show = others.merge(status, on="transaction_id", how="left")
            show["when"] = show["transaction_dt"].map(sim_time)
            show["decision"] = show["action"].map(ACTIONS).fillna("No decision")
            st.dataframe(show[["transaction_id", "when", "transaction_amt", "reasons", "decision"]].iloc[::-1],
                         hide_index=True, width="stretch", column_config={
                             "transaction_id": st.column_config.NumberColumn("Txn", format="%d"), "when": "When",
                             "transaction_amt": st.column_config.NumberColumn("Amount", format="$%.2f"),
                             "reasons": "Rules fired", "decision": "Latest decision"})
            if (show["action"] == "CONFIRM_FRAUD").any():
                st.warning("Another alert from this customer was confirmed as fraud. Review this one with that in mind.")
        st.info("Limit: customer, account and device IDs were generated within each customer, so this data cannot "
                "show links across customers (for example one device used by many customers). Real fraud-ring "
                "detection would need shared identifiers.")

    with tab_why:
        left, right = st.columns(2)
        with left:
            st.subheader("Rules that created this alert")
            rules = load_rules()
            rules["fired"] = rules["rule_code"].map(lambda c: "✔ Yes" if bool(row[RULE_FLAGS[c]]) else "—")
            st.dataframe(rules[["fired", "rule_name", "rule_text"]], hide_index=True, width="stretch",
                         column_config={"fired": "Fired", "rule_name": "Rule", "rule_text": "Condition"})
            st.subheader("This transaction vs. customer history")
            st.table(pd.DataFrame({
                "Feature": ["Hours since previous transaction", "Transactions in prior 24h",
                            "Customer avg amount (prior 30 days)", "Amount z-score vs. customer"],
                "Value": [fmt(row["hours_since_previous_txn"], "{:.2f}"), fmt(row["txn_count_24h"], "{:.0f}"),
                          fmt(row["customer_avg_amt_30d"], "${:,.2f}"),
                          fmt(row["customer_amount_zscore"], "{:.2f}")],
            }))
        with right:
            st.subheader("Customer's last 30 days")
            hist = load_history(row["customer_id"], row["transaction_dt"])
            if len(hist) <= 1:
                st.info("No earlier transactions: this is a new customer.")
            else:
                hist["hours_before"] = (hist["transaction_dt"] - int(row["transaction_dt"])) / 3600.0
                hist["type"] = np.where(hist["transaction_id"] == choice, "This transaction", "Earlier")
                st.scatter_chart(hist, x="hours_before", y="transaction_amt", color="type",
                                 x_label="Hours before this transaction (0 = now)", y_label="Amount ($)")
            st.caption("Only information available at the time of the transaction is shown (point-in-time rule).")

    with tab_model:
        if not fm:
            st.info("Train the fraud model to see explanations.")
        else:
            one = queue[queue.transaction_id == choice]
            s1 = fraud_scores(one, fm)
            contrib = s1["contrib"][0]
            base_p = float(sigmoid(s1["base"]))
            sim = similar_case_rate(fm["metrics"], float(row["fraud_prob"]))
            with st.container(border=True):
                st.markdown("**How much to trust this number**")
                st.markdown(
                    f"The model estimates a **{pct(row['fraud_prob'])}** chance of fraud "
                    f"(90% model range {pct(row['prob_lo'])}–{pct(row['prob_hi'])})."
                    + (f" On test days the model had never seen, transactions it scored at a similar level turned "
                       f"out to be fraud **{pct(sim[0])}** of the time (based on {sim[1]:,} transactions)."
                       if sim else "")
                    + " It ranks cases for review; it does not prove that this transaction is fraud.")
            st.subheader("Why the model gave this probability (this alert only)")
            st.markdown(f"An average transaction in the training data scores **{pct(base_p)}**. "
                        f"Each bar shows how much one predictor moved **this transaction** from that "
                        f"average, on the log-odds scale. The bars add up to **{pct(row['fraud_prob'])}**.")
            labels = [fm["labels"][f] for f in fm["features"]]
            order = np.argsort(-np.abs(contrib))[:10]
            st.altair_chart(contribution_chart([labels[i] for i in order], contrib[order],
                                               "Contribution to this prediction (log-odds)"),
                            width="stretch")
            up = [labels[i] for i in order if contrib[i] > 0][:3]
            down = [labels[i] for i in order if contrib[i] < 0][:2]
            st.markdown("**Reading it.** "
                        + (f"The biggest upward pushes come from {', '.join(up)}. " if up else "")
                        + (f"{', '.join(down)} pulled the estimate down. " if down else "")
                        + "A bar of +0.7 roughly doubles the odds of fraud; −0.7 roughly halves them.")
            st.caption("This chart explains one prediction (local explanation). Overall importance across all "
                       "transactions is a different view, on the Fraud risk model page. " + NOT_CAUSAL
                       + " IEEE count variables C1–C14 are anonymized by the data provider and strongly "
                         "correlated with each other, so read them as a group rather than one at a time.")

    with tab_whatif:
        if not fm:
            st.info("Train the fraud model to enable what-if analysis.")
        else:
            one = queue[queue.transaction_id == choice].iloc[[0]].copy()
            st.subheader("Compare this alert with a what-if scenario")
            st.caption("The baseline is the transaction as recorded. Edit the inputs below and run the scenario; "
                       "the result is shown side by side with the baseline.")
            cold = bool(one["cold_start_flag"].iloc[0])
            std = one["customer_std_amt_30d"].iloc[0]
            hrs0 = one["hours_since_previous_txn"].iloc[0]
            avg0 = one["customer_avg_amt_30d"].iloc[0]
            ranges = fm.get("ranges")
            with st.form("fraud_whatif"):
                st.markdown("**① Transaction details** · *scenario inputs* — describe a different transaction. "
                            "These are characteristics of the case, not something the bank controls.")
                w1, w2, w3 = st.columns(3)
                amt = w1.number_input("Amount ($)", min_value=0.0, value=float(one["transaction_amt"].iloc[0]),
                                      step=10.0)
                cnt = w2.number_input("Transactions in prior 24h", min_value=0,
                                      value=int(one["txn_count_24h"].iloc[0]), step=1)
                hrs = w3.number_input("Hours since previous transaction", min_value=0.0,
                                      value=0.0 if pd.isna(hrs0) else float(hrs0), step=1.0,
                                      help="Leave at 0 for a new customer.")
                st.markdown("**② Customer history** · *fixed characteristics* — normally fixed for a given customer; "
                            "change them only to test how sensitive the prediction is.")
                w4, w5, w6 = st.columns(3)
                new_cust = w4.checkbox("New customer (no history)", value=cold)
                avg = w5.number_input("Customer avg amount, 30 days ($)", min_value=0.0,
                                      value=0.0 if pd.isna(avg0) else float(avg0), step=10.0,
                                      help="0 means no purchases in the last 30 days.")
                prior = w6.number_input("Customer's prior transaction count", min_value=0,
                                        value=int(one["prior_txn_count"].iloc[0]), step=1)
                if cold:
                    st.info("**New customer: no history.** The history fields show 0 because nothing is recorded, not "
                            "because a 0 was recorded; the model treats them as missing. Untick 'New customer' only "
                            "to test how an existing customer would score.")
                st.markdown("**③ Recorded source attributes** · *fixed* — IEEE-CIS counts, time deltas, product code "
                            "and card details stay at their recorded values.")
                st.caption("The Lead's own decision levers are the queue policy and review capacity in the "
                           "settings toolbar; this comparison explores how the model responds to a different case.")
                run = st.form_submit_button("Run scenario", type="primary")

            if run:
                zscore = ((amt - avg) / std) if (not new_cust and avg > 0 and pd.notna(std) and std > 0) else np.nan
                inp = {"new_customer": new_cust, "amount": amt, "count_24h": cnt, "hours_prev": hrs,
                       "avg_30d": avg, "prior": prior, "zscore": zscore}
                base_inp = {"amount": float(one["transaction_amt"].iloc[0]),
                            "count_24h": float(one["txn_count_24h"].iloc[0]),
                            "hours_prev": 0.0 if pd.isna(hrs0) else float(hrs0),
                            "avg_30d": 0.0 if pd.isna(avg0) else float(avg0),
                            "prior": float(one["prior_txn_count"].iloc[0])}
                errors, warnings = check_fraud_inputs(inp, ranges, base_inp)
                if errors:
                    st.session_state["fraud_whatif_result"] = {"txn": choice, "errors": errors}
                else:
                    scen = one.copy()
                    scen["transaction_amt"] = amt
                    scen["txn_count_24h"] = cnt
                    if new_cust:
                        scen[["hours_since_previous_txn", "customer_avg_amt_30d", "customer_amount_zscore"]] = np.nan
                        scen["prior_txn_count"], scen["cold_start_flag"] = 0, True
                    else:
                        scen["hours_since_previous_txn"] = hrs
                        scen["customer_avg_amt_30d"] = avg if avg > 0 else np.nan
                        scen["prior_txn_count"], scen["cold_start_flag"] = prior, False
                        scen["customer_amount_zscore"] = zscore
                    b, sc = fraud_scores(one, fm), fraud_scores(scen, fm)
                    names = [("transaction_amt", "Amount", "${:,.2f}", "scenario input"),
                             ("txn_count_24h", "Transactions in prior 24h", "{:.0f}", "scenario input"),
                             ("hours_since_previous_txn", "Hours since previous", "{:,.1f}", "scenario input"),
                             ("cold_start_flag", "New customer", "{}", "fixed characteristic"),
                             ("customer_avg_amt_30d", "Customer avg amount (30 days)", "${:,.2f}",
                              "fixed characteristic"),
                             ("prior_txn_count", "Prior transaction count", "{:,.0f}", "fixed characteristic")]
                    show = lambda v, f_, col: ("none" if pd.isna(v) else
                                               ("Yes" if v else "No") if col == "cold_start_flag" else f_.format(v))
                    rows_cmp, changes = [], []
                    for col, nm, f_, role in names:
                        a0, a1 = one[col].iloc[0], scen[col].iloc[0]
                        same = (pd.isna(a0) and pd.isna(a1)) or (not pd.isna(a0) and not pd.isna(a1) and a0 == a1)
                        chg = "—" if same else (f"{a1 - a0:+,.2f}" if col not in ("cold_start_flag",) and
                                                not pd.isna(a0) and not pd.isna(a1) else "changed")
                        rows_cmp.append({"Item": nm, "Role": role, "Baseline": show(a0, f_, col),
                                         "Scenario": show(a1, f_, col), "Difference": chg})
                        if not same:
                            changes.append((nm, show(a0, f_, col), show(a1, f_, col)))
                    pb, ps = float(b["p"][0]), float(sc["p"][0])
                    exp_b, exp_s = pb * float(one["transaction_amt"].iloc[0]), ps * amt
                    others = queue[queue.transaction_id != choice]["exposure"].sort_values(ascending=False)
                    pos_b, pos_s = int((others > exp_b).sum()) + 1, int((others > exp_s).sum()) + 1
                    cutoff = float(others.iloc[capacity - 1]) if len(others) >= capacity else 0.0
                    displaced = float(others.iloc[capacity - 1]) if len(others) >= capacity else 0.0
                    rows_cmp += [
                        {"Item": "Fraud probability", "Role": "prediction", "Baseline": pct(pb), "Scenario": pct(ps),
                         "Difference": f"{(ps - pb) * 100:+.1f} pts"},
                        {"Item": "90% model range", "Role": "prediction",
                         "Baseline": f"{pct(b['lo'][0])}–{pct(b['hi'][0])}",
                         "Scenario": f"{pct(sc['lo'][0])}–{pct(sc['hi'][0])}", "Difference": "—"},
                        {"Item": "Expected exposure (probability × amount)", "Role": "prediction",
                         "Baseline": f"${exp_b:,.2f}", "Scenario": f"${exp_s:,.2f}", "Difference": f"{exp_s - exp_b:+,.2f}"},
                        {"Item": "Rank in today's queue (expected exposure)", "Role": "decision",
                         "Baseline": f"#{pos_b} of {len(queue)}", "Scenario": f"#{pos_s} of {len(queue)}",
                         "Difference": "no change" if pos_s == pos_b else
                         f"{abs(pos_s - pos_b)} places {'lower' if pos_s > pos_b else 'higher'} priority"},
                        {"Item": f"Inside today's capacity of {capacity}", "Role": "decision",
                         "Baseline": "Yes" if pos_b <= capacity else "No",
                         "Scenario": "Yes" if pos_s <= capacity else "No", "Difference": "—"},
                    ]
                    delta = sc["contrib"][0] - b["contrib"][0]
                    labels = [fm["labels"][f] for f in fm["features"]]
                    moves = ", ".join(f"{labels[i]} ({'+' if delta[i] > 0 else '−'})"
                                      for i in np.argsort(-np.abs(delta))[:3] if abs(delta[i]) > 0.01)
                    weak = fm["metrics"].get("error_analysis", {}).get("weak_segments", [])
                    product = f"product={one['product_cd'].iloc[0]}"
                    caution = (f"Caution: the model was weaker on {product.replace('product=', 'product code ')} "
                               f"transactions in the final test." if product in weak else "")
                    res = {"txn": choice, "errors": None, "warnings": warnings, "table": rows_cmp,
                           "base": pb, "p": ps,
                           "summary": fraud_summary(changes, {"p": pb, "exp": exp_b},
                                                    {"p": ps, "lo": float(sc["lo"][0]), "hi": float(sc["hi"][0]),
                                                     "exp": exp_s},
                                                    {"pos_base": pos_b, "pos_scen": pos_s, "displaced": displaced,
                                                     "cutoff": cutoff, "moves": moves},
                                                    capacity, fm["metrics"], warnings, caution)}
                    st.session_state["fraud_whatif_result"] = res
                    st.session_state.setdefault("fraud_whatif_log", []).append({
                        "Transaction": choice,
                        "Changes": "; ".join(f"{k} {a}→{c}" for k, a, c in changes) or "none",
                        "Baseline": pct(pb), "Scenario": pct(ps), "Change (pts)": round((ps - pb) * 100, 1),
                        "Rank": f"#{pos_b} → #{pos_s}"})

            res = st.session_state.get("fraud_whatif_result")
            if res and res["txn"] == choice:
                if res.get("errors"):
                    st.error("**Scenario not run — the inputs are inconsistent:**\n\n"
                             + "\n".join(f"- {e}" for e in res["errors"]).replace("$", "\\$"))
                else:
                    rank_row, cap_row = res["table"][-2], res["table"][-1]
                    act = "reviewed today" if cap_row["Scenario"] == "Yes" else "not reviewed today"
                    take = [f"**What changed:** fraud probability {pct(res['base'])} → {pct(res['p'])}; queue rank "
                            f"{rank_row['Baseline'].split(' of ')[0]} → {rank_row['Scenario'].split(' of ')[0]}.",
                            "**Action:** " + (f"no change, still {act}." if cap_row["Baseline"] == cap_row["Scenario"]
                                              else f"changes, now {act}."),
                            (f"**⚠ Caution:** {len(res['warnings'])} input(s) are outside the range the model was "
                             "trained on, so treat this result as a rough guide." if res["warnings"] else
                             "**Reliability:** inputs are within the model's usual range. It is still a model "
                             "estimate, not proof of fraud.")]
                    (st.warning if res["warnings"] else st.success)("**Takeaway**\n\n" + "\n\n".join(take))
                    k1, k2, k3 = st.columns(3)
                    k1.metric("Baseline (as recorded)", pct(res["base"]))
                    k2.metric("Scenario", pct(res["p"]), delta=f"{(res['p'] - res['base']) * 100:+.1f} pts",
                              delta_color="inverse")
                    k3.metric("Queue rank", res["table"][-2]["Baseline"].split(" of ")[0] + " → "
                              + res["table"][-2]["Scenario"].split(" of ")[0],
                              help="Rank 1 is reviewed first; a larger number means lower priority.")
                    if res["warnings"]:
                        st.warning("**Plausibility warnings:**\n\n" + "\n".join(f"- {w}" for w in res["warnings"]).replace("$", "\\$"))
                    st.markdown("#### Baseline vs. scenario")
                    st.dataframe(pd.DataFrame(res["table"]), hide_index=True, width="stretch",
                         height=35 * (len(res["table"]) + 1) + 3)
                    with st.expander("Full scenario summary: inputs, comparison, trade-off, implication, limitations"):
                        st.info(res["summary"].replace("$", "\\$"))
            if st.session_state.get("fraud_whatif_log"):
                with st.expander("Scenarios run in this session"):
                    st.dataframe(pd.DataFrame(st.session_state["fraud_whatif_log"]), hide_index=True,
                                 width="stretch")

    with tab_decide:
        if sr:
            (st.success if sr[0] == "done" else st.warning)(sr[1])
        d_left, d_right = st.columns(2)
        with d_left:
            with st.form("decision_form", clear_on_submit=True):
                analyst = st.text_input("Analyst name", value=st.session_state.get("analyst", st.session_state["auth_user"]))
                action = st.selectbox("Action", list(ACTIONS.keys()), format_func=lambda a: ACTIONS[a])
                note = st.text_area("Note (optional)", placeholder="e.g. Customer confirmed purchase by phone")
                submitted = st.form_submit_button("Save decision", type="primary")
            if submitted:
                if not analyst.strip():
                    st.error("Enter an analyst name.")
                else:
                    st.session_state["analyst"] = analyst
                    record_decision(row, day, policy, capacity, action, analyst, note)
                    st.toast(f"Saved: {ACTIONS[action]} for transaction {choice}.")
                    st.rerun()
        with d_right:
            st.subheader("Decision history")
            log = decision_history(choice)
            if log.empty:
                st.info("No decisions recorded yet.")
            else:
                log["action"] = log["action"].map(ACTIONS)
                st.dataframe(log, hide_index=True, width="stretch")

# ============================================================
# 10. PAGE — FRAUD RISK MODEL (KPI 1)
# ============================================================
elif page == "Fraud risk model":
    ev = load_evaluation()
    page_header("KPI 1: fraud value captured", "Fraud risk model",
                "How well the fraud model ranks risk on later days, where it is weaker, and what drives it.",
                [("Logistic regression", ""), ("Evaluated on later, unseen days", "neutral")],
                art=PAGE_ART["network"] + RADAR_SVG)
    if not fm:
        st.info("Run `python3 src/modeling/evaluate_week11.py` to build the model.")
        st.stop()
    m = fm["metrics"]
    cap = pd.DataFrame(m["capture_at_capacity"])

    def cap_at(policy_prefix, k=50):
        r = cap[(cap.policy.str.startswith(policy_prefix)) & (cap.capacity == k)]
        return float(r.fraud_value_captured.iloc[0]) if len(r) else None

    cal = pd.DataFrame(m["calibration"])
    top_rate = float(cal.sort_values("mean_predicted").iloc[-1]["observed_rate"]) if len(cal) else None
    base_rate = m["split"]["test_fraud_rate"]
    ea = m.get("error_analysis", {})
    with st.container(border=True):
        st.markdown("#### How much to trust this model")
        p4, p1 = cap_at("P4"), cap_at("P1")
        bullets = []
        if p4 is not None and p1 is not None:
            bullets.append(f"On days the model never saw, reviewing the **50 alerts with the highest expected "
                           f"exposure** caught about **{p4:.0%} of fraud dollars**, compared with {p1:.0%} when "
                           f"reviewing the largest amounts first.")
        if top_rate is not None:
            bullets.append(f"Among the **10% of transactions it rated riskiest, {top_rate:.0%} were fraud** — about "
                           f"{top_rate / base_rate:.0f}× the overall rate of {base_rate:.1%}. Most high-scoring "
                           f"alerts are still legitimate, so every alert needs an analyst's review.")
        if ea.get("weak_segments"):
            bullets.append("It is **weaker for** " + ", ".join(w.replace("_", " ").replace("=", ": ")
                                                              for w in ea["weak_segments"])
                           + " — treat its ranking there with extra caution.")
        worst = ea.get("worst_days_capture_at_50") or {}
        if worst:
            wd, wv = min(worst.items(), key=lambda kv: kv[1])
            bullets.append(f"Results vary by day: on the worst test day (day {wd}) the top 50 alerts caught only "
                           f"{wv:.0%} of that day's fraud dollars, so judge the policy over many days, not one.")
        bullets.append("This is the real, tested result. The Alert queue page shows a different number: the model's "
                       "own estimate for today's alerts only, which is often higher.")
        bullets.append("Results come from public IEEE-CIS data with generated customer identities: they show "
                       "performance in this simulated setting, not proven performance at a real bank.")
        st.markdown("\n".join(f"- {x}" for x in bullets))

    st.markdown(
        "**KPI 1 — Fraud value captured at capacity:** the share of a day's fraud dollars that falls inside the "
        "alerts the team actually reviews. It measures how much loss the review effort can prevent with the same "
        "staff, and links directly to the bank's fraud losses.")
    with st.expander("Model card: predictors, their roles, algorithm and evaluation design"):
        extended = fm.get("feature_set") == "week11_extended"
        st.markdown(
            "- **Predicts:** the probability that a transaction is fraudulent, at the moment it happens.\n"
            "- **Algorithm:** logistic regression on standardized predictors — probabilities that can be checked "
            "for calibration (needed for expected exposure = probability × amount) and exact explanations for "
            "every prediction.\n"
            f"- **Evaluation design:** {m['split'].get('design', 'chronological split')}. All modeling choices were "
            f"made on the validation period; the final test ({m['split']['test_rows']:,} transactions) was run "
            f"once.\n"
            "- **Uncertainty:** 30 bootstrap refits give a 90% range for each prediction.")
        roles = pd.DataFrame([
            ["Transaction amount, transactions in prior 24h, hours since previous", "Scenario input",
             "Describe the case; editable in what-if"],
            ["New-customer flag, customer's 30-day average, prior transaction count, amount z-score",
             "Fixed characteristic", "Fixed for a given customer; editable only to test sensitivity"],
            ["IEEE-CIS counts C1–C14, time deltas D1/D15, product code, credit vs. debit"
             + (", D10–D14, purchaser email, card network" if extended else ""), "Fixed (recorded)",
             "Held at recorded values"],
            ["Queue policy, review capacity", "Decision lever", "Set by the Lead in the settings toolbar"],
        ], columns=["Variables", "Role", "How the app treats them"])
        st.dataframe(roles, hide_index=True, width="stretch")

    st.subheader("KPI 1 on the final test days")
    cap_chart = (alt.Chart(cap).mark_line(point=True)
                 .encode(x=alt.X("capacity:O", title="Review capacity (alerts per day)",
                                 axis=alt.Axis(labelAngle=0)),
                         y=alt.Y("fraud_value_captured:Q", title="Fraud value captured", axis=alt.Axis(format="%")),
                         color=alt.Color("policy:N", title="Policy",
                                         scale=alt.Scale(domain=sorted(cap["policy"].unique()),
                                                         range=CHART["policies"][:cap["policy"].nunique()]),
                                         legend=alt.Legend(orient="right", labelLimit=320)),
                         tooltip=["policy", "capacity", alt.Tooltip("fraud_value_captured:Q", format=".1%")])
                 .properties(height=340))
    st.altair_chart(cap_chart, width="stretch")
    pivot = cap.pivot(index="policy", columns="capacity", values="fraud_value_captured")
    st.dataframe(pivot.style.format("{:.1%}"), width="stretch")

    p_left, p_right = st.columns(2)
    with p_left:
        st.subheader("Model vs. baselines")
        comp = pd.DataFrame(m["comparison"]).T.rename(columns={"pr_auc": "PR-AUC", "roc_auc": "ROC-AUC",
                                                               "brier": "Brier score"})
        st.dataframe(comp.style.format("{:.3f}", na_rep="—"), width="stretch")
        st.caption(f"PR-AUC of a random ranking equals the test fraud rate ({base_rate:.3f}). "
                   "Lower Brier score means better-calibrated probabilities.")
    with p_right:
        st.subheader("Calibration")
        lim = float(max(cal["mean_predicted"].max(), cal["observed_rate"].max())) * 1.05
        diag = alt.Chart(pd.DataFrame({"x": [0, lim], "y": [0, lim]})).mark_line(strokeDash=[4, 4], color="gray") \
            .encode(x="x:Q", y="y:Q")
        pts = alt.Chart(cal).mark_line(point=True, color=CHART["accent"]).encode(
            x=alt.X("mean_predicted:Q", title="Average predicted probability", axis=alt.Axis(format="%")),
            y=alt.Y("observed_rate:Q", title="Observed fraud rate", axis=alt.Axis(format="%")),
            tooltip=[alt.Tooltip("mean_predicted:Q", format=".1%"), alt.Tooltip("observed_rate:Q", format=".1%"),
                     "n"])
        st.altair_chart((diag + pts).properties(height=260), width="stretch")
        st.caption("Each point is one tenth of test transactions. Points near the dashed line mean the "
                   "probabilities can be read at face value.")

    if ea.get("segments"):
        st.subheader("Where the model is weaker (final test)")
        seg = pd.DataFrame(ea["segments"]).rename(columns={
            "segment": "Segment", "level": "Group", "transactions": "Transactions", "fraud_rate": "Fraud rate",
            "avg_predicted": "Avg predicted", "pr_auc": "PR-AUC",
            "fraud_caught_in_top5pct": "Fraud cases in top 5%", "fraud_dollars_caught_in_top5pct":
                "Fraud $ in top 5%"})
        st.dataframe(seg.style.format({"Fraud rate": "{:.1%}", "Avg predicted": "{:.1%}", "PR-AUC": "{:.3f}",
                                       "Fraud cases in top 5%": "{:.0%}", "Fraud $ in top 5%": "{:.0%}"},
                                      na_rep="—"), hide_index=True, width="stretch")
        st.caption(f"Overall, {ea['overall_fraud_caught_in_top5pct']:.0%} of fraud cases fall in the model's top 5% "
                   f"of probabilities. Groups well below that, or where the average prediction differs from the "
                   f"actual fraud rate, are where users should rely less on the ranking.")

    st.subheader("Overall predictor importance (all test transactions)")
    imp = pd.DataFrame(m["global_importance"]).head(15)
    signed = imp["mean_abs_contribution"] * np.sign(imp["coef_per_sd"])
    st.altair_chart(contribution_chart(imp["label"].tolist(), signed.to_numpy(),
                                       "Average size of contribution (log-odds), signed by direction"),
                    width="stretch")
    st.markdown(
        f"**Reading it.** Bar length is how much a predictor moves predictions on average across all test "
        f"transactions; colour shows whether higher values go with higher or lower fraud probability. "
        f"**{imp.iloc[0]['label']}** matters most overall. This is the overall view; the contributions behind a "
        f"single alert are on the Alert investigation page.")
    st.caption(NOT_CAUSAL + " C1–C14 are anonymized and correlated, so opposite signs on related counts partly "
                            "offset each other and should be read together.")

    if ev:
        fe = ev["fraud"]
        with st.expander("Week 11 evaluation details: leakage checks, improvement attempt and selection"):
            st.markdown("**Data-leakage checks**")
            st.dataframe(pd.DataFrame(fe["leakage_checks"]).assign(
                result=lambda d: np.where(d["result"], "Pass", "Flag")), hide_index=True, width="stretch")
            st.markdown("Known caveats: " + " ".join(fe["leakage_caveats"]))
            st.markdown("**Improvement attempt (decided on the validation period)**")
            st.dataframe(pd.DataFrame(fe["development"]).drop(columns=["feature_set"]).style.format(
                {"pr_auc": "{:.3f}", "roc_auc": "{:.3f}", "brier": "{:.4f}", "captured_at_50": "{:.1%}"},
                na_rep="—"), hide_index=True, width="stretch")
            st.markdown(f"**Decision.** {fe['selection']['decision']}")
            st.markdown("**Final test (run once, after the decision)**")
            st.dataframe(pd.DataFrame(fe["final_test"]).style.format(
                {"pr_auc": "{:.3f}", "roc_auc": "{:.3f}", "brier": "{:.4f}", "captured_at_50": "{:.1%}"},
                na_rep="—"), hide_index=True, width="stretch")

# ============================================================
# 10c. PAGE — FRAUDOPS ASSISTANT (chatbot: Gemini answers from the project documents)
# ============================================================
elif page == "Ask FraudOps":
    import glob
    import re
    import urllib.request
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import linear_kernel

    @st.cache_resource(show_spinner=False)
    def rag_index():
        """Split docs/*.md and README.md into heading-sized passages and build a TF-IDF index."""
        paths = sorted(glob.glob(os.path.join(ROOT, "docs", "*.md"))) + [os.path.join(ROOT, "README.md")]
        chunks = []
        for path in paths:
            if not os.path.exists(path):
                continue
            heading, buf = os.path.basename(path), []
            for line in open(path, encoding="utf-8").read().splitlines() + ["# end"]:
                if re.match(r"^#{1,4} ", line):
                    body = "\n".join(buf).strip()
                    for i in range(0, len(body), 1200):
                        if len(body[i:i + 1400]) > 40:
                            chunks.append({"source": os.path.relpath(path, ROOT), "section": heading,
                                           "text": body[i:i + 1400]})
                    heading, buf = line.lstrip("#").strip(), []
                else:
                    buf.append(line)
        vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True,
                              token_pattern=r"(?u)\b[\w-]+\b")
        mat = vec.fit_transform([(c["section"] + " ") * 3 + c["text"] for c in chunks])  # headings count more
        return chunks, vec, mat

    def rag_search(question, k=4):
        chunks, vec, mat = rag_index()
        words = re.findall(r"[\w-]+", question.lower())
        question = question + " " + " ".join(w[:-1] for w in words if len(w) > 3 and w.endswith("s"))
        sims = linear_kernel(vec.transform([question]), mat).ravel()
        return [(chunks[i], float(sims[i])) for i in sims.argsort()[::-1][:k] if sims[i] > 0.05]

    def rag_secret(key):
        try:
            if key in st.secrets:
                return str(st.secrets[key])
        except Exception:
            pass
        return os.environ.get(key, "")

    def gemini_answer(chat, hits, api_key):
        """Send the retrieved passages, the last few chat turns and the question to Gemini; return its reply."""
        context = "\n\n".join(f"[{i + 1}] ({h['source']} · {h['section']})\n{h['text']}"
                              for i, (h, _) in enumerate(hits))
        system = ("You are FraudOps Assistant, a help chatbot inside a fraud decision-support app used by a fraud "
                  "operations lead and fraud analysts. Answer ONLY from the numbered passages and cite them like [1]. "
                  "If the passages do not contain the answer, say you don't know and suggest what to ask instead. "
                  "Use simple words and at most six sentences. Never claim causes or proof of fraud.")
        earlier = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
                   for m in chat[-7:-1]]
        while earlier and earlier[0]["role"] != "user":
            earlier.pop(0)
        contents = earlier + [{"role": "user", "parts": [{"text": f"Passages:\n{context}\n\n"
                                                                  f"Question: {chat[-1]['content']}"}]}]
        model = rag_secret("GEMINI_MODEL") or "gemini-3.5-flash-lite"
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                "generationConfig": {"maxOutputTokens": 600, "temperature": 0.2}}
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(body).encode(), headers={"x-goog-api-key": api_key, "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            out = json.loads(resp.read())
        parts = (out.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts).strip()

    page_header("AI chatbot", "FraudOps Assistant",
                "Chat about the app, its numbers and its limits. Answers come only from this project's own "
                "documents, with their sources.", [("Gemini + project documents", ""),
                                                   ("No transaction data is sent", "neutral")])
    st.markdown("""<style>
[data-testid="stBottomBlockContainer"] { padding-left: calc(224px + 3.4rem) !important; }
@media (max-width: 900px) { [data-testid="stBottomBlockContainer"] { padding-left: 1rem !important;
                                                                      padding-bottom: 100px !important; } }
</style>""", unsafe_allow_html=True)
    api_key = rag_secret("GEMINI_API_KEY")
    chat = st.session_state.setdefault("assistant_chat", [])
    c_left, c_right = st.columns([5, 1], vertical_alignment="center")
    c_left.caption("Answers by Gemini" if api_key else "Search-only mode: add GEMINI_API_KEY to the secrets for "
                                                       "written answers.")
    if c_right.button("Clear chat", width="stretch", disabled=not chat):
        chat.clear()
        st.rerun()
    suggestion = None
    if not chat:
        with st.chat_message("assistant", avatar=":material/shield:"):
            st.markdown("Hi! I'm the FraudOps Assistant. I can explain the alerts, the models, the KPIs and their "
                        "limits, using this project's own documents. Try a question:")
            suggestion = st.pills("Suggested questions", ["What does PR-AUC mean?", "Why do the queue and model "
                                  "pages show different coverage?", "How accurate is the alert volume forecast?",
                                  "Where is the fraud model weak?"], key="assistant_suggestion",
                                  label_visibility="collapsed")
    for m in chat:
        with st.chat_message(m["role"], avatar=":material/shield:" if m["role"] == "assistant" else ":material/person:"):
            st.markdown(m["content"].replace("$", "\\$"))
            if m.get("sources"):
                with st.expander(f"Sources ({len(m['sources'])})"):
                    for i, src in enumerate(m["sources"], 1):
                        st.markdown(f"**[{i}] {src['section']}** · `{src['source']}` · match {src['score']:.2f}")
                        st.caption(src["text"][:600].replace("$", "\\$") + ("…" if len(src["text"]) > 600 else ""))
    prompt = st.chat_input("Ask about alerts, models, KPIs or limits…") or suggestion
    if prompt:
        chat.append({"role": "user", "content": prompt})
        hits = rag_search(prompt)
        if not hits:
            reply = ("I couldn't find that in the project documents. Try asking about the alerts, the models, the "
                     "KPIs or the limitations.")
        elif api_key:
            try:
                with st.spinner("Thinking…"):
                    reply = gemini_answer(chat, hits, api_key) or "Gemini returned no answer. See the sources below."
            except Exception as exc:
                reply = (f"The AI service is unavailable right now ({type(exc).__name__}), so here are the closest "
                         "passages from the project documents.")
        else:
            reply = "Here are the closest passages from the project documents. Open **Sources** to read them."
        chat.append({"role": "assistant", "content": reply,
                     "sources": [{"source": h["source"], "section": h["section"], "text": h["text"], "score": sc}
                                 for h, sc in hits]})
        st.session_state.pop("assistant_suggestion", None)
        st.rerun()
    st.caption("How it works: your question is matched against the project's documents (TF-IDF search). With a key, "
               "only the retrieved passages, the recent chat and your question are sent to Gemini; no transaction or "
               "customer data is sent. The AI can still make mistakes, so every answer lists its sources.")

# ============================================================
# 11. PAGE — ALERT VOLUME FORECAST (KPI 2)
# ============================================================
else:
    ev = load_evaluation()
    page_header("KPI 2: daily alert overflow", "Alert volume forecast",
                "Tomorrow's alert load with a 90% range, the chance of overflow, and staffing scenarios.",
                [("Poisson regression", ""), (f"Capacity {capacity}", "neutral")],
                art=PAGE_ART["bars"])
    if not vm:
        st.info("Run `python3 src/modeling/evaluate_week11.py` to build the model.")
        st.stop()
    m = vm["metrics"]
    uses_lags = vm.get("feature_set") == "week11_lags"
    history = {int(k): float(v) for k, v in vm["history"].items()}
    vranges = vm.get("ranges") or volume_ranges_from_history(history)
    ea = m.get("error_analysis", {})
    busy = next((r for r in ea.get("segments", []) if r["level"] == "busy days"), None)
    busy_bias = busy["bias_actual_minus_forecast"] if busy else None
    sel = m["comparison"]["Poisson regression (selected)"]
    best_base = min((v["mae"] for k, v in m["comparison"].items() if k.startswith("Baseline")), default=None)
    with st.container(border=True):
        st.markdown("#### How much to trust this forecast")
        bullets = [f"On test days it was off by about **{sel['mae']:.0f} alerts** on average "
                   f"({sel['mape']:.0%})" + (f", compared with {best_base:.0f} for the best simple baseline."
                                              if best_base else "."),
                   f"Its **90% range contained the actual count on {m['interval_coverage_test']:.0%} of test days** — "
                   f"plan around the range, not the single number."]
        if busy_bias and busy_bias > 1:
            bullets.append(f"On the **busiest days it under-forecast by about {busy_bias:.0f} alerts**, so when "
                           f"capacity is tight use the upper end of the range.")
        bullets.append("It assumes the alerting rules and transaction mix stay as they were. After a rule change "
                       "or an unusual event, forecasts should not be relied on until the model is refit.")
        st.markdown("\n".join(f"- {x}" for x in bullets))

    st.markdown(
        "**KPI 2 — Daily alert overflow:** the number of alerts beyond the team's review capacity on a day. "
        "Forecasting it the evening before lets the Lead adjust staffing or deferral rules before the queue "
        "builds up.")
    with st.expander("Model card: predictors, their roles, algorithm and evaluation design"):
        st.markdown(
            "- **Predicts:** how many alerts the rules will create tomorrow.\n"
            "- **Algorithm:** Poisson regression with a negative-binomial 90% range "
            f"(variance ≈ {m['dispersion_phi']:.1f} × mean).\n"
            f"- **Evaluation design:** {m['split'].get('design', 'chronological split')}; final test on days "
            f"{m['split']['test_days'][0]}–{m['split']['test_days'][1]}, run once.")
        st.dataframe(pd.DataFrame([
            ["Review capacity", "Decision lever", "Set by the Lead; changes overflow, not the forecast"],
            ["Alerts yesterday, 7-day average" + (", alerts two days ago, same weekday last week" if uses_lags else ""),
             "External condition", "Scenario assumptions in what-if"],
            ["Day number and weekday", "Fixed", "Calendar; not editable"],
        ], columns=["Variables", "Role", "How the app treats them"]), hide_index=True, width="stretch")

    tp = pd.DataFrame(m["test_predictions"])
    band = alt.Chart(tp).mark_area(opacity=0.18, color=CHART["accent"]).encode(
        x=alt.X("day:Q", title="Simulated day"), y=alt.Y("lower:Q", title="Alerts"), y2="upper:Q")
    long = tp.melt(id_vars="day", value_vars=["actual", "predicted"], var_name="Series", value_name="alerts")
    long["Series"] = long["Series"].map({"actual": "Actual alerts", "predicted": "Forecast"})
    lines = alt.Chart(long).mark_line(point=True).encode(
        x="day:Q", y="alerts:Q", color=alt.Color("Series:N", legend=alt.Legend(orient="bottom", title=None),
                                                 scale=alt.Scale(domain=["Actual alerts", "Forecast"],
                                                                 range=[CHART["ink"], CHART["accent"]])),
        tooltip=["day", "Series", alt.Tooltip("alerts:Q", format=".0f")])
    cap_rule = alt.Chart(pd.DataFrame({"y": [capacity]})).mark_rule(strokeDash=[6, 4], color=CHART["red"]) \
        .encode(y="y:Q")
    st.subheader("Forecast vs. actual on the final test days")
    st.altair_chart((band + lines + cap_rule).properties(height=300), width="stretch")
    st.caption(f"Shaded band: 90% prediction range. Red dashed line: your capacity of {capacity}.")

    a_left, a_right = st.columns(2)
    with a_left:
        st.subheader("Model vs. baselines")
        comp = pd.DataFrame(m["comparison"]).T.rename(columns={"mae": "Avg error (alerts)", "mape": "Avg % error"})
        st.dataframe(comp.style.format({"Avg error (alerts)": "{:.1f}", "Avg % error": "{:.1%}"}),
                     width="stretch")
    with a_right:
        st.subheader("KPI 2 on test days")
        ov = pd.DataFrame(m["overflow_kpi"]).rename(columns={
            "capacity": "Capacity", "actual_overflow_days": "Actual overflow days",
            "predicted_overflow_days_p_over_50pct": "Predicted overflow days",
            "overflow_day_accuracy": "Overflow-day accuracy", "missed_overflow_days": "Missed overflow days",
            "false_alarm_days": "False alarms", "avg_actual_overflow_alerts": "Avg actual overflow",
            "avg_predicted_overflow_alerts": "Avg predicted overflow"})
        st.dataframe(ov.style.format({"Overflow-day accuracy": "{:.0%}", "Avg actual overflow": "{:.1f}",
                                      "Avg predicted overflow": "{:.1f}"}), hide_index=True, width="stretch")
    if ea.get("segments"):
        st.subheader("Where the forecast is weaker (final test)")
        st.dataframe(pd.DataFrame(ea["segments"]).rename(columns={
            "segment": "Segment", "level": "Group", "days": "Days", "avg_alerts": "Avg alerts", "mae": "Avg error",
            "bias_actual_minus_forecast": "Actual − forecast", "coverage_90": "Inside 90% range"}).style.format(
            {"Avg alerts": "{:.0f}", "Avg error": "{:.1f}", "Actual − forecast": "{:+.1f}",
             "Inside 90% range": "{:.0%}"}), hide_index=True, width="stretch")
        st.caption("Positive 'Actual − forecast' means the model under-forecast that group of days.")

    st.subheader("Overall predictor importance (all test days)")
    imp = pd.DataFrame(m["global_importance"])
    signed = imp["mean_abs_contribution"] * np.sign(imp["coef"])
    st.altair_chart(contribution_chart(imp["label"].tolist(), signed.to_numpy(),
                                       "Average size of contribution (log scale), signed by direction"),
                    width="stretch")
    st.caption("Overall importance across test days; the forecast below shows contributions for one day. "
               + NOT_CAUSAL)

    if ev:
        ve = ev["volume"]
        with st.expander("Week 11 evaluation details: leakage checks, improvement attempt and selection"):
            st.dataframe(pd.DataFrame(ve["leakage_checks"]).assign(
                result=lambda d: np.where(d["result"], "Pass", "Flag")), hide_index=True, width="stretch")
            st.markdown("Known caveats: " + " ".join(ve["leakage_caveats"]))
            st.dataframe(pd.DataFrame(ve["development"]).drop(columns=["feature_set"]).style.format(
                {"mae": "{:.1f}", "mape": "{:.1%}", "coverage_90": "{:.0%}"}, na_rep="—"),
                hide_index=True, width="stretch")
            st.markdown(f"**Decision.** {ve['selection']['decision']}")
            st.dataframe(pd.DataFrame(ve["final_test"]).style.format(
                {"mae": "{:.1f}", "mape": "{:.1%}", "coverage_90": "{:.0%}"}, na_rep="—"),
                hide_index=True, width="stretch")

    st.divider()
    st.subheader("Forecast a day and compare a staffing scenario")
    last = max(history)
    fday = st.selectbox("Forecast for", list(range(min(history) + 7, last + 2))[::-1],
                        format_func=lambda d: f"Day {d}" + (" (next day after the data)" if d > last else ""))
    inp0 = volume_lags(history, fday)
    base = volume_forecast(vm, inp0, fday, capacity)
    b1, b2, b3, b4 = st.columns(4)
    b1.metric("Baseline forecast", f"{base['mu']:.0f} alerts")
    b2.metric("90% range", f"{base['lo']:.0f} – {base['hi']:.0f}")
    b3.metric(f"Chance of exceeding {capacity}", pct(base["p_over"]))
    b4.metric("Expected overflow", f"{base['exp_over']:.0f} alerts")
    if fday in history:
        st.caption(f"Actual alerts on Day {fday}: {history[fday]:.0f}.")
    vlabels = [vm["labels"][f] for f in vm["features"]]
    nz = [i for i in range(len(vlabels)) if abs(base["contrib"][i]) > 1e-6]
    effects = (np.exp(base["contrib"][nz]) - 1) * 100
    st.altair_chart(contribution_chart([vlabels[i] for i in nz], effects,
                                       "Effect on this forecast vs. an average day (%)"),
                    width="stretch")
    st.caption("Contributions to this one forecast (local). Each bar is the percentage by which a predictor "
               "raises or lowers the forecast relative to an average training day; effects multiply.")

    with st.form("volume_whatif"):
        st.markdown("**① Decision lever** · *you control this*")
        cap_s = st.number_input("Review capacity (alerts the team can review)", min_value=1,
                                value=int(capacity), step=5)
        st.markdown("**② External conditions** · *scenario assumptions — the Lead cannot set these*")
        v1, v2, v3, v4 = st.columns(4)
        lag1_s = v1.number_input("Alerts yesterday", min_value=0, value=int(round(inp0["lag1"])), step=5)
        lag7_s = v2.number_input("Average alerts, previous 7 days", min_value=0.0,
                                 value=round(float(inp0["lag7_mean"]), 1), step=5.0)
        lag2_s = v3.number_input("Alerts two days ago", min_value=0, value=int(round(inp0["lag2"])), step=5,
                                 disabled=not uses_lags, help=None if uses_lags else "Not used by the current model.")
        lag7d_s = v4.number_input("Alerts same weekday last week", min_value=0, value=int(round(inp0["lag7"])),
                                  step=5, disabled=not uses_lags,
                                  help=None if uses_lags else "Not used by the current model.")
        st.caption(f"③ Fixed: the calendar day (Day {fday}, simulated weekday {fday % 7}) and the trend.")
        run_v = st.form_submit_button("Run scenario", type="primary")
    if run_v:
        if abs(lag7_s - inp0["lag7_mean"]) < 0.05:  # the field shows one decimal; treat as unchanged
            lag7_s = inp0["lag7_mean"]
        inp1 = {"lag1": float(lag1_s), "lag7_mean": float(lag7_s),
                "lag2": float(lag2_s) if uses_lags else inp0["lag2"],
                "lag7": float(lag7d_s) if uses_lags else inp0["lag7"]}
        errors, warnings = check_volume_inputs(inp1, int(cap_s), vranges, uses_lags, inp0)
        if errors:
            st.session_state["volume_whatif_result"] = {"day": fday, "errors": errors}
        else:
            new = volume_forecast(vm, inp1, fday, int(cap_s))
            base_c = volume_forecast(vm, inp0, fday, capacity)
            base_c["exp_over_newcap_base"] = volume_forecast(vm, inp1, fday, capacity)["exp_over"]
            items = [("Review capacity", "decision lever", capacity, int(cap_s), "{:,.0f}"),
                     ("Alerts yesterday", "external condition", inp0["lag1"], inp1["lag1"], "{:,.0f}"),
                     ("Average alerts, previous 7 days", "external condition", inp0["lag7_mean"], inp1["lag7_mean"],
                      "{:,.1f}")]
            if uses_lags:
                items += [("Alerts two days ago", "external condition", inp0["lag2"], inp1["lag2"], "{:,.0f}"),
                          ("Alerts same weekday last week", "external condition", inp0["lag7"], inp1["lag7"],
                           "{:,.0f}")]
            table = [{"Item": n, "Role": r, "Baseline": f_.format(a0), "Scenario": f_.format(a1),
                      "Difference": "—" if a0 == a1 else f"{a1 - a0:+,.1f}"} for n, r, a0, a1, f_ in items]
            changes = [(n, f_.format(a0), f_.format(a1)) for n, r, a0, a1, f_ in items if a0 != a1]
            table += [
                {"Item": "Forecast alerts", "Role": "prediction", "Baseline": f"{base_c['mu']:.0f}",
                 "Scenario": f"{new['mu']:.0f}", "Difference": f"{new['mu'] - base_c['mu']:+.0f}"},
                {"Item": "90% range", "Role": "prediction", "Baseline": f"{base_c['lo']:.0f}–{base_c['hi']:.0f}",
                 "Scenario": f"{new['lo']:.0f}–{new['hi']:.0f}", "Difference": "—"},
                {"Item": "Chance of overflow", "Role": "KPI 2", "Baseline": pct(base_c["p_over"]),
                 "Scenario": pct(new["p_over"]), "Difference": f"{(new['p_over'] - base_c['p_over']) * 100:+.1f} pts"},
                {"Item": "Expected alerts beyond capacity", "Role": "KPI 2", "Baseline": f"{base_c['exp_over']:.0f}",
                 "Scenario": f"{new['exp_over']:.0f}", "Difference": f"{new['exp_over'] - base_c['exp_over']:+.0f}"},
            ]
            st.session_state["volume_whatif_result"] = {
                "day": fday, "errors": None, "warnings": warnings, "table": table, "new": new, "base": base_c,
                "summary": volume_summary(changes, base_c, new, capacity, int(cap_s), m, warnings, busy_bias)}
            st.session_state.setdefault("volume_whatif_log", []).append({
                "Day": fday, "Changes": "; ".join(f"{k} {a}→{c}" for k, a, c in changes) or "none",
                "Baseline": round(base_c["mu"]), "Scenario": round(new["mu"]),
                "Overflow chance": pct(new["p_over"])})
    res = st.session_state.get("volume_whatif_result")
    if res and res["day"] == fday:
        if res.get("errors"):
            st.error("**Scenario not run — the inputs are inconsistent:**\n\n"
                     + "\n".join(f"- {e}" for e in res["errors"]).replace("$", "\\$"))
        else:
            k1, k2, k3 = st.columns(3)
            k1.metric("Baseline forecast", f"{res['base']['mu']:.0f} alerts")
            k2.metric("Scenario forecast", f"{res['new']['mu']:.0f} alerts",
                      delta=f"{res['new']['mu'] - res['base']['mu']:+.0f}", delta_color="inverse")
            k3.metric("Scenario chance of overflow", pct(res["new"]["p_over"]),
                      delta=f"{(res['new']['p_over'] - res['base']['p_over']) * 100:+.1f} pts", delta_color="inverse")
            if res["warnings"]:
                st.warning("**Plausibility warnings:**\n\n" + "\n".join(f"- {w}" for w in res["warnings"]).replace("$", "\\$"))
            st.markdown("#### Baseline vs. scenario")
            st.dataframe(pd.DataFrame(res["table"]), hide_index=True, width="stretch",
                         height=35 * (len(res["table"]) + 1) + 3)
            st.markdown("#### Scenario summary")
            st.info(res["summary"].replace("$", "\\$"))
    if st.session_state.get("volume_whatif_log"):
        with st.expander("Scenarios run in this session"):
            st.dataframe(pd.DataFrame(st.session_state["volume_whatif_log"]), hide_index=True,
                         width="stretch")

# ============================================================
# 12. FOOTER
# ============================================================
st.markdown(
    '<div class="site-footer"><div><b>FraudOps</b>, a prototype decision-support tool for a '
    'Fraud Operations Lead.</div><div>Data: public IEEE-CIS transactions with generated customer, account and device '
    'identities. Results are model-based, not guarantees.</div></div>', unsafe_allow_html=True)
