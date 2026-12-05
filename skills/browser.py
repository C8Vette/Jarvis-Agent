import os
import webbrowser
from urllib.parse import quote_plus

from core.config import load_device_config
from core.persona import line

def open_website(name_or_url: str) -> str:
    config = load_device_config()
    websites = config.get("websites", {})

    url = websites.get(name_or_url.lower(), name_or_url)

    if not url.startswith("http"):
        url = "https://" + url

    _open_url(url)
    return line("opened_site", url=name_or_url.strip())


def _open_url(url: str) -> None:
    if not webbrowser.open(url, new=2):
        os.startfile(url)


def search_web(query: str) -> str:
    _open_url(f"https://www.google.com/search?q={quote_plus(query)}")
    return line("searched", query=query.strip())


def search_youtube(query: str) -> str:
    _open_url(f"https://www.youtube.com/results?search_query={quote_plus(query)}")
    return line("searched", query=query.strip())
