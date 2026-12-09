"""Import visible color swatches from public 21st themes; exports have no network dependency."""
from html.parser import HTMLParser
from http.client import HTTPSConnection
import math
import re

LAYOUTS = ("Editorial", "Sleeve", "Index")
MODES = ("light", "dark")
PUBLIC = "https://21st.dev/"
SOURCE = re.compile(r"https://21st\.dev/(@[a-zA-Z0-9_-]{1,64}/themes/[a-zA-Z0-9_-]{1,100})/?")
THEMES = [PUBLIC + "@serafimcloud/themes/" + name for name in
          ("vintage-paper", "sage-garden", "graphite-mono")]
ROLES = {"bg": "background", "ink": "foreground", "panel": "card", "muted": "muted-foreground",
         "line": "border", "accent": "primary", "on": "primary-foreground"}
HEX = re.compile(r"#[0-9a-fA-F]{6}")
OKLCH = re.compile(r"oklch\((\d*\.?\d+)\s+(\d*\.?\d+)\s+(\d*\.?\d+)\)")


def supported(value):
    if not isinstance(value, str):
        return False
    if HEX.fullmatch(value):
        return True
    match = OKLCH.fullmatch(value)
    if not match:
        return False
    light, chroma, hue = map(float, match.groups())
    return 0 <= light <= 1 and 0 <= chroma <= .5 and 0 <= hue <= 360


def validate_design(design):
    if not isinstance(design, dict) or set(design) != {"layout", "palette"} or design["layout"] not in LAYOUTS:
        raise ValueError("Unsupported site layout.")
    p = design["palette"]
    if p is None:
        return
    if (not isinstance(p, dict) or set(p) != {"source", "mode", "colors"}
            or not isinstance(p["source"], str) or not SOURCE.fullmatch(p["source"])
            or p["mode"] not in MODES or not isinstance(p["colors"], dict)
            or set(p["colors"]) != set(ROLES) or not all(supported(v) for v in p["colors"].values())):
        raise ValueError("The selected palette is incomplete or unsupported.")
    display_colors(p)


class Swatches(HTMLParser):
    """Read the public Light/Dark heading and the list immediately following it."""
    def __init__(self):
        super().__init__()
        self.heading = self.mode = self.item = None
        self.listing = False
        self.colors = {mode: {} for mode in MODES}

    def handle_starttag(self, tag, attrs):
        if tag.startswith("h") and tag in ("h1", "h2", "h3", "h4"):
            self.mode = None
        if tag == "h3":
            self.heading = []
        elif tag == "ul" and self.mode:
            self.listing = True
        elif tag == "li" and self.listing:
            self.item = []

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        if self.item is not None:
            self.item.append(data)

    def handle_endtag(self, tag):
        if tag == "h3" and self.heading is not None:
            heading = "".join(self.heading).strip().lower()
            self.mode = heading if heading in MODES else None
            self.heading = None
        elif tag == "li" and self.item is not None:
            text = "".join(self.item).strip()
            match = re.fullmatch(r"--([a-z-]+)\s*(#.*|oklch\(.*\))", text)
            if match and self.mode and supported(match[2]):
                self.colors[self.mode][match[1]] = match[2]
            self.item = None
        elif tag == "ul" and self.listing:
            self.listing = False
            self.mode = None


def fetch_palette(url, mode):
    match = SOURCE.fullmatch(url.strip())
    if not match or mode not in MODES:
        raise ValueError("Use a public 21st.dev/@author/themes/name link and select light or dark.")
    path = match[1]
    conn = HTTPSConnection("21st.dev", timeout=10)
    try:
        conn.request("GET", "/" + path, headers={"Accept": "text/html", "User-Agent": "VANCE-SiteStudio/1.0"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"21st.dev returned HTTP {response.status}. Select another public theme.")
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError("Theme page exceeds the import limit.")
    finally:
        conn.close()
    parser = Swatches()
    parser.feed(body.decode("utf8"))
    parser.close()
    values = parser.colors[mode]
    if not all(name in values for name in ROLES.values()):
        raise ValueError("This page has no complete supported palette in that mode.")
    return {"source": PUBLIC + path, "mode": mode, "colors": {key: values[name] for key, name in ROLES.items()}}


def brief_theme(brief):
    """A pasted public theme may decorate a full brief or stand alone as a revision."""
    tokens = re.findall(r"https://21st\.dev/@[^\s<>]+", brief)
    if not tokens:
        return None
    urls = {token.rstrip(".,!?)") for token in tokens}
    if len(urls) != 1 or not SOURCE.fullmatch(next(iter(urls))):
        raise ValueError("Paste one public 21st.dev/@author/themes/name URL.")
    url = urls.pop()
    modes = set(re.findall(r"\b(light|dark)\s+mode\b", brief.lower()))
    if len(modes) > 1:
        raise ValueError("Choose either light mode or dark mode for the theme.")
    residual = brief.replace(url, " ")
    residual = re.sub(r"\b(?:please|apply|use|this|the|theme|palette|colors|in|mode|dark|light|from)\b",
                      " ", residual, flags=re.I)
    return url, next(iter(modes), "light"), not residual.strip(" \t\r\n.,!():")


def describe(design):
    if not design:
        return "Editorial · Site colors"
    palette = design["palette"]
    if palette is None:
        return design["layout"] + " · Site colors"
    return f"{design['layout']} · {palette['source'].split('/')[-1]} ({palette['mode']})"


def luminance(color):
    if HEX.fullmatch(color):
        srgb = [int(color[index:index+2], 16) / 255 for index in (1, 3, 5)]
        linear = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in srgb]
    else:
        light, chroma, hue = map(float, OKLCH.fullmatch(color).groups())
        a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
        # OKLab to linear sRGB, clipped to the display gamut.
        l = (light + .3963377774*a + .2158037573*b)**3
        m = (light - .1055613458*a - .0638541728*b)**3
        s = (light - .0894841775*a - 1.291485548*b)**3
        linear = [4.0767416621*l - 3.3077115913*m + .2309699292*s,
                  -1.2684380046*l + 2.6097574011*m - .3413193965*s,
                  -.0041960863*l - .7034186147*m + 1.707614701*s]
    return sum(weight * max(0, min(1,c)) for weight,c in zip((.2126,.7152,.0722), linear))


def readable(foreground, backgrounds, fallback):
    def score(color):
        lum = luminance(color)
        return min((max(lum,b)+.05)/(min(lum,b)+.05) for b in map(luminance, backgrounds))
    for candidate in (foreground, fallback, "#000000", "#ffffff"):
        if score(candidate) >= 4.5:
            return candidate
    raise ValueError("The imported theme cannot provide readable text across its surfaces.")


def display_colors(palette):
    colors = palette["colors"].copy()
    surfaces = (colors["bg"], colors["panel"])
    colors["ink"] = readable(colors["ink"], surfaces, colors["ink"])
    colors["muted"] = readable(colors["muted"], surfaces, colors["ink"])
    colors["on"] = readable(colors["on"], [colors["accent"]], colors["ink"])
    colors["price"] = readable(colors["accent"], [colors["panel"]], colors["ink"])
    return colors
