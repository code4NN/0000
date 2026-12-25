"""A tiny sample web browser built with Streamlit and requests."""

from html import escape
from urllib.parse import urldefrag, urljoin, urlparse

import requests
import streamlit as st
from bs4 import BeautifulSoup

HOME = "https://en.wikipedia.org/wiki/Web_browser"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; StreamlitSampleBrowser/1.0)",
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
}


# ---------- fetching and parsing ----------

def normalize(url: str) -> str:
    url = url.strip()
    if url and "://" not in url:
        url = "https://" + url
    return url


def site(url: str) -> str:
    """Host used to decide whether a link stays on the same site."""
    return (urlparse(url).hostname or "").removeprefix("www.")


@st.cache_data(ttl=300, max_entries=50, show_spinner="Loading page...")
def fetch(url: str) -> dict:
    resp = requests.get(url, headers=HEADERS, timeout=15)
    return {
        "url": resp.url,  # final address, after redirects
        "status": resp.status_code,
        "type": resp.headers.get("Content-Type", "text/html"),
        "charset": requests.utils.get_encoding_from_headers(resp.headers)
        if "charset" in resp.headers.get("Content-Type", "").lower()
        else None,
        "body": resp.content,
    }


def parse(page: dict) -> tuple[str, str, dict, dict]:
    """Return (title, html to render, same-site links, other links)."""
    soup = BeautifulSoup(page["body"], "html.parser", from_encoding=page["charset"])
    title = soup.title.get_text(strip=True) if soup.title else ""

    # A page may declare its own <base>; otherwise links resolve from its URL.
    old_base = soup.find("base", href=True)
    base_url = urljoin(page["url"], old_base["href"]) if old_base else page["url"]

    same, other = {}, {}
    for a in soup.find_all("a", href=True):
        try:
            link = urldefrag(urljoin(base_url, a["href"].strip())).url
            parts = urlparse(link)
            host = parts.hostname
        except ValueError:  # malformed href
            continue
        if parts.scheme not in ("http", "https") or not host:
            continue
        if link == urldefrag(page["url"]).url:
            continue
        text = " ".join(a.get_text(" ", strip=True).split())
        group = same if site(link) == site(page["url"]) else other
        group[link] = group.get(link) or text

    # Make relative images/styles load, and open clicked links in a new tab.
    for tag in soup.find_all("base"):
        tag.decompose()
    for tag in soup.find_all("meta", attrs={"http-equiv": True}):
        if tag["http-equiv"].lower() == "content-security-policy":
            tag.decompose()
    base = soup.new_tag("base", href=base_url, target="_blank")
    if soup.head:
        soup.head.insert(0, base)
    else:
        (soup.html or soup).insert(0, base)
    return title, str(soup), same, other


def render(html: str, height: int) -> None:
    # st.iframe gives its content same-origin access to this app, so the
    # untrusted page goes in an inner iframe sandboxed without that access.
    st.iframe(
        "<style>html,body{margin:0;height:100%;overflow:hidden}"
        "iframe{border:0;width:100%;height:100%;display:block;background:#fff}</style>"
        '<iframe sandbox="allow-scripts allow-forms allow-popups '
        'allow-popups-to-escape-sandbox" '
        f'srcdoc="{escape(html, quote=True)}"></iframe>',
        height=height,
    )


# ---------- navigation (all run as widget callbacks) ----------

def go_to(url: str) -> None:
    s = st.session_state
    url = normalize(url)
    if url and url != s.history[s.pos]:
        s.history = s.history[: s.pos + 1] + [url]  # drops the forward pages
        s.pos += 1
    s.address = s.history[s.pos]


def step(delta: int) -> None:
    s = st.session_state
    s.pos = min(max(s.pos + delta, 0), len(s.history) - 1)
    s.address = s.history[s.pos]


def link_selector(label: str, links: dict, key: str) -> None:
    def show(link: str) -> str:
        return f"{links[link][:80]} - {link}" if links.get(link) else link

    # The key includes the history position, so each page gets a fresh selector.
    key = f"{key}_{st.session_state.pos}_{st.session_state.history[st.session_state.pos]}"
    st.selectbox(
        f"{label} ({len(links)})",
        list(links),
        index=None,
        format_func=show,
        placeholder="Choose a link to open" if links else "No links found",
        disabled=not links,
        key=key,
        on_change=lambda: go_to(st.session_state[key] or ""),
    )


# ---------- page ----------

st.set_page_config(page_title="Sample Browser", page_icon="🌐", layout="wide")

s = st.session_state
if "history" not in s:
    s.history, s.pos, s.address = [HOME], 0, HOME

back, forward, reload_, address, go = st.columns(
    [1, 1, 1, 12, 1.5], vertical_alignment="bottom"
)
back.button("←", help="Back", on_click=step, args=(-1,),
            disabled=s.pos == 0, width="stretch")
forward.button("→", help="Forward", on_click=step, args=(1,),
               disabled=s.pos >= len(s.history) - 1, width="stretch")
reload_.button("↻", help="Reload", width="stretch",
               on_click=lambda: fetch.clear(s.history[s.pos]))
address.text_input("URL", key="address", on_change=lambda: go_to(s.address))
go.button("Go", type="primary", width="stretch", on_click=lambda: go_to(s.address))

height = st.slider("Page height (px)", 200, 2000, 600, step=50)

try:
    page = fetch(s.history[s.pos])
except (requests.RequestException, ValueError) as err:
    st.error(f"Could not load {s.history[s.pos]}: {err}")
    st.stop()

if page["status"] >= 400:
    st.warning(f"The site answered with HTTP {page['status']}.")

if "html" not in page["type"].lower():
    st.info(f"This is not a web page ({page['type']}), so it can't be shown here.")
    st.stop()

title, html, same_site, other_sites = parse(page)
st.caption(f"{title or 'Untitled'} · {page['url']}")
render(html, height)

left, right = st.columns(2)
with left:
    link_selector("Same-site links", same_site, "same")
with right:
    link_selector("Other-site links", other_sites, "other")
