"""Stylesheet for the Streamlit dashboard: graphite chrome, white content.

Colours shared with Streamlit's own widgets live in ``.streamlit/config.toml``;
keep the two in step. ``.st-key-*`` classes come from ``st.container(key=...)``
and from widget keys.
"""

CSS = """
<style>
:root {
  --ea-card: #FFFFFF;
  --ea-canvas: #F8FAFC;
  --ea-line: #D4D4D8;
  --ea-line-soft: #E4E4E7;
  --ea-text: #18181B;
  --ea-muted: #52525B;
  --ea-chrome: #111315;
  --ea-chrome-raised: #18181B;
  --ea-chrome-line: #27272A;
  --ea-chrome-edge: #3F3F46;
  --ea-chrome-text: #F4F4F5;
  --ea-chrome-muted: #A1A1AA;
  --ea-accent: #0F766E;
  --ea-accent-on-dark: #10B981;
  --ea-bar: 4.25rem;
}
[data-testid="stMainBlockContainer"] { max-width: 1240px; padding-top: 0; }

/* Streamlit's own header floats over the top bar; let clicks through it. */
[data-testid="stHeader"] { background: transparent; pointer-events: none; }
[data-testid="stHeader"] button { pointer-events: auto; color: var(--ea-chrome-text); }
[data-testid="stHeader"] button svg, [data-testid="stHeader"] button span { color: var(--ea-chrome-text); }
/* Streamlit Cloud's "Fork" buttons would cover the New chat button. */
[data-testid="stStatusWidget"], [data-testid="stToolbarActions"] { display: none; }

/* Sticky top bar. The shadow and clip-path stretch it across the page. */
[data-testid="stLayoutWrapper"]:has(> .st-key-topbar) { position: sticky; top: 0; z-index: 100; margin-bottom: .75rem; }
.st-key-topbar {
  background: var(--ea-chrome); min-height: var(--ea-bar); justify-content: center;
  box-shadow: 0 0 0 100vmax var(--ea-chrome); clip-path: inset(0 -100vmax);
}
.st-key-topbar [data-testid="stHorizontalBlock"] { flex-wrap: nowrap; }
.st-key-topbar [data-testid="stColumn"] { min-width: 0; }
.st-key-topbar [data-testid="stColumn"]:last-child { flex: 0 0 auto; width: auto; }
.ea-brand { display: flex; align-items: center; flex-wrap: wrap; gap: .35rem .6rem; }
.ea-brand h1 { font-size: 1.25rem; font-weight: 650; letter-spacing: -.01em; margin: 0 .4rem 0 0; padding: 0; color: var(--ea-chrome-text); }
.ea-pill {
  border: 1px solid var(--ea-chrome-edge); border-radius: 6px; padding: .1rem .55rem;
  font-size: .8rem; white-space: nowrap; color: var(--ea-chrome-text); background: var(--ea-chrome-raised);
  font-variant-numeric: tabular-nums;
}
[data-testid="stApp"]:has([data-testid="stExpandSidebarButton"]) .ea-brand { padding-left: 2.25rem; }
.st-key-new_chat { margin-left: auto; align-self: flex-end; }
.st-key-new_chat button { background: var(--ea-chrome-raised); border: 1px solid var(--ea-chrome-edge); color: var(--ea-chrome-text); white-space: nowrap; }
.st-key-new_chat button:hover, .st-key-new_chat button:active { background: var(--ea-chrome-line); border-color: #52525B; color: #FFF; }

/* Password page */
.st-key-signin { max-width: 26rem; margin: 18vh auto 0; }

/* Sidebar navigation */
[data-testid="stSidebar"] { border-right: 1px solid var(--ea-chrome-line); }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color: var(--ea-chrome-muted); opacity: 1; }
.st-key-section [role="radiogroup"] { gap: .25rem; width: 100%; }
.st-key-section, .st-key-section [data-testid="stRadio"] { width: 100%; }
.st-key-section [role="radiogroup"] > div { width: 100%; padding: .45rem .7rem; border-radius: 8px; border: 1px solid transparent; }
.st-key-section [role="radiogroup"] > div:hover { background: var(--ea-chrome-raised); }
.st-key-section [role="radiogroup"] > div:has(input:checked) { background: var(--ea-chrome-line); border-color: var(--ea-chrome-edge); }

/* Headings */
[data-testid="stMain"] h2 { font-size: 1.25rem !important; font-weight: 600 !important; padding: 0 0 .25rem !important; }
[data-testid="stMain"] h3 { font-size: 1.02rem !important; font-weight: 600 !important; padding: 0 0 .15rem !important; }

/* Cards */
[class*="st-key-card_"], [class*="st-key-turn_"], .st-key-panel,
[data-testid="stMain"] [data-testid="stForm"], [data-testid="stMain"] [data-testid="stMetric"] {
  background: var(--ea-card); border: 1px solid var(--ea-line); border-radius: 10px; padding: 1.15rem 1.25rem;
}
[data-testid="stMain"] [data-testid="stExpander"] details { background: var(--ea-card); }
[data-testid="stMetricLabel"] { color: var(--ea-muted); }
[data-testid="stMetricValue"] { font-size: 1.5rem; font-weight: 600; font-variant-numeric: tabular-nums; }

/* Chat turns: questions are inset, replies use the full width. */
[class*="st-key-turn_"] { gap: .65rem; }
[class*="st-key-turn_user"] { width: 85%; margin-left: auto; padding-block: .85rem; }
.ea-meta { display: flex; justify-content: space-between; gap: 1rem; font-size: .8rem; color: var(--ea-muted); font-variant-numeric: tabular-nums; }
.ea-meta b { color: var(--ea-text); font-weight: 600; }
.ea-usertext { white-space: pre-wrap; overflow-wrap: anywhere; color: var(--ea-text); }

/* Source chips and the follow-up block */
.ea-chips { display: flex; flex-wrap: wrap; align-items: center; gap: .4rem; font-size: .82rem; color: var(--ea-muted); }
.ea-chip { border: 1px solid var(--ea-line); background: var(--ea-canvas); color: var(--ea-text); border-radius: 6px; padding: .1rem .5rem; overflow-wrap: anywhere; }
.ea-next { background: var(--ea-canvas); border: 1px solid var(--ea-line-soft); border-radius: 8px; padding: .75rem .9rem; font-size: .92rem; color: var(--ea-text); }
.ea-next p { margin: .15rem 0 0; color: var(--ea-muted); }

/* Right-hand panel */
.ea-panel h4 { font-size: .9rem; font-weight: 600; margin: 0 0 .35rem; padding: 0; color: var(--ea-text); }
.ea-panel dl { margin: 0 !important; padding: 0 !important; }
.ea-panel dl > div { display: flex; justify-content: space-between; gap: 1rem; margin: 0; padding: .35rem 0; border-top: 1px solid var(--ea-line-soft); font-size: .86rem; }
.ea-panel dt { color: var(--ea-muted); flex: none; margin: 0; font-weight: 400; }
.ea-panel dd { margin: 0 !important; text-align: right; overflow-wrap: anywhere; min-width: 0; color: var(--ea-text); font-variant-numeric: tabular-nums; }

/* Online / Offline */
.ea-status { display: inline-flex; align-items: center; gap: .4rem; font-weight: 600; }
.ea-status::before { content: ""; width: .5rem; height: .5rem; border-radius: 50%; background: currentColor; }
.ea-online { color: var(--ea-accent); }
.ea-offline { color: #B91C1C; }
.ea-pill.ea-online { color: var(--ea-accent-on-dark); }
.ea-pill.ea-offline { color: #F87171; }

/* Focus */
[data-testid="stMain"] button:focus-visible { outline: 2px solid var(--ea-accent); outline-offset: 2px; box-shadow: none; }
.st-key-topbar button:focus-visible { outline-color: var(--ea-accent-on-dark); }
[data-testid="stChatInput"] > div { background: var(--ea-card); }
[data-testid="stChatInput"] > div:focus-within,
[data-testid="stMain"] [data-baseweb="input"]:focus-within,
[data-testid="stMain"] [data-baseweb="textarea"]:focus-within { border-color: var(--ea-accent) !important; }

/* Keep the panel in view while a long lesson scrolls. */
@media (min-width: 1051px) {
  [data-testid="stColumn"]:has(> [data-testid="stVerticalBlock"] .st-key-panel) { position: sticky; top: calc(var(--ea-bar) + 1rem); align-self: flex-start; }
}

/* Stack the panel under the workspace before the columns get cramped. */
@media (max-width: 1050px) {
  .st-key-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] { flex-direction: column; }
  .st-key-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { width: 100%; flex: 1 1 auto; min-width: 0; }
}
@media (max-width: 640px) {
  .ea-mode { display: none; }
  [class*="st-key-turn_user"] { width: 94%; }
}
</style>
"""
