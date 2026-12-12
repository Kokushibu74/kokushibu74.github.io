#!/usr/bin/env python3
"""Build a larger, deduplicated news feed from public Google News RSS searches."""
import html
import hashlib
import json
import re
import urllib.request
import urllib.parse
import urllib.error
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlparse
from pathlib import Path

OUTPUT = "news-feed.json"
ARCHIVE_OUTPUT = "news-archive/index.json"
LEGACY_ARCHIVE_OUTPUT = "news-archive.json"
ARCHIVE_DIR = Path("news-archive")
LEGACY_FEED_SEED_URL = "https://raw.githubusercontent.com/Kokushibu74/kokushibu74.github.io/53d209cebdcd44bbfc834adb9a9f5c0d1b178310/news-feed.json"
WEATHER_QUERIES = [
    ("Bangladesh weather OR flood OR cyclone OR landslide OR storm OR earthquake OR lightning OR wildfire", "bn-BD", "BD", "BD:bn"),
    ("Bangladesh weather OR flood OR cyclone OR landslide OR storm OR earthquake OR lightning OR wildfire", "en-US", "BD", "BD:en"),
    ("world weather OR flood OR cyclone OR earthquake OR landslide OR wildfire OR drought OR tsunami OR lightning", "en-US", "US", "US:en"),
    ("natural disaster OR extreme weather OR major storm OR tsunami", "en-US", "US", "US:en"),
]
WEATHER_DISASTER_RE = re.compile(
    r"(?:weather|forecast|flood|flooding|cyclone|hurricane|typhoon|storm|"
    r"heavy rain|rainfall|heatwave|heat wave|earthquake|landslide|wildfire|"
    r"drought|tsunami|tornado|wildfire|lightning|volcanic eruption|natural disaster|monsoon|ঘূর্ণিঝড়|ঘূর্ণিঝড়|"
    r"বন্যা|ভূমিকম্প|আবহাওয়া|আবহাওয়া|দুর্যোগ|বৃষ্টি|জলোচ্ছ্বাস|পাহাড়ধস|পাহাড়ধস|বজ্রপাত|দাবানল|খরা)", re.I
)
WEATHER_SEVERITY_RE = re.compile(
    r"(?:সতর্কবার্তা|বিপদ সংকেত|বিপদসীমা|জরুরি সতর্কতা|চরম|ভয়াবহ|ভয়াবহ|অতি ভারী|অত্যন্ত ভারী|"
    r"নিহত|মৃত্যু|আহত|মাত্রা|ক্ষয়ক্ষতি|ক্ষয়ক্ষতি|ধ্বংস|উচ্ছেদ|major|severe|extreme|warning|alert|evacuat|destroy|"
    r"landfall|danger level|signal|magnitude|fatal|killed|deadly|disrupts flights)", re.I
)
# Multiple independent Bangladesh searches provide enough breadth to target 50+ local headlines.
QUERIES = [
    # Search dedicated breaking-news feeds first so explicit fresh alerts can be tagged.
    ("Bangladesh", "বাংলাদেশ ব্রেকিং নিউজ", "bn-BD", "BD", "BD:bn"),
    ("Bangladesh", "Bangladesh breaking news", "en-US", "BD", "BD:en"),
    ("Bangladesh", "বাংলাদেশ সংবাদ", "bn-BD", "BD", "BD:bn"),
    ("Bangladesh", "বাংলাদেশের সর্বশেষ খবর", "bn-BD", "BD", "BD:bn"),
    ("Bangladesh", "Bangladesh latest news", "en-US", "BD", "BD:en"),
    ("Bangladesh", "Dhaka Bangladesh news", "en-US", "BD", "BD:en"),
    ("Bangladesh", "Bangladesh politics economy", "en-US", "BD", "BD:en"),
    ("Bangladesh", "Bangladesh cricket sports", "en-US", "BD", "BD:en"),
    ("Bangladesh", "Bangladesh education health", "en-US", "BD", "BD:en"),
    ("Bangladesh", "Bangladesh transport weather business", "en-US", "BD", "BD:en"),
    ("World", "world latest news", "en-US", "US", "US:en"),
    ("World", "international breaking news", "en-US", "US", "US:en"),
    ("Technology", "technology news", "en-US", "US", "US:en"),
    ("Technology", "cybersecurity gadgets science technology", "en-US", "US", "US:en"),
    ("Technology", "artificial intelligence AI news", "en-US", "US", "US:en"),
    ("Technology", "ChatGPT OpenAI Google Gemini AI news", "en-US", "US", "US:en"),
]
DIRECT_FEEDS = [
    # Publisher RSS feeds; Google News searches remain a broad fallback when
    # an outlet blocks or temporarily breaks its public RSS endpoint.
    ("The Daily Star", "https://www.thedailystar.net/frontpage/rss.xml"),
    ("Jago News 24", "https://www.jagonews24.com/rss/rss.xml"),
    ("Prothom Alo", "https://www.prothomalo.com/feed/"),
    ("BBC News বাংলা", "https://feeds.bbci.co.uk/bengali/rss.xml"),
    ("BBC News World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("bdnews24.com", "https://bdnews24.com/?widgetName=rssfeed&widgetId=1150&getXmlFeed=true"),
    ("Banglanews24", "https://www.banglanews24.com/rss/rss.xml"),
    ("Jugantor", "https://www.jugantor.com/feed/rss.xml"),
    ("Kaler Kantho", "https://www.kalerkantho.com/rss.xml"),
    ("Bangla Tribune", "https://www.banglatribune.com/feed/"),
    ("Dhaka Tribune", "https://www.dhakatribune.com/feed"),
    ("The Business Standard", "https://www.tbsnews.net/rss.xml"),
    ("The Financial Express", "https://thefinancialexpress.com.bd/rss"),
    ("New Age", "https://www.newagebd.net/rss"),
    ("Daily Observer", "https://observerbd.com/rss.php"),
    ("BSS", "https://www.bssnews.net/feed"),
    ("UNB", "https://unb.com.bd/rss"),
    ("Risingbd", "https://www.risingbd.com/rss/rss.xml"),
    ("Samakal", "https://samakal.com/rss.xml"),
    ("Dhaka Post", "https://www.dhakapost.com/rss"),
    ("Bangladesh Pratidin", "https://www.bd-pratidin.com/rss.xml"),
    ("Daily Sun", "https://www.daily-sun.com/rss.xml"),
    ("Somoy News", "https://www.somoynews.tv/rss"),
    ("Channel 24", "https://www.channel24bd.tv/rss"),
    ("Jamuna TV", "https://jamuna.tv/feed"),
    ("Ekattor TV", "https://ekattor.tv/feed"),
    ("Daily Inqilab", "https://dailyinqilab.com/rss.xml"),
    ("Barta24", "https://barta24.com/rss.xml"),
    ("Bhorer Kagoj", "https://www.bhorerkagoj.com/feed/"),
    ("Bonik Barta", "https://bonikbarta.com/rss.xml"),
    ("Desh Rupantor", "https://www.deshrupantor.com/rss"),
    ("The Daily Ittefaq", "https://www.ittefaq.com.bd/rss.xml"),
    ("Ajker Patrika", "https://www.ajkerpatrika.com/rss"),
    ("Manab Zamin", "https://mzamin.com/rss.xml"),
    ("Dainik Amader Shomoy", "https://www.dainikamadershomoy.com/rss"),
    ("Daily Naya Diganta", "https://www.dailynayadiganta.com/rss"),
    ("Daily Janakantha", "https://www.dailyjanakantha.com/rss"),
    ("Dainik Azadi", "https://dainikazadi.net/feed"),
    ("Daily Sangbad", "https://sangbad.net.bd/feed/"),
    ("Dhaka Courier", "https://dhakacourier.com.bd/feed"),
    ("The Business Post", "https://businesspostbd.com/feed"),
    ("BD24Live", "https://www.bd24live.com/feed"),
]
BREAKING_QUERY_TEXTS = {"বাংলাদেশ ব্রেকিং নিউজ", "Bangladesh breaking news"}
DIRECT_SOURCE_NAMES = {name for name, _ in DIRECT_FEEDS}
BREAKING_TITLE_RE = re.compile(
    r"(?:breaking(?:\s+news)?(?:\s*[:!—–|]|\s*$)|ব্রেকিং(?:\s+নিউজ)?|"
    r"জরুরি(?: খবর| সংবাদ| আপডেট)|just in|developing story|সদ্যপ্রাপ্ত|"
    r"সর্বশেষ মুহূর্তে|এইমাত্র|জরুরি আপডেট)", re.I
)
BREAKING_EVENT_RE = re.compile(
    r"(?:নিহত|মারা (?:গেছেন|গেছে|গেল(?:ো|েন)?|যান)|প্রাণ (?:হারিয়েছেন|হারিয়েছে|হারান|গেছে|গেল)|খুন|হত্যা|murder|homicide|[\d০-৯]+\s*জনের মৃত্যু|মৃত্যু(?: হয়েছে| হয়েছে| হলো| বেড়েছে| বেড়েছে| বাড়ছে| বাড়ছে)|"
    r"আগুন(?:ে(?: পুড়ে| পুড়ে| নিহত| আহত)| লেগেছে| ছড়িয়ে পড়েছে| ছড়িয়ে পড়েছে)|অগ্নিকাণ্ড|বিস্ফোরণ|বোমা হামলা|"
    r"দুর্ঘটনায় নিহত|দুর্ঘটনায় নিহত|বড়.{0,12}দুর্ঘটনা|বৃহৎ.{0,12}দুর্ঘটনা|গুরুতর.{0,12}দুর্ঘটনা|ভয়াবহ.{0,12}দুর্ঘটনা|major.{0,20}(?:accident|crash|collision)|mass accident|train derailment|launch capsized|building collapse|ভূমিকম্প|ঘূর্ণিঝড়|ঘূর্ণিঝড়|বন্যা|জলোচ্ছ্বাস|"
    r"হামলা(?: হয়েছে| হয়েছে| চালানো হয়েছে| চালানো হয়েছে|য় নিহত|য় নিহত|য় আহত|য় আহত)|সশস্ত্র সংঘর্ষ|গুলিবর্ষণ|পুলিশের গুলি|armed clash|police firing|shooting|riot|সংঘর্ষে নিহত|সংঘর্ষে আহত|গুলিতে নিহত|গুলি চালনা|"
    r"জরুরি অবস্থা|ক্ষমতাচ্যুত|পদত্যাগ করেছেন|পদত্যাগের ঘোষণা|নির্বাচন স্থগিত|সরকার ভেঙে|"
    r"গণভোট|গণঅভ্যুত্থান|গণভোটের (?:তারিখ|ফল|সিদ্ধান্ত)|referendum (?:date|result|decision)|"
    r"পাহাড়ধস|পাহাড়ধস|তাপপ্রবাহ|কালবৈশাখী|জলোচ্ছ্বাস|ঘূর্ণিঝড়|ঘূর্ণিঝড়|storm surge|landslide|heatwave|heat wave|heavy rain|tornado|tsunami|"
    r"killed|death toll|died|dies|fire breaks out|major fire|explosion|blast|crash kills|earthquake|cyclone|flood|"
    r"mass casualty|emergency declared|resigns|resigned|steps down|coup|war|armed conflict|airstrike|invasion|ceasefire|embassy evacuation|Bangladeshi nationals|Bangladesh embassy|terror attack|bombing|hostage|attack on|evacuated)", re.I
)
ALERT_SIGNAL_RE = re.compile(
    r"(?:নিহত|মারা\s*(?:গেছেন|গেছে|গেল(?:ো|েন)?|যান)|প্রাণ\s*(?:হারিয়েছেন|হারিয়েছে|হারান|গেছে|গেল)|মৃত্যু|খুন|হত্যা|দুর্ঘটনা|সংঘর্ষ|বাসে আগুন|অগ্নিসংযোগ|গুলিবর্ষণ|গুলিতে|গুলি চালনা|বিস্ফোরণ|অগ্নিকাণ্ড|ধস|ঘূর্ণিঝড়|ঘূর্ণিঝড়|বন্যা|ভূমিকম্প|পাহাড়ধস|পাহাড়ধস|তাপপ্রবাহ|যুদ্ধ|পদত্যাগ|নির্বাচন স্থগিত|"
    r"killed|died|death|fatal|murder|homicide|crash|bus set on fire|vehicle set on fire|explosion|earthquake|cyclone|flood|landslide|mass casualty|war|airstrike|terror attack|bombing|hostage|resigns|coup)", re.I
)
BREAKING_FOLLOWUP_RE = re.compile(
    r"(?:রিমান্ডে|মামলা(?: দায়ের| করা| হয়েছে| হয়েছে)?|আসামি\s*[০-৯0-9]+|চার্জশিট|"
    r"জিজ্ঞাসাবাদ|তদন্ত(?: চলছে|ে)|গ্রেপ্তার|গ্রেফতার|আটক|মামলার শুনানি|আদালতে হাজির|remanded|arrested|arrest in|trial|hearing|convicted|sentenced|case update|charges? filed|case filed|court orders|"
    r"investigation into|anniversary|years? ago|what happened|timeline|retrospective|"
    r"বার্ষিকী|বছর আগে|বছর পরে|দশক পরে|পেছন ফিরে|স্মরণে|স্মৃতিচারণ|পুরোনো ঘটনা|পূর্বের ঘটনা|"
    r"years? later|decades? later|from the archives|historical footage|old case|past incident)", re.I
)
BREAKING_HISTORY_DAYS = 30
FEED_RETENTION_DAYS = 90
PREVIEW_FALLBACK_RETRY_HOURS = 6
BANGLADESH_TZ = ZoneInfo("Asia/Dhaka")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    "Accept-Language": "en-US,en;q=0.9,bn;q=0.8",
}
NS = {
    "media": "http://search.yahoo.com/mrss/",
    "content": "http://purl.org/rss/1.0/modules/content/",
}

CATEGORY_CONFIG_PATH = Path(__file__).resolve().parents[1] / "news-categories.json"
with CATEGORY_CONFIG_PATH.open("r", encoding="utf-8") as category_file:
    CATEGORY_CONFIG = json.load(category_file)
DEFAULT_SUBCATEGORY = str(CATEGORY_CONFIG.get("defaultSubcategory") or "Other / Unclassified")
SUBCATEGORY_NAMES = {
    str(category): tuple(str(name) for name in names)
    for category, names in CATEGORY_CONFIG.get("categories", {}).items()
}

def urlopen_with_retry(request, timeout, attempts=2, base_delay=0.5):
    """Retry transient GET failures only; never replay POST requests."""
    method = request.get_method().upper()
    retryable = method in {"GET", "HEAD"} and getattr(request, "data", None) is None
    attempts = max(1, min(int(attempts), 2))
    for attempt in range(attempts):
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if not retryable or exc.code not in {408, 425, 429, 500, 502, 503, 504} or attempt + 1 >= attempts:
                raise
            retry_after = (exc.headers or {}).get("Retry-After", "")
            try:
                delay = min(4.0, max(0.1, float(retry_after)))
            except (TypeError, ValueError):
                delay = min(4.0, base_delay * (2 ** attempt))
            exc.close()
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError, OSError):
            if not retryable or attempt + 1 >= attempts:
                raise
            time.sleep(min(4.0, base_delay * (2 ** attempt)))


def clean(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(value)).strip()

def parse_feed_xml(raw):
    """Parse RSS/Atom XML and recover from common unescaped ampersands in feeds."""
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        text = re.sub(r"&(?!amp;|lt;|gt;|apos;|quot;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", text)
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
        return ET.fromstring(text)

def local_name(tag):
    """Return an XML tag's local name, including for namespaced RSS/Atom feeds."""
    return str(tag).rsplit("}", 1)[-1].split(":")[-1].lower()


def child_element(node, *names):
    wanted = {name.lower() for name in names}
    return next((child for child in list(node) if local_name(child.tag) in wanted), None)


def child_text(node, *names):
    child = child_element(node, *names)
    if child is None:
        return ""
    # Atom links store the URL in href; RSS links usually store it as text.
    if local_name(child.tag) == "link":
        return (child.attrib.get("href", "") or child.text or "").strip()
    return (child.text or "").strip()


def feed_items(root):
    """Find RSS items or Atom entries even when the feed uses XML namespaces."""
    return [node for node in root.iter() if local_name(node.tag) in ("item", "entry")]


def parse_date(value):
    if not value:
        return None
    try:
        try:
            dt = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        return None

def is_recent_breaking(title, published, query, source="", summary="", now=None):
    """Only fresh, high-impact events qualify; a 'breaking' label alone is insufficient."""
    if not published:
        return False
    try:
        stamp = datetime.fromisoformat(published.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        age = current.astimezone(timezone.utc) - stamp.astimezone(timezone.utc)
        # Keep the threshold aligned with the Worker's 60-minute alert freshness gate; feed labels and search query names
        # are not evidence that a story itself is genuinely breaking.
        if not (timedelta(minutes=-5) <= age <= timedelta(minutes=60)):
            return False
        story_text = str(title or "") + " " + str(summary or "")
        if BREAKING_FOLLOWUP_RE.search(story_text):
            return False
        # Anniversary/retrospective coverage is not a live breaking event.
        if re.search(r"(?:বার্ষিকী|২০\s*বছর|বিশ\s*বছর|আগে যা যা ঘটেছিল|পেছন ফিরে|স্মরণে|anniversary|years? ago|what happened before|look back)", story_text, re.I):
            return False
        # Google News query results are noisy: require an actual high-impact event
        # phrase, even when the query or title says "breaking news".
        if not BREAKING_EVENT_RE.search(story_text):
            return False
        return True
    except (ValueError, TypeError):
        return False


def weather_preview_image(item):
    """Return the first usable HTTPS image from publisher metadata or RSS media fields."""
    for field in ("previewImage", "image", "imageUrl", "thumbnail", "thumbnailUrl",
                  "enclosureUrl", "previewScreenshot"):
        value = item.get(field)
        if isinstance(value, str) and value.startswith("https://"):
            return value
    return ""


def image_for(node):
    for path in ("./media:content", "./media:thumbnail"):
        for el in node.findall(path, NS):
            url = el.attrib.get("url", "")
            kind = (el.attrib.get("type") or "").lower()
            medium = (el.attrib.get("medium") or "").lower()
            if url.startswith("https://") and not kind.startswith("video/") and medium != "video":
                return url
    enclosure = child_element(node, "enclosure")
    if enclosure is not None:
        url = enclosure.attrib.get("url", "")
        kind = (enclosure.attrib.get("type") or "").lower()
        if url.startswith("https://") and kind.startswith("image/"):
            return url
    raw = child_text(node, "description", "summary", "content")
    raw += " " + child_text(node, "encoded")
    match = re.search(r"<img[^>]+src=['\"]((?:https:)?//[^'\"]+)['\"]", raw, re.I)
    if match:
        image_url = html.unescape(match.group(1))
        if image_url.startswith("//"):
            image_url = "https:" + image_url
        return image_url
    return ""


def video_for(node):
    for path in ("./media:content", "./media:group/media:content"):
        for el in node.findall(path, NS):
            url = el.attrib.get("url", "")
            kind = (el.attrib.get("type") or "").lower()
            medium = (el.attrib.get("medium") or "").lower()
            if url.startswith("https://") and (kind.startswith("video/") or medium == "video"):
                return url
    enclosure = child_element(node, "enclosure")
    if enclosure is not None:
        url = enclosure.attrib.get("url", "")
        kind = (enclosure.attrib.get("type") or "").lower()
        if url.startswith("https://") and kind.startswith("video/"):
            return url
    return ""


class PageMetadataParser(HTMLParser):
    """Extract standard publisher metadata without executing page scripts."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.itemprop = {}
        self.canonical = ""
        self.title_parts = []
        self.links = []
        self.image_links = []
        self.jsonld_scripts = []
        self.in_title = False
        self.in_jsonld = False

    def handle_starttag(self, tag, attrs):
        attrs = {str(k).lower(): (v or "") for k, v in attrs}
        if tag.lower() == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").strip().lower()
            value = attrs.get("content", "").strip()
            if key and value and key not in self.meta:
                self.meta[key] = value
            itemprop = attrs.get("itemprop", "").strip().lower()
            if itemprop and value and itemprop not in self.itemprop:
                self.itemprop[itemprop] = value
        elif tag.lower() == "link":
            rels = attrs.get("rel", "").lower().split()
            href = attrs.get("href", "").strip()
            if "canonical" in rels and href.startswith("https://"):
                self.canonical = href
            if ("image_src" in rels or "image" in rels) and href:
                self.image_links.append(href)
        elif tag.lower() == "script" and "ld+json" in attrs.get("type", "").lower():
            self.in_jsonld = True
            self.jsonld_scripts.append("")
        elif tag.lower() == "a":
            href = attrs.get("href", "").strip()
            if href.startswith("https://"):
                self.links.append(href)
        elif tag.lower() == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self.in_title = False
        elif tag.lower() == "script":
            self.in_jsonld = False

    def handle_data(self, data):
        if self.in_title and data.strip():
            self.title_parts.append(data.strip())
        if self.in_jsonld and self.jsonld_scripts:
            self.jsonld_scripts[-1] += data


def jsonld_publisher_metadata(parser):
    """Extract article image and publisher name from JSON-LD without executing page scripts."""
    publisher_name = ""
    images = []

    def image_values(value):
        if isinstance(value, str):
            if value.strip():
                images.append(value.strip())
        elif isinstance(value, dict):
            for key in ("url", "contentUrl"):
                if isinstance(value.get(key), str) and value[key].strip():
                    images.append(value[key].strip())
        elif isinstance(value, list):
            for entry in value:
                image_values(entry)

    def walk(value):
        nonlocal publisher_name
        if isinstance(value, list):
            for entry in value:
                walk(entry)
            return
        if not isinstance(value, dict):
            return
        publisher = value.get("publisher")
        if not publisher_name and isinstance(publisher, dict):
            publisher_name = clean(str(publisher.get("name") or ""))
        for key in ("image", "thumbnailUrl", "primaryImageOfPage"):
            if key in value:
                image_values(value[key])
        for key, child in value.items():
            if key not in {"publisher", "image", "thumbnailUrl", "primaryImageOfPage"} and isinstance(child, (dict, list)):
                walk(child)

    for raw in parser.jsonld_scripts:
        try:
            walk(json.loads(raw.strip()))
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
    return publisher_name, images


def frame_permission(headers):
    """Conservatively allow iframe only when response headers don't prohibit this site."""
    xfo = (headers.get("X-Frame-Options") or "").strip().lower()
    if xfo in ("deny", "sameorigin") or xfo.startswith("deny") or xfo.startswith("sameorigin"):
        return False
    csp = headers.get("Content-Security-Policy") or ""
    for directive in csp.split(";"):
        directive = directive.strip()
        if directive.lower().startswith("frame-ancestors"):
            sources = directive.split()[1:]
            return any(source == "*" or "kokushibu74.github.io" in source or source in ("https:", "http:") for source in sources)
    return not bool(xfo)



def resolve_google_news_url(url):
    """Resolve current Google News RSS wrapper URLs using its article RPC."""
    try:
        parsed = urlparse(url)
        if parsed.hostname not in ("news.google.com", "www.news.google.com"):
            return url
        article_id = parsed.path.rstrip("/").split("/")[-1]
        if not article_id or parsed.scheme != "https":
            return ""
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Cookie": "CONSENT=YES+cb; SOCS=CAI",
            "Accept": "text/html,application/xhtml+xml",
        }
        page_request = urllib.request.Request(
            "https://news.google.com/rss/articles/" + article_id,
            headers=headers,
        )
        with urlopen_with_retry(page_request, timeout=8) as response:
            page = response.read(1_200_000).decode("utf-8", errors="replace")
        signature = re.search(r'data-n-a-sg="([^"]+)"', page)
        timestamp = re.search(r'data-n-a-ts="([^"]+)"', page)
        if not signature or not timestamp:
            print("Google News resolver: missing signature/timestamp.")
            return ""
        inner = (
            '["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,'
            'null,null,null,null,null,0,1],"X","X",1,[1,1,1],1,1,null,0,0,null,0],'
            + json.dumps(article_id) + "," + timestamp.group(1) + "," + json.dumps(signature.group(1)) + "]"
        )
        payload = urllib.parse.urlencode({
            "f.req": json.dumps([[["Fbv4je", inner, None, "generic"]]])
        }).encode()
        rpc_request = urllib.request.Request(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute?rpcids=Fbv4je",
            data=payload,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Cookie": "CONSENT=YES+cb; SOCS=CAI",
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            },
        )
        with urllib.request.urlopen(rpc_request, timeout=8) as response:
            raw = response.read(300_000).decode("utf-8", errors="replace")
        parts = raw.split("\n\n", 1)
        if len(parts) < 2:
            return ""
        outer = json.loads(parts[1])
        row = next((entry[2] for entry in outer if len(entry) > 2 and entry[0] == "wrb.fr" and entry[1] == "Fbv4je"), None)
        if not row:
            return ""
        result = json.loads(row)
        candidate = result[1] if isinstance(result, list) and len(result) > 1 else ""
        final = urlparse(candidate)
        if final.scheme == "https" and final.hostname and not final.hostname.endswith("google.com"):
            return candidate
        return ""
    except Exception as exc:
        print("Google News URL resolution failed:", type(exc).__name__)
        return ""

def resolve_alert_publisher_url(item, budget):
    """Resolve only fresh breaking candidates, with a strict per-refresh network budget."""
    link = clean(item.get("link") or "")
    if not item.get("isBreaking") or not link.startswith("https://"):
        return ""
    host = (urlparse(link).hostname or "").lower()
    if host in ("news.google.com", "www.news.google.com"):
        if budget.get("remaining", 0) <= 0:
            return ""
        budget["remaining"] -= 1
        resolved = resolve_google_news_url(link)
        parsed = urlparse(resolved)
        return resolved if parsed.scheme == "https" and parsed.hostname and not parsed.hostname.endswith("google.com") else ""
    return link



def preview_cache_is_fresh(item, now=None):
    """Reuse successful publisher metadata indefinitely; retry fallback-only cache every six hours.
    Legacy cache entries without an explicit status are retried once to establish their status.
    """
    status = str(item.get("previewMetadataStatus") or "").lower()
    if status == "success":
        return True
    if status != "fallback":
        return False
    checked_text = item.get("previewCheckedAt")
    try:
        checked = datetime.fromisoformat(str(checked_text).replace("Z", "+00:00"))
        if checked.tzinfo is None:
            checked = checked.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    age = current - checked
    return timedelta(0) <= age < timedelta(hours=PREVIEW_FALLBACK_RETRY_HOURS)


def publisher_metadata(url):
    """Fetch a public article's Open Graph metadata with strict time/size limits."""
    try:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            return {}
        if parsed.hostname.endswith("news.google.com"):
            resolved_url = resolve_google_news_url(url)
            if resolved_url:
                return publisher_metadata(resolved_url)
            return {}
        # Use ordinary browser-like headers consistently with RSS collection. The
        # explicit NewsPreviewBot identity caused avoidable publisher-level rejections.
        request = urllib.request.Request(url, headers={
            **HEADERS,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,bn;q=0.7",
        })
        with urlopen_with_retry(request, timeout=6) as response:
            final_url = response.geturl()
            final = urlparse(final_url)
            if final.scheme != "https" or not final.hostname:
                return {}
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "html" not in content_type:
                return {}
            body = response.read(400_000).decode(response.headers.get_content_charset() or "utf-8", errors="replace")
            permission = frame_permission(response.headers)
        parser = PageMetadataParser()
        parser.feed(body)
        # Google News sometimes serves an interstitial rather than redirecting.
        # Extract the external publisher URL and fetch the publisher page itself.
        if final.hostname.endswith("news.google.com"):
            candidate = parser.canonical if parser.canonical.startswith("https://") and not urlparse(parser.canonical).hostname.endswith("news.google.com") else ""
            if not candidate:
                candidate = next((href for href in parser.links if urlparse(href).hostname and not urlparse(href).hostname.endswith(("news.google.com", "google.com"))), "")
            if candidate:
                return publisher_metadata(candidate)
            return {}
        meta = parser.meta
        title = clean(meta.get("og:title") or meta.get("twitter:title") or " ".join(parser.title_parts))
        summary = clean(meta.get("og:description") or meta.get("description") or meta.get("twitter:description"))
        jsonld_publisher, jsonld_images = jsonld_publisher_metadata(parser)
        image_candidates = [
            meta.get("og:image:secure_url"), meta.get("og:image"),
            meta.get("twitter:image"), meta.get("twitter:image:src"),
            parser.itemprop.get("image"), *parser.image_links, *jsonld_images,
        ]
        image = ""
        for candidate in image_candidates:
            candidate = str(candidate or "").strip()
            if not candidate:
                continue
            candidate = urllib.parse.urljoin(final_url, candidate)
            parsed_image = urlparse(candidate)
            if parsed_image.scheme == "https" and parsed_image.hostname:
                image = candidate
                break
        canonical = parser.canonical or final_url
        if not canonical.startswith("https://"):
            canonical = final_url
        publisher_name = clean(meta.get("og:site_name") or meta.get("application-name") or jsonld_publisher or final.hostname or "")
        if publisher_name.startswith("www."):
            publisher_name = publisher_name[4:]
        return {
            "publisherUrl": canonical,
            "publisherName": publisher_name[:120],
            "previewTitle": title[:260],
            "previewSummary": summary[:700],
            "previewImage": image,
            "iframeAllowed": bool(permission),
            "previewCheckedAt": datetime.now(timezone.utc).isoformat(),
        }
    except urllib.error.HTTPError as exc:
        # Preserve publisher access controls while reporting actionable status diagnostics.
        print("Publisher preview unavailable:", "HTTP", exc.code, clean(str(exc.reason))[:100], url[:120])
        return {}
    except Exception as exc:
        print("Publisher preview unavailable:", type(exc).__name__, clean(str(exc))[:100], url[:120])
        return {}


def classify_direct_item(title, link, source=""):
    """Infer a broad feed category from publisher section, source, and headline."""
    path = urlparse(link).path.lower()
    text = (title or "").lower()
    if source == "BBC News World":
        return "World"
    if source == "BBC News বাংলা":
        local_terms = r"বাংলাদেশ|ঢাকা|চট্টগ্রাম|খুলনা|রাজশাহী|সিলেট|বরিশাল|রংপুর|কুমিল্লা|ময়মনসিংহ|ময়মনসিংহ|পদ্মা|যমুনা|সুন্দরবন|bangladesh|dhaka|chattogram"
        return "Bangladesh" if re.search(local_terms, text, re.I) else "World"
    if re.search(r"/(?:international|world|global|foreign)(?:/|$)", path):
        return "World"
    if re.search(r"/(?:technology|tech|science|gadget|gadgets)(?:/|$)", path):
        return "Technology"
    if re.search(r"/(?:ai|artificial-intelligence)(?:/|$)", path) or re.search(
        r"\b(?:artificial intelligence|generative ai|openai|chatgpt|gemini ai)\b|কৃত্রিম বুদ্ধিমত্তা", text, re.I
    ):
        return "Technology"
    return "Bangladesh"



SUBCATEGORY_RULES = {
    "Bangladesh": [
        ("Politics & Government", re.compile(
            r"\b(?:politic\w*|election\w*|parliament|government|minister|prime minister|president|"
            r"lawmakers?|mp\b|cabinet|opposition|referendum|political party|bnp|awami league|jamaat|"
            r"jatiya party|mayor|mayoral|councilor)\b|রাজনীতি|নির্বাচন|সংসদ|সরকার|মন্ত্রী|প্রধানমন্ত্রী|"
            r"রাষ্ট্রপতি|রাজনৈতিক|দলীয়|দলীয়|বিএনপি|আওয়ামী লীগ|আওয়ামী লীগ|জামায়াত|জামায়াত|"
            r"জাতীয় পার্টি|জাতীয় পার্টি|মেয়র|মেয়র|উপদেষ্টা পরিষদ", re.I
        )),
        ("Economy & Business", re.compile(
            r"\b(?:econom\w*|business|bank(?:ing)?|inflation|budget|market|trade|export\w*|import\w*|"
            r"investment|investor|stock market|share market|remittance|gdp|currency|tax|revenue|loan|"
            r"finance|financial|startup|company|corporate|price hike|cost of living)\b|অর্থনীতি|অর্থনৈতিক|"
            r"ব্যবসা|ব্যাংক|মূল্যস্ফীতি|বাজেট|বাজার|বাণিজ্য|রপ্তানি|আমদানি|বিনিয়োগ|বিনিয়োগ|"
            r"শেয়ার বাজার|শেয়ার বাজার|রেমিট্যান্স|মুদ্রা|কর আদায়|কর আদায়|রাজস্ব|ঋণ|দাম বৃদ্ধি|"
            r"দ্রব্যমূল্য|পুঁজিবাজার", re.I
        )),
        ("Crime & Law", re.compile(
            r"\b(?:crime|criminal|police|murder|homicide|arrest\w*|court|judiciar\w*|lawsuit|trial|"
            r"verdict|convict\w*|charged|robbery|theft|fraud|rape|assault|kidnap\w*|corruption|"
            r"law enforcement|prison|jail|detained|prosecut\w*)\b|অপরাধ|পুলিশ|হত্যা|খুন|গ্রেপ্তার|গ্রেফতার|"
            r"আটক|আদালত|মামলা|বিচার|রায়|রায়|দণ্ড|কারাদণ্ড|চুরি|ডাকাতি|প্রতারণা|ধর্ষণ|"
            r"দুর্নীতি|কারাগার|জেল|আইনশৃঙ্খলা|আইন-শৃঙ্খলা", re.I
        )),
        ("Society & Education", re.compile(
            r"\b(?:education|school|college|universit\w*|student\w*|teacher\w*|exam\w*|admission|"
            r"curriculum|scholarship|societ\w*|community|culture|festival|transport|road|railway|"
            r"bridge|public service|housing|urban|rural|social)\b|শিক্ষা|"
            r"বিদ্যালয়|বিদ্যালয়|স্কুল|কলেজ|বিশ্ববিদ্যালয়|বিশ্ববিদ্যালয়|শিক্ষার্থী|শিক্ষক|পরীক্ষা|"
            r"ভর্তি|পাঠ্যক্রম|বৃত্তি|সমাজ|সংস্কৃতি|উৎসব|পরিবহন|সড়ক|সড়ক|রেল|সেতু|"
            r"জনসেবা|আবাসন|গ্রাম|নগর|ক্রিকেট|ফুটবল|খেলাধুলা|ক্রীড়া|ক্রীড়া", re.I
        )),
        ("Health & Environment", re.compile(
            r"\b(?:health|hospital|doctor|medical|medicine|disease|dengue|virus|vaccine|outbreak|"
            r"patient|healthcare|clinic|epidemic|climate|environment|pollution|river|forest|wildlife|"
            r"biodiversity|flood\w*|cyclone|earthquake|landslide|heatwave|storm|disaster|weather|"
            r"rainfall|drought|waterlogging|air quality)\b|স্বাস্থ্য|হাসপাতাল|চিকিৎসা|ডাক্তার|ওষুধ|"
            r"রোগ|ডেঙ্গু|ভাইরাস|টিকা|সংক্রমণ|রোগী|জলবায়ু|জলবায়ু|পরিবেশ|দূষণ|নদী|বন|বন্যপ্রাণী|"
            r"বন্যা|ঘূর্ণিঝড়|ঘূর্ণিঝড়|ভূমিকম্প|পাহাড়ধস|পাহাড়ধস|তাপপ্রবাহ|দুর্যোগ|আবহাওয়া|"
            r"আবহাওয়া|বৃষ্টিপাত|খরা|জলাবদ্ধতা", re.I
        )),
    ],
    "World": [
        ("International Politics", re.compile(
            r"\b(?:election\w*|president|prime minister|government|parliament|congress|senate|"
            r"politic\w*|opposition|minister|cabinet|coup|referendum|policy|ruling party|"
            r"general election|vote|voting)\b|নির্বাচন|রাষ্ট্রপতি|প্রধানমন্ত্রী|সরকার|সংসদ|রাজনীতি|"
            r"রাজনৈতিক|অভ্যুত্থান|গণভোট|ক্ষমতাসীন দল|বিরোধী দল", re.I
        )),
        ("War & Conflict", re.compile(
            r"\b(?:war|armed conflict|airstrike\w*|missile\w*|invasion|military|ceasefire|battlefield|"
            r"troops|bombing|conflict|combat|frontline|hostage|weapon\w*|drone strike|shelling|"
            r"gaza|ukraine|israel|palestine|iran war)\b|যুদ্ধ|সশস্ত্র সংঘাত|বিমান হামলা|ক্ষেপণাস্ত্র|"
            r"আক্রমণ|হামলা|সামরিক|যুদ্ধবিরতি|সেনা|বোমা হামলা|সংঘাত|যুদ্ধক্ষেত্র|জিম্মি|"
            r"অস্ত্র|গাজা|ইউক্রেন|ইসরায়েল|ইসরায়েল|ফিলিস্তিন", re.I
        )),
        ("Global Economy", re.compile(
            r"\b(?:global economy|world economy|econom\w*|inflation|central bank|interest rate|"
            r"global trade|tariff\w*|stock market|oil price|gdp|recession|market|export\w*|import\w*|"
            r"investment|finance|currency|debt|business|banking|supply chain)\b|বিশ্ব অর্থনীতি|"
            r"বৈশ্বিক অর্থনীতি|মুদ্রাস্ফীতি|কেন্দ্রীয় ব্যাংক|কেন্দ্রীয় ব্যাংক|সুদের হার|বাণিজ্য|"
            r"শুল্ক|তেলের দাম|মন্দা|বিনিয়োগ|বিনিয়োগ|বৈদেশিক মুদ্রা|ঋণ|ব্যবসা", re.I
        )),
        ("Diplomacy & Relations", re.compile(
            r"\b(?:diplomac\w*|diplomatic|summit|bilateral|treaty|foreign minister|embassy|"
            r"ambassador|relations|peace talks|negotiat\w*|united nations|\bun\b|nato|g7|"
            r"european union|international agreement|sanctions)\b|কূটনীতি|কূটনৈতিক|সম্মেলন|"
            r"দ্বিপাক্ষিক|চুক্তি|পররাষ্ট্রমন্ত্রী|দূতাবাস|রাষ্ট্রদূত|সম্পর্ক|শান্তি আলোচনা|"
            r"আলোচনা|জাতিসংঘ|নিষেধাজ্ঞা", re.I
        )),
        ("Climate & Disaster", re.compile(
            r"\b(?:climate|environment|pollution|flood\w*|cyclone|hurricane|typhoon|earthquake|"
            r"landslide|wildfire|storm|drought|tsunami|heatwave|weather|rainfall|volcano|"
            r"eruption|emissions|natural disaster|extreme weather)\b|জলবায়ু|জলবায়ু|পরিবেশ|"
            r"দূষণ|বন্যা|ঘূর্ণিঝড়|ঘূর্ণিঝড়|ভূমিকম্প|ভূমিধস|দাবানল|ঝড়|ঝড়|খরা|সুনামি|"
            r"তাপপ্রবাহ|আবহাওয়া|আবহাওয়া|বৃষ্টিপাত|আগ্নেয়গিরি|আগ্নেয়গিরি|দুর্যোগ", re.I
        )),
    ],
    "Technology": [
        ("Artificial Intelligence", re.compile(
            r"\b(?:artificial intelligence|generative ai|\bai\b|llm\\w*|chatgpt|openai|gemini|"
            r"claude|copilot|machine learning|deep learning|neural network|large language model|"
            r"ai model|ai tool)\b|কৃত্রিম বুদ্ধিমত্তা|এআই|এ আই|চ্যাটজিপিটি|জেমিনি", re.I
        )),
        ("Science & Space", re.compile(
            r"\b(?:science|scientific|research|study|discovery|nasa|space|astronaut|satellite|"
            r"rocket|moon|mars|telescope|physics|biology|genetic\w*|quantum|laboratory|particle)\b|"
            r"বিজ্ঞান|গবেষণা|আবিষ্কার|মহাকাশ|মহাকাশচারী|উপগ্রহ|রকেট|চাঁদ|মঙ্গল|দূরবীক্ষণ|"
            r"পদার্থবিজ্ঞান|জীববিজ্ঞান|জিন|কোয়ান্টাম|কোয়ান্টাম", re.I
        )),
        ("Gadgets & Devices", re.compile(
            r"\b(?:smartphone|mobile phone|iphone|ipad|macbook|samsung galaxy|pixel phone|"
            r"laptop|computer|tablet|smartwatch|gadget\w*|device\w*|processor|chipset|gpu|"
            r"hardware|camera|wearable|headphone\w*|earbud\w*)\b|স্মার্টফোন|মোবাইল ফোন|ল্যাপটপ|"
            r"কম্পিউটার|ট্যাবলেট|স্মার্টওয়াচ|স্মার্টওয়াচ|গ্যাজেট|ডিভাইস|প্রসেসর|চিপসেট|"
            r"ক্যামেরা|হেডফোন|ইয়ারবাড|ইয়ারবাড", re.I
        )),
        ("Software & Apps", re.compile(
            r"\b(?:software|app(?:lication)?s?|android|ios|windows|operating system|browser|"
            r"platform|app store|website|web app|cloud service|social media|developer|programming|"
            r"coding|software update|app update|release)\b|সফটওয়্যার|সফটওয়্যার|অ্যাপ|অ্যাপ্লিকেশন|"
            r"অ্যান্ড্রয়েড|অ্যান্ড্রয়েড|আইওএস|উইন্ডোজ|ব্রাউজার|প্ল্যাটফর্ম|ওয়েবসাইট|ওয়েবসাইট|"
            r"ডেভেলপার|প্রোগ্রামিং|কোডিং|আপডেট", re.I
        )),
        ("Cybersecurity", re.compile(
            r"\b(?:cyber ?security|cyber ?attack|hacker\w*|hacking|data breach|breach|ransomware|"
            r"malware|phishing|vulnerabilit\w*|exploit\w*|spyware|data leak|security flaw|"
            r"privacy|identity theft|zero.day)\b|সাইবার নিরাপত্তা|সাইবার হামলা|হ্যাকার|হ্যাকিং|"
            r"তথ্য ফাঁস|ডেটা ফাঁস|ম্যালওয়্যার|ম্যালওয়্যার|ফিশিং|নিরাপত্তা ত্রুটি|গোপনীয়তা|গোপনীয়তা", re.I
        )),
    ],
}


def classify_subcategory(item):
    """Classify a story into one precise subcategory; leave ambiguous stories unclassified."""
    category = str(item.get("category") or "").strip()
    rules = SUBCATEGORY_RULES.get(category)
    if not rules:
        return DEFAULT_SUBCATEGORY
    title = clean(str(item.get("previewTitle") or item.get("title") or ""))
    summary = clean(str(item.get("previewSummary") or item.get("summary") or item.get("description") or ""))
    ranked = []
    for label, pattern in rules:
        title_score = sum(1 for _ in pattern.finditer(title)) * 3
        summary_score = sum(1 for _ in pattern.finditer(summary))
        score = title_score + summary_score
        if score:
            ranked.append((score, label))
    if not ranked:
        return DEFAULT_SUBCATEGORY
    highest = max(score for score, _label in ranked)
    winners = [label for score, label in ranked if score == highest]
    return winners[0] if len(winners) == 1 else DEFAULT_SUBCATEGORY



def key_for(item):
    """Deduplicate identical headlines across publishers, including RSS publisher suffixes."""
    title = str(item.get("title") or "").strip()
    source = str(item.get("source") or "").strip()
    if source:
        for separator in (" - ", " – ", " — ", " | "):
            suffix = separator + source
            if title.lower().endswith(suffix.lower()):
                title = title[:-len(suffix)]
                break
    return re.sub(r"[^\w]+", " ", title.lower()).strip()


def canonical_publisher_name(source):
    """Collapse common publisher aliases so one outlet is never counted twice."""
    name = clean(source)
    lower = name.lower()
    if lower in {"bss", "unb", "tbs", "ap", "ap news", "afp"}:
        return {"bss": "BSS", "unb": "UNB", "tbs": "The Business Standard",
                "ap": "AP", "ap news": "AP", "afp": "AFP"}[lower]
    aliases = (
        (("bbc",), "BBC"), (("daily star",), "The Daily Star"),
        (("prothom alo", "প্রথম আলো"), "Prothom Alo"),
        (("jago news", "jagonews24"), "Jago News 24"),
        (("bangladesh sangbad sangstha",), "BSS"),
        (("united news of bangladesh",), "UNB"),
        (("business standard",), "The Business Standard"),
        (("associated press",), "AP"),
        (("agence france",), "AFP"), (("reuters",), "Reuters"),
    )
    for needles, canonical in aliases:
        if any(needle in lower for needle in needles):
            return canonical
    return name


def merge_source_evidence(item, source, source_url=None):
    """Keep independent publisher names and safe original-article links."""
    name = canonical_publisher_name(source)
    ignored = {"", "google news", "original publisher", "unknown source"}
    sources = []
    for existing in item.get("sourceEvidence") or []:
        canonical = canonical_publisher_name(existing)
        if canonical and canonical.lower() not in ignored and canonical.lower() not in {value.lower() for value in sources}:
            sources.append(canonical[:120])
    if name and name.lower() not in ignored and name.lower() not in {value.lower() for value in sources}:
        sources.append(name[:120])
    item["sourceEvidence"] = sources[:12]
    item["corroborationCount"] = len(item["sourceEvidence"])
    url = clean(source_url or item.get("publisherUrl") or item.get("link") or "")
    try:
        parsed = urlparse(url)
    except ValueError:
        parsed = None
    if parsed and parsed.scheme == "https" and parsed.hostname and not parsed.hostname.lower().endswith("google.com"):
        links = []
        for entry in item.get("sourceLinks") or []:
            if not isinstance(entry, dict):
                continue
            existing_name = canonical_publisher_name(entry.get("name") or "")
            existing_url = clean(entry.get("url") or "")
            try:
                existing_parsed = urlparse(existing_url)
            except ValueError:
                existing_parsed = None
            if existing_name and existing_parsed and existing_parsed.scheme == "https" and existing_parsed.hostname and not existing_parsed.hostname.lower().endswith("google.com") and existing_name.lower() not in {value["name"].lower() for value in links}:
                links.append({"name": existing_name[:120], "url": existing_url[:700]})
        if name and name.lower() not in {entry["name"].lower() for entry in links}:
            links.append({"name": name[:120], "url": url[:700]})
        item["sourceLinks"] = links[:8]
    return item


def merge_duplicate_source(existing, source, *, country=None, category=None, is_breaking=None, summary=None, source_url=None):
    """Merge publisher evidence and retain the summary that established a breaking signal."""
    merge_source_evidence(existing, source, source_url)
    was_breaking = bool(existing.get("isBreaking"))
    if is_breaking is not None:
        existing["isBreaking"] = bool(was_breaking or is_breaking)
        if is_breaking and not was_breaking and summary:
            existing["summary"] = str(summary)[:420]
    is_global = country != "BD" if country is not None else category != "Bangladesh"
    if is_global:
        existing["alertScope"] = "global"
    return existing


ALERT_CLUSTER_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "at", "for", "with", "from",
    "after", "before", "over", "under", "as", "by", "is", "are", "was", "were", "be",
    "been", "being", "has", "have", "had", "will", "would", "could", "should", "this",
    "that", "these", "those", "says", "said", "reports", "report", "news", "breaking",
    "update", "latest", "live", "today", "yesterday", "জন", "জনের", "জনকে", "নিয়ে",
    "নিয়ে", "নিহত", "মারা", "গেছে", "গেল", "গেলো", "হয়েছে", "হয়েছে", "হলো", "হয়ে",
    "হয়ে", "এবং", "এক", "একটি", "দুই", "তিন", "চার", "পাঁচ", "এলাকায়", "এলাকায়",
    "জেলায়", "জেলায়", "দেশে", "দেশের", "বাংলাদেশে", "বাংলাদেশের",
}
ALERT_CLUSTER_LOCATIONS = (
    "dhaka", "ঢাকা", "chattogram", "chittagong", "চট্টগ্রাম", "sylhet", "সিলেট",
    "khulna", "খুলনা", "rajshahi", "রাজশাহী", "barishal", "বরিশাল", "rangpur", "রংপুর",
    "mymensingh", "ময়মনসিংহ", "cox's bazar", "কক্সবাজার", "jashore", "jessore", "যশোর",
    "gazipur", "গাজীপুর", "narayanganj", "নারায়ণগঞ্জ", "নারায়ণগঞ্জ", "cumilla", "কুমিল্লা",
    "feni", "ফেনী", "noakhali", "নোয়াখালী", "kurigram", "কুড়িগ্রাম", "sunamganj", "সুনামগঞ্জ",
    "satkhira", "সাতক্ষীরা", "bogura", "bogra", "বগুড়া", "pabna", "পাবনা", "tangail", "টাঙ্গাইল",
    "bandarban", "বান্দরবান", "rangamati", "রাঙামাটি", "bhola", "ভোলা", "patuakhali", "পটুয়াখালী",
    "bangladesh", "বাংলাদেশ",
)
ALERT_CLUSTER_TYPES = (
    ("flood", re.compile(r"(?:flood|flooding|flash flood|বন্যা|জলোচ্ছ্বাস)", re.I)),
    ("cyclone", re.compile(r"(?:cyclone|hurricane|typhoon|ঘূর্ণিঝড়|ঘূর্ণিঝড়)", re.I)),
    ("earthquake", re.compile(r"(?:earthquake|ভূমিকম্প)", re.I)),
    ("landslide", re.compile(r"(?:landslide|পাহাড়ধস|পাহাড়ধস)", re.I)),
    ("wildfire", re.compile(r"(?:wildfire|দাবানল)", re.I)),
    ("heatwave", re.compile(r"(?:heat ?wave|তাপপ্রবাহ)", re.I)),
    ("storm", re.compile(r"(?:storm|heavy rain|rainfall|lightning|tornado|tsunami|ঝড়|ঝড়|বৃষ্টি|বজ্রপাত|কালবৈশাখী)", re.I)),
    ("attack", re.compile(r"(?:ককটেল|বোমা|বিস্ফোরণ|অগ্নিসংযোগ|আগুন|ভাঙচুর|ভাংচুর|সশস্ত্র হামলা|হামলা|arson|bomb(?:ing)?|blast|explosion|fire|attack on|set on fire)", re.I)),
    ("fire", re.compile(r"(?:fire|আগুন|অগ্নিকাণ্ড)", re.I)),
    ("explosion", re.compile(r"(?:explosion|blast|বিস্ফোরণ)", re.I)),
    ("crash", re.compile(r"(?:accident|crash|collision|derailment|capsiz|দুর্ঘটনা|নৌকাডুবি|ট্রেন দুর্ঘটনা)", re.I)),
    ("murder", re.compile(r"(?:murder|homicide|খুন|হত্যা)", re.I)),
    ("violence", re.compile(r"(?:shooting|clash|riot|armed attack|সংঘর্ষ|গুলিবর্ষণ|গুলি চালনা|হামলা)", re.I)),
    ("political", re.compile(r"(?:referendum|গণভোট|গণঅভ্যুত্থান|পদত্যাগ|ক্ষমতাচ্যুত|জরুরি অবস্থা|curfew|resign|ousted)", re.I)),
)


def alert_event_type(item):
    text = " ".join(str(item.get(field) or "") for field in ("title", "summary", "previewSummary"))
    for event_type, pattern in ALERT_CLUSTER_TYPES:
        if pattern.search(text):
            return event_type
    return "general"


def alert_event_tokens(item):
    text = " ".join(str(item.get(field) or "") for field in ("title", "summary", "previewSummary")).lower()
    tokens = {
        token for token in re.findall(r"[\w]+", text, flags=re.UNICODE)
        if len(token) > 1 and token not in ALERT_CLUSTER_STOPWORDS and not token.isdigit()
    }
    tokens.update("number:" + number for number in re.findall(r"\d+", text))
    tokens.add("event:" + alert_event_type(item))
    return tokens


def alert_event_anchor_tokens(item):
    """Extract target/person anchors while ignoring generic incident and district words."""
    text = " ".join(str(item.get(field) or "") for field in ("title", "summary", "previewSummary")).lower()
    generic = {
        "the", "and", "for", "with", "from", "into", "after", "before", "near",
        "আগুন", "আগুনে", "আগুনের", "অগ্নিকাণ্ড", "অগ্নিসংযোগ", "বিস্ফোরণ", "বোমা", "ককটেল",
        "হামলা", "হামলার", "ভাঙচুর", "ভাংচুর", "পুড়িয়ে", "পুড়িয়ে", "পুড়েছে", "পুড়েছে",
        "বাড়ি", "বাড়ি", "বাড়িতে", "বাড়িতে", "বাড়ির", "বাড়ির", "ঘর", "ঘরে", "বাসা",
        "থানা", "থানায়", "থানায়", "এমপি", "সংসদ", "সদস্য", "নেতা", "নেতার", "নেতাকর্মী",
        "নিষিদ্ধ", "ঘোষিত", "আওয়ামী", "লীগ", "কার্যালয়ে", "কার্যালয়", "কার্যালয়ের",
        "fire", "arson", "burn", "burned", "burnt", "house", "home", "residence",
        "explosion", "blast", "bomb", "cocktail", "attack", "attacked", "vandalism",
        "station", "police", "mp", "parliament", "member", "leader", "party",
        "dhaka", "ঢাকা", "faridpur", "ফরিদপুর", "gazipur", "গাজীপুর", "gopalganj", "গোপালগঞ্জ",
        "kishoreganj", "কিশোরগঞ্জ", "madaripur", "মাদারীপুর", "manikganj", "মানিকগঞ্জ",
        "munshiganj", "মুন্সীগঞ্জ", "narayanganj", "নারায়ণগঞ্জ", "narsingdi", "নরসিংদী",
        "rajbari", "রাজবাড়ী", "shariatpur", "শরীয়তপুর", "tangail", "টাঙ্গাইল",
        "pabna", "পাবনা", "rajshahi", "রাজশাহী", "bogura", "বগুড়া", "chattogram", "চট্টগ্রাম",
        "bangladesh", "বাংলাদেশ",
    }
    tokens = {token for token in re.findall(r"[\w]+", text, flags=re.UNICODE) if len(token) > 1 and token not in generic and not token.isdigit()}
    anchors = set()
    district_prefixes = (
        "ঢাকা", "dhaka", "ফরিদপুর", "faridpur", "গাজীপুর", "gazipur", "গোপালগঞ্জ", "gopalganj",
        "কিশোরগঞ্জ", "kishoreganj", "মাদারীপুর", "madaripur", "মানিকগঞ্জ", "manikganj",
        "মুন্সীগঞ্জ", "munshiganj", "নারায়ণগঞ্জ", "নারায়ণগঞ্জ", "narayanganj", "নরসিংদী", "narsingdi",
        "রাজবাড়ী", "রাজবাড়ী", "rajbari", "শরীয়তপুর", "শরিয়তপুর", "shariatpur", "টাঙ্গাইল", "tangail",
        "পাবনা", "pabna", "রাজশাহী", "rajshahi", "বগুড়া", "বগুড়া", "bogura", "চট্টগ্রাম", "chattogram",
    )
    for token in tokens:
        if any(token.startswith(prefix) for prefix in district_prefixes):
            continue
        if token.startswith("সেলিম") or token.startswith("selim"):
            anchors.add("name:selim")
        elif token.startswith("মোসাদ্দিক") or token.startswith("mosaddik"):
            anchors.add("name:mosaddik")
        else:
            anchors.add(token)
    if re.search(r"(?:এমপি|সংসদ সদস্য|member of parliament|\bmp\b)", text, re.I):
        anchors.add("target:mp-residence")
    if re.search(r"(?:থানা|পুলিশ স্টেশন|police station)", text, re.I):
        anchors.add("target:police-station")
    return anchors


def alert_event_locations(item):
    """Return specific Bangladesh districts mentioned by the story, never a country-wide token."""
    text = " ".join(str(item.get(field) or "") for field in ("title", "summary", "previewSummary")).lower()
    aliases = (
        ("dhaka", ("dhaka", "ঢাকা")), ("faridpur", ("faridpur", "ফরিদপুর")),
        ("gazipur", ("gazipur", "গাজীপুর")), ("gopalganj", ("gopalganj", "গোপালগঞ্জ")),
        ("kishoreganj", ("kishoreganj", "কিশোরগঞ্জ")), ("madaripur", ("madaripur", "মাদারীপুর")),
        ("manikganj", ("manikganj", "মানিকগঞ্জ")), ("munshiganj", ("munshiganj", "মুন্সীগঞ্জ")),
        ("narayanganj", ("narayanganj", "নারায়ণগঞ্জ", "নারায়ণগঞ্জ")), ("narsingdi", ("narsingdi", "নরসিংদী")),
        ("rajbari", ("rajbari", "রাজবাড়ী", "রাজবাড়ী")), ("shariatpur", ("shariatpur", "শরীয়তপুর", "শরিয়তপুর")),
        ("tangail", ("tangail", "টাঙ্গাইল")),
        ("bandarban", ("bandarban", "বান্দরবান")), ("brahmanbaria", ("brahmanbaria", "ব্রাহ্মণবাড়িয়া", "ব্রাহ্মণবাড়িয়া")),
        ("chandpur", ("chandpur", "চাঁদপুর")), ("chattogram", ("chattogram", "chittagong", "চট্টগ্রাম")),
        ("cumilla", ("cumilla", "comilla", "কুমিল্লা")), ("coxsbazar", ("cox's bazar", "cox bazar", "কক্সবাজার")),
        ("feni", ("feni", "ফেনী")), ("khagrachhari", ("khagrachhari", "খাগড়াছড়ি", "খাগড়াছড়ি")),
        ("lakshmipur", ("lakshmipur", "লক্ষ্মীপুর")), ("noakhali", ("noakhali", "নোয়াখালী", "নোয়াখালী")),
        ("rangamati", ("rangamati", "রাঙামাটি")),
        ("bogura", ("bogura", "bogra", "বগুড়া", "বগুড়া")), ("joypurhat", ("joypurhat", "জয়পুরহাট", "জয়পুরহাট")),
        ("naogaon", ("naogaon", "নওগাঁ")), ("natore", ("natore", "নাটোর")),
        ("chapainawabganj", ("chapainawabganj", "চাঁপাইনবাবগঞ্জ")), ("pabna", ("pabna", "পাবনা")),
        ("rajshahi", ("rajshahi", "রাজশাহী")), ("sirajganj", ("sirajganj", "সিরাজগঞ্জ")),
        ("bagerhat", ("bagerhat", "বাগেরহাট")), ("chuadanga", ("chuadanga", "চুয়াডাঙ্গা", "চুয়াডাঙ্গা")),
        ("jashore", ("jashore", "jessore", "যশোর")), ("jhenaidah", ("jhenaidah", "ঝিনাইদহ")),
        ("khulna", ("khulna", "খুলনা")), ("kushtia", ("kushtia", "কুষ্টিয়া", "কুষ্টিয়া")),
        ("magura", ("magura", "মাগুরা")), ("meherpur", ("meherpur", "মেহেরপুর")),
        ("narail", ("narail", "নড়াইল", "নড়াইল")), ("satkhira", ("satkhira", "সাতক্ষীরা")),
        ("barguna", ("barguna", "বরগুনা")), ("barishal", ("barishal", "বরিশাল")),
        ("bhola", ("bhola", "ভোলা")), ("jhalokathi", ("jhalokathi", "ঝালকাঠি")),
        ("patuakhali", ("patuakhali", "পটুয়াখালী", "পটুয়াখালী")), ("pirojpur", ("pirojpur", "পিরোজপুর")),
        ("habiganj", ("habiganj", "হবিগঞ্জ")), ("moulvibazar", ("moulvibazar", "মৌলভীবাজার")),
        ("sunamganj", ("sunamganj", "সুনামগঞ্জ")), ("sylhet", ("sylhet", "সিলেট")),
        ("dinajpur", ("dinajpur", "দিনাজপুর")), ("gaibandha", ("gaibandha", "গাইবান্ধা")),
        ("kurigram", ("kurigram", "কুড়িগ্রাম", "কুড়িগ্রাম")), ("lalmonirhat", ("lalmonirhat", "লালমনিরহাট")),
        ("nilphamari", ("nilphamari", "নীলফামারী")), ("panchagarh", ("panchagarh", "পঞ্চগড়", "পঞ্চগড়")),
        ("rangpur", ("rangpur", "রংপুর")), ("thakurgaon", ("thakurgaon", "ঠাকুরগাঁও")),
        ("jamalpur", ("jamalpur", "জামালপুর")), ("mymensingh", ("mymensingh", "ময়মনসিংহ", "ময়মনসিংহ")),
        ("netrokona", ("netrokona", "নেত্রকোণা", "নেত্রকোনা")), ("sherpur", ("sherpur", "শেরপুর")),
    )
    return {canonical for canonical, names in aliases if any(name in text for name in names)}


def alert_event_matches(left, right):
    """Conservatively match differently worded coverage of the same recent incident."""
    left_locations, right_locations = alert_event_locations(left), alert_event_locations(right)
    # Multi-district summaries are ambiguous/contaminated; do not merge them.
    if len(left_locations) > 1 or len(right_locations) > 1:
        return False
    if left_locations and right_locations and left_locations != right_locations:
        return False
    left_text = " ".join(str(left.get(field) or "") for field in ("title", "summary", "previewSummary")).lower()
    right_text = " ".join(str(right.get(field) or "") for field in ("title", "summary", "previewSummary")).lower()
    named_people = (("selim", re.compile(r"(?:সেলিম|selim)", re.I)), ("mosaddik", re.compile(r"(?:মোসাদ্দিক|mosaddik)", re.I)))
    left_names = {name for name, pattern in named_people if pattern.search(left_text)}
    right_names = {name for name, pattern in named_people if pattern.search(right_text)}
    if left_names and right_names and not (left_names & right_names):
        return False
    if key_for(left) == key_for(right):
        return True
    # A publisher may publish a follow-up under a new URL; source overlap alone
    # must not block matching when district, target/person and incident anchors agree.
    left_type, right_type = alert_event_type(left), alert_event_type(right)
    if left_type != right_type or left_type == "general":
        return False
    try:
        left_time = datetime.fromisoformat(str(left.get("publishedAt") or left.get("pubDate") or "").replace("Z", "+00:00"))
        right_time = datetime.fromisoformat(str(right.get("publishedAt") or right.get("pubDate") or "").replace("Z", "+00:00"))
        if left_time.tzinfo is None:
            left_time = left_time.replace(tzinfo=timezone.utc)
        if right_time.tzinfo is None:
            right_time = right_time.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    window = 480 if left_type in {"attack", "fire", "explosion", "violence", "murder", "crash"} else (360 if left_type in {"flood", "cyclone", "earthquake", "landslide", "wildfire", "heatwave", "storm"} else 180)
    if abs((left_time - right_time).total_seconds()) > window * 60:
        return False
    shared_locations = left_locations & right_locations
    if shared_locations:
        left_anchors, right_anchors = alert_event_anchor_tokens(left), alert_event_anchor_tokens(right)
        left_names = {value for value in left_anchors if value.startswith("name:")}
        right_names = {value for value in right_anchors if value.startswith("name:")}
        if left_names and right_names and not (left_names & right_names):
            return False
        left_targets = {value for value in left_anchors if value.startswith("target:")}
        right_targets = {value for value in right_anchors if value.startswith("target:")}
        if (left_targets or right_targets) and not (left_targets & right_targets):
            return False
        if not (left_anchors & right_anchors):
            return False
    left_numbers = set(re.findall(r"\d+", str(left.get("title") or "")))
    right_numbers = set(re.findall(r"\d+", str(right.get("title") or "")))
    if left_numbers and right_numbers and not (left_numbers & right_numbers):
        return False
    if shared_locations and "target:mp-residence" in (left_anchors & right_anchors):
        # Same district, same MP-residence target, compatible person names and incident window.
        return True
    left_tokens, right_tokens = alert_event_tokens(left), alert_event_tokens(right)
    shared = left_tokens & right_tokens
    if len(shared) < 3:
        return False
    jaccard = len(shared) / max(1, len(left_tokens | right_tokens))
    overlap = len(shared) / max(1, min(len(left_tokens), len(right_tokens)))
    if shared_locations:
        return jaccard >= 0.18 or overlap >= 0.42
    return jaccard >= 0.28 and overlap >= 0.5


def build_alert_items(items, now=None):
    """Build a separate, alert-only event stream without changing the public news cards."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    candidates = []
    for original in items or []:
        if not isinstance(original, dict) or not str(original.get("title") or "").strip():
            continue
        text = " ".join(str(original.get(field) or "") for field in ("title", "summary", "previewSummary"))
        if not (BREAKING_EVENT_RE.search(text) or ALERT_SIGNAL_RE.search(text)) or BREAKING_FOLLOWUP_RE.search(text):
            continue
        try:
            published = datetime.fromisoformat(str(original.get("publishedAt") or original.get("pubDate") or "").replace("Z", "+00:00"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        age_minutes = (current - published).total_seconds() / 60
        if age_minutes < -5 or age_minutes > 24 * 60:
            continue
        item = dict(original)
        merge_source_evidence(item, item.get("source") or item.get("publisherName") or "")
        candidates.append(item)

    candidates.sort(key=lambda item: str(item.get("publishedAt") or item.get("pubDate") or ""), reverse=True)
    clusters = []
    for item in candidates:
        match = next((cluster for cluster in clusters if alert_event_matches(item, {**cluster["item"], "sourceEvidence": cluster["sources"]})), None)
        if match is None:
            clusters.append({"item": dict(item), "sources": list(item.get("sourceEvidence") or []), "links": list(item.get("sourceLinks") or []), "canonicalKey": key_for(item), "canonicalPublishedAt": str(item.get("publishedAt") or item.get("pubDate") or "")})
            continue
        for source in item.get("sourceEvidence") or []:
            canonical = canonical_publisher_name(source)
            if canonical and canonical.lower() not in {str(value).lower() for value in match["sources"]}:
                match["sources"].append(canonical)
        for link in item.get("sourceLinks") or []:
            if not isinstance(link, dict):
                continue
            name, url = canonical_publisher_name(link.get("name")), str(link.get("url") or "")
            try:
                parsed = urlparse(url)
            except ValueError:
                continue
            if parsed.scheme == "https" and parsed.hostname and not parsed.hostname.lower().endswith("google.com"):
                if not any(str(old.get("name", "")).lower() == name.lower() for old in match["links"] if isinstance(old, dict)):
                    match["links"].append({"name": name, "url": url[:700]})
        current_stamp = str(match["item"].get("publishedAt") or "")
        incoming_stamp = str(item.get("publishedAt") or "")
        if incoming_stamp > current_stamp:
            match["item"]["publishedAt"] = incoming_stamp
        canonical_stamp = str(match.get("canonicalPublishedAt") or "")
        if incoming_stamp and (not canonical_stamp or incoming_stamp < canonical_stamp):
            match["canonicalPublishedAt"] = incoming_stamp
            match["canonicalKey"] = key_for(item)
        if not match["item"].get("summary") and item.get("summary"):
            match["item"]["summary"] = item["summary"]

    result = []
    for cluster in clusters:
        item = cluster["item"]
        item["sourceEvidence"] = cluster["sources"][:12]
        item["sourceLinks"] = cluster["links"][:8]
        item["corroborationCount"] = len(item["sourceEvidence"])
        base_key = cluster.get("canonicalKey") or key_for(item)
        item["alertEventId"] = hashlib.sha256(base_key.encode("utf-8")).hexdigest()[:32]
        result.append(item)
    return result


def read_previous_weather():
    """Load cached weather cards so preview metadata can be reused across RSS refreshes."""
    try:
        with open(OUTPUT, "r", encoding="utf-8") as file:
            payload = json.load(file)
        weather = payload.get("weatherItems", []) if isinstance(payload, dict) else []
        return [item for item in weather if isinstance(item, dict) and item.get("title")]
    except (OSError, json.JSONDecodeError, TypeError):
        return []


def read_breaking_history():
    """Load a 30-day archive of headlines previously detected as breaking."""
    try:
        with open(OUTPUT, "r", encoding="utf-8") as file:
            payload = json.load(file)
        history = payload.get("breakingHistory", []) if isinstance(payload, dict) else []
        cutoff = datetime.now(timezone.utc) - timedelta(days=BREAKING_HISTORY_DAYS)
        retained = []
        for item in history:
            if not isinstance(item, dict) or not item.get("title") or not item.get("link", "").startswith("https://"):
                continue
            # Purge entries misclassified by older, overly broad event keywords.
            story_text = str(item.get("title") or "") + " " + str(item.get("summary") or item.get("previewSummary") or "")
            if not BREAKING_EVENT_RE.search(story_text) or BREAKING_FOLLOWUP_RE.search(story_text):
                continue
            stamp_text = item.get("detectedAt") or item.get("publishedAt")
            try:
                stamp = datetime.fromisoformat(stamp_text.replace("Z", "+00:00")) if stamp_text else None
                if stamp and stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=timezone.utc)
            except (ValueError, AttributeError):
                stamp = None
            if stamp and stamp >= cutoff:
                retained.append(item)
        return retained
    except (OSError, json.JSONDecodeError, TypeError):
        return []


def within_feed_retention(item, now=None):
    """Keep dated stories from today and the previous 89 Bangladesh calendar days."""
    if not isinstance(item, dict):
        return False
    stamp = item.get("publishedAt")
    try:
        parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")) if stamp else None
        if parsed is None:
            return False
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        parsed_utc = parsed.astimezone(timezone.utc)
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        age = current.astimezone(timezone.utc) - parsed_utc
        if age < timedelta(minutes=-5):
            return False
        today_bd = current.astimezone(BANGLADESH_TZ).date()
        published_bd = parsed_utc.astimezone(BANGLADESH_TZ).date()
        oldest_kept = today_bd - timedelta(days=FEED_RETENTION_DAYS - 1)
        return oldest_kept <= published_bd <= today_bd
    except (ValueError, TypeError, AttributeError, OverflowError):
        return False


def annotate_seen_items(items, previous, now=None):
    """Persist first discovery time and mark only newly discovered stories as this run's batch."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    now_iso = current.astimezone(timezone.utc).isoformat()
    previous_by_key = {key_for(item): item for item in previous if key_for(item)}
    for item in items:
        old = previous_by_key.get(key_for(item))
        if old:
            item["firstSeenAt"] = old.get("firstSeenAt") or old.get("publishedAt") or now_iso
            item["latestBatchAt"] = old.get("latestBatchAt") or ""
        else:
            item["firstSeenAt"] = now_iso
            item["latestBatchAt"] = now_iso
    return items


def read_previous_snapshot(allow_legacy_bootstrap=False):
    """Read both public partitions; recover the pre-split snapshot once if the archive was not committed."""
    combined = []
    seen = set()
    baseline_available = False
    archive_paths = [Path(LEGACY_ARCHIVE_OUTPUT), Path(ARCHIVE_OUTPUT)]
    if ARCHIVE_DIR.exists():
        archive_paths.extend(sorted(path for path in ARCHIVE_DIR.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]*.json") if path.is_file()))
    for path in (Path(OUTPUT), *archive_paths):
        try:
            with path.open("r", encoding="utf-8") as file:
                payload = json.load(file)
            if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                continue
            baseline_available = True
            for raw_item in payload["items"]:
                if not isinstance(raw_item, dict):
                    continue
                key = key_for(raw_item)
                if key and key not in seen:
                    seen.add(key)
                    combined.append(dict(raw_item))
        except (OSError, json.JSONDecodeError, TypeError):
            continue

    # One-time migration safety net: the original 90-day snapshot is pinned to an immutable commit.
    # It is only read when the two new partitions contain far fewer than the expected retained set.
    if allow_legacy_bootstrap and len(combined) < 5000 and LEGACY_FEED_SEED_URL:
        try:
            request = urllib.request.Request(LEGACY_FEED_SEED_URL, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=30) as response:
                legacy_payload = json.loads(response.read(25_000_000).decode("utf-8"))
            legacy_items = legacy_payload.get("items", []) if isinstance(legacy_payload, dict) else []
            recovered = 0
            for raw_item in legacy_items:
                if not isinstance(raw_item, dict):
                    continue
                key = key_for(raw_item)
                if key and key not in seen:
                    seen.add(key)
                    combined.append(dict(raw_item))
                    recovered += 1
            if recovered:
                baseline_available = True
                print("Legacy archive bootstrap: recovered", recovered, "historical headlines from the pinned pre-split snapshot.")
        except Exception as exc:
            print("WARNING: legacy archive bootstrap unavailable:", type(exc).__name__, str(exc)[:160])
    return combined, baseline_available


def retained_previous_items(items, now=None):
    retained = []
    for raw_item in items:
        item = dict(raw_item)
        if (not item.get("title")
                or not str(item.get("link") or "").startswith("https://")
                or not within_feed_retention(item, now)):
            continue
        # Re-evaluate retained headlines instead of clearing the flag. A story can
        # remain in the feed after it falls out of a publisher's short RSS window.
        item["subCategory"] = classify_subcategory(item)
        item["isBreaking"] = is_recent_breaking(
            item.get("title", ""),
            item.get("publishedAt"),
            "retained-feed",
            item.get("source") or item.get("publisherName", ""),
            item.get("summary") or item.get("previewSummary", ""),
            now=now,
        )
        retained.append(item)
    return retained


def read_previous():
    items, _baseline_available = read_previous_snapshot()
    return retained_previous_items(items)

def is_weather_disaster_story(title, summary="", published=None, now=None):
    """Only accept weather/disaster stories with a credible, recent publication date."""
    if not WEATHER_DISASTER_RE.search((title or "") + " " + (summary or "")) or not published:
        return False
    try:
        stamp = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        age = current - stamp.astimezone(timezone.utc)
        return timedelta(minutes=-5) <= age <= timedelta(days=7)
    except (ValueError, TypeError, AttributeError):
        return False

def is_recent_weather_alert(title, summary="", published=None, now=None):
    """Allow current severe weather/disaster warnings to stay eligible for up to three hours."""
    text = (title or "") + " " + (summary or "")
    if not WEATHER_DISASTER_RE.search(text) or not WEATHER_SEVERITY_RE.search(text) or not published:
        return False
    try:
        stamp = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        age = current - stamp.astimezone(timezone.utc)
        return timedelta(minutes=-5) <= age <= timedelta(minutes=180)
    except (ValueError, TypeError, AttributeError):
        return False


def calculate_feed_changes(current_items, previous_items, previous_raw_items, baseline_available):
    """Compare headline identities and content without counting updates as additions."""
    previous_by_key = {key_for(item): item for item in previous_items if key_for(item)}
    previous_raw_keys = {key_for(item) for item in previous_raw_items if key_for(item)}
    current_keys = {key_for(item) for item in current_items if key_for(item)}
    meaningful_fields = ("title", "link", "source", "publishedAt", "category", "subCategory", "summary", "image",
                         "publisherUrl", "publisherName", "previewTitle", "previewSummary",
                         "previewImage", "iframeAllowed")
    added = sum(1 for item in current_items if key_for(item) not in previous_by_key)
    updated = sum(
        1 for item in current_items
        if key_for(item) in previous_by_key and any(
            item.get(field) != previous_by_key[key_for(item)].get(field) for field in meaningful_fields
        )
    )
    unchanged = max(0, len(current_items) - added - updated)
    return {
        "added": added,
        "updated": updated,
        "unchanged": unchanged,
        "removed": len(previous_raw_keys - current_keys) if baseline_available else None,
        "previous": len(previous_raw_keys) if baseline_available else None,
        "net_change": len(current_keys) - len(previous_raw_keys) if baseline_available else None,
        "baseline_available": bool(baseline_available),
    }


def split_feed_items(items, now=None):
    """Partition retained headlines so the initial page never downloads its 90-day archive."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    latest, archive = [], []
    for item in items:
        try:
            stamp = datetime.fromisoformat(str(item.get("publishedAt") or "").replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            age = (current.astimezone(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds()
        except (ValueError, TypeError, AttributeError, OverflowError):
            continue
        if age < -5 * 60:
            continue
        if age < 24 * 60 * 60:
            latest.append(item)
        else:
            archive.append(item)
    return latest, archive


def feed_content_metrics(items, weather_items=None, now=None):
    """Count the same time windows and image URL fields used by the live News page."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    preview_fields = ("previewScreenshot", "previewImage", "image", "imageUrl", "thumbnail", "thumbnailUrl", "enclosureUrl")
    latest_24h = archive = latest_tag_15m = image_preview_urls = bd_slider_candidates = 0
    for item in items:
        try:
            stamp = datetime.fromisoformat(str(item.get("publishedAt") or "").replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            age_seconds = (current.astimezone(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds()
        except (ValueError, TypeError, AttributeError, OverflowError):
            continue
        is_recent = -5 * 60 <= age_seconds < 24 * 60 * 60
        is_latest_tag = -5 * 60 <= age_seconds <= 15 * 60
        has_preview_url = any(str(item.get(field) or "").startswith("https://") for field in preview_fields)
        is_slider_age = -5 * 60 <= age_seconds <= 60 * 60
        if is_recent:
            latest_24h += 1
        elif age_seconds >= 24 * 60 * 60:
            archive += 1
        if is_latest_tag:
            latest_tag_15m += 1
        if is_slider_age and item.get("category") == "Bangladesh" and has_preview_url:
            bd_slider_candidates += 1
        if has_preview_url:
            image_preview_urls += 1
    weather_items = weather_items if isinstance(weather_items, list) else []
    weather_cards_with_preview = sum(
        1 for item in weather_items
        if isinstance(item, dict) and any(str(item.get(field) or "").startswith("https://") for field in preview_fields)
    )
    return {
        "latest_24h": latest_24h,
        "archive": archive,
        "latest_tag_15m": latest_tag_15m,
        "image_preview_urls": image_preview_urls,
        "bd_slider_preview_candidates": bd_slider_candidates,
        "bd_slider_window_minutes": 60,
        "bd_slider_media_required": True,
        "bd_slider_image_required": True,
        "weather_cards": len(weather_items),
        "weather_cards_with_preview": weather_cards_with_preview,
    }


def validate_feed_payload(payload):
    """Validate the generated main feed before it can be committed."""
    issues = []
    if not isinstance(payload, dict):
        return {"valid": False, "invalid": 1, "duplicates": 0, "issues": ["root is not an object"]}
    items = payload.get("items")
    if not isinstance(items, list):
        return {"valid": False, "invalid": 1, "duplicates": 0, "issues": ["items is not an array"]}
    seen = set()
    invalid = 0
    duplicates = 0
    allowed_categories = {"Bangladesh", "World", "Technology"}
    allowed_subcategories = {
        category: set(SUBCATEGORY_NAMES.get(category, ())) | {DEFAULT_SUBCATEGORY}
        for category in allowed_categories
    }
    for item in items:
        if not isinstance(item, dict):
            invalid += 1
            continue
        key = key_for(item)
        if (not item.get("title") or not str(item.get("link") or "").startswith("https://")
                or not item.get("publishedAt") or item.get("category") not in allowed_categories
                or item.get("subCategory") not in allowed_subcategories.get(item.get("category"), set())):
            invalid += 1
        if not key or key in seen:
            duplicates += 1
        elif key:
            seen.add(key)
    if not isinstance(payload.get("weatherItems"), list):
        issues.append("weatherItems is not an array")
    if invalid:
        issues.append("invalid main-feed items: " + str(invalid))
    if duplicates:
        issues.append("duplicate or empty headline keys: " + str(duplicates))
    return {"valid": not issues and invalid == 0 and duplicates == 0, "invalid": invalid, "duplicates": duplicates, "issues": issues}


def format_signed(value):
    if value is None:
        return "not_available"
    return ("+" if value > 0 else "") + str(value)


def main():
    previous_raw, baseline_available = read_previous_snapshot(allow_legacy_bootstrap=True)
    previous = retained_previous_items(previous_raw)
    previous_weather = read_previous_weather()
    breaking_history = read_breaking_history()
    collected, seen = [], set()
    collected_by_key = {}
    breaking_url_budget = {"remaining": 12}
    weather_url_budget = {"remaining": 10}
    successful_feeds = 0
    feed_failures = []

    # Direct publisher RSS feeds complement Google News and provide original article links.
    for source, feed_url in DIRECT_FEEDS:
        try:
            request = urllib.request.Request(feed_url, headers=HEADERS)
            with urlopen_with_retry(request, timeout=6, attempts=1) as response:
                root = parse_feed_xml(response.read())
            nodes = feed_items(root)
            for node in nodes:
                title = clean(child_text(node, "title"))
                link = clean(child_text(node, "link"))
                published_raw = child_text(node, "pubDate", "published", "updated", "date")
                published = parse_date(published_raw)
                summary_raw = child_text(node, "description", "summary", "content")
                summary = clean(summary_raw)[:420]
                if not title or not link.startswith("https://"):
                    continue
                category = classify_direct_item(title, link, source)
                item = {
                    "title": title, "link": link, "source": source,
                    "publishedAt": published, "category": category,
                    "isBreaking": is_recent_breaking(title, published, "direct-rss", source, summary),
                    "summary": summary, "image": image_for(node), "videoUrl": video_for(node),
                    "publisherUrl": link, "publisherName": source,
                    "previewTitle": title, "previewSummary": summary,
                    "previewImage": image_for(node),
                    "previewCheckedAt": datetime.now(timezone.utc).isoformat(),
                    "sourceEvidence": [],
                }
                merge_source_evidence(item, source, link)
                key = key_for(item)
                if not key:
                    continue
                if key in seen:
                    existing = collected_by_key.get(key)
                    if existing:
                        merge_duplicate_source(existing, source, category=item["category"], is_breaking=item.get("isBreaking"), summary=item.get("summary"), source_url=link)
                    continue
                seen.add(key)
                collected_by_key[key] = item
                collected.append(item)
            successful_feeds += 1
        except Exception as exc:
            feed_failures.append(f"{source}: {type(exc).__name__}")
            print("Direct RSS error for", source, ":", type(exc).__name__, str(exc)[:180])

    for label, query, language, country, edition in QUERIES:
        params = urllib.parse.urlencode({"q": query, "hl": language, "gl": country, "ceid": edition})
        request = urllib.request.Request("https://news.google.com/rss/search?" + params, headers=HEADERS)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                root = ET.fromstring(response.read())
            for node in root.findall("./channel/item"):
                title = clean(node.findtext("title"))
                link = clean(node.findtext("link"))
                source_node = node.find("source")
                source = clean(source_node.text if source_node is not None else "") or "Google News"
                published = parse_date(node.findtext("pubDate"))
                if not title or not link.startswith("https://"):
                    continue
                summary = clean(node.findtext("description"))[:420]
                item = {
                    "title": title, "link": link, "source": source,
                    "publishedAt": published, "category": label,
                    "isBreaking": is_recent_breaking(title, published, query, summary=summary),
                    "summary": summary,
                    "image": image_for(node), "previewImage": image_for(node),
                    "videoUrl": video_for(node), "publisherUrl": "", "publisherName": source,
                    "sourceEvidence": [],
                }
                item["publisherUrl"] = resolve_alert_publisher_url(item, breaking_url_budget)
                merge_source_evidence(item, source, item["publisherUrl"])
                key = key_for(item)
                if not key:
                    continue
                if key in seen:
                    existing = collected_by_key.get(key)
                    if existing:
                        merge_duplicate_source(existing, source, country=country, is_breaking=item.get("isBreaking"), summary=item.get("summary"), source_url=item["publisherUrl"])
                    continue
                seen.add(key)
                collected_by_key[key] = item
                collected.append(item)
            successful_feeds += 1
        except Exception as exc:
            feed_failures.append(f"Google News {label} ({query}): {type(exc).__name__}")
            print("Feed error for", label, repr(query), ":", exc)


    # Keep a separate, date-checked stream for the desktop weather/disaster cards.
    weather_collected, weather_seen = [], set()
    weather_by_key = {}
    for query, language, country, edition in WEATHER_QUERIES:
        params = urllib.parse.urlencode({"q": query, "hl": language, "gl": country, "ceid": edition})
        request = urllib.request.Request("https://news.google.com/rss/search?" + params, headers=HEADERS)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                root = parse_feed_xml(response.read())
            for node in feed_items(root):
                title = clean(child_text(node, "title"))
                link = clean(child_text(node, "link"))
                summary = clean(child_text(node, "description", "summary", "content"))[:420]
                published = parse_date(child_text(node, "pubDate", "published", "updated", "date"))
                source_node = child_element(node, "source")
                source = clean((source_node.text or "") if source_node is not None else "") or "Original publisher"
                if not title or not link.startswith("https://") or not is_weather_disaster_story(title, summary, published):
                    continue
                item = {
                    "title": title, "link": link, "source": source,
                    "publishedAt": published, "summary": summary,
                    "publisherUrl": "", "publisherName": source,
                    "previewTitle": title, "previewSummary": summary,
                    "image": image_for(node), "previewImage": image_for(node),
                    "videoUrl": video_for(node),
                    "category": "Weather & Disasters",
                    "alertScope": "global" if country != "BD" else "bangladesh_candidate",
                    "isBreaking": is_recent_breaking(title, published, query, source, summary) or is_recent_weather_alert(title, summary, published),
                    "sourceEvidence": [],
                }
                item["publisherUrl"] = resolve_alert_publisher_url(item, weather_url_budget)
                merge_source_evidence(item, source, item["publisherUrl"])
                key = key_for(item)
                if not key:
                    continue
                if key in weather_seen:
                    existing = weather_by_key.get(key)
                    if existing:
                        merge_duplicate_source(existing, source, category="Weather & Disasters", is_breaking=item.get("isBreaking"), summary=item.get("summary"), source_url=item["publisherUrl"])
                    continue
                weather_seen.add(key)
                weather_by_key[key] = item
                weather_collected.append(item)
            successful_feeds += 1
        except Exception as exc:
            feed_failures.append(f"Weather/disaster ({query}): {type(exc).__name__}")
            print("Weather/disaster feed error for", repr(query), ":", type(exc).__name__, str(exc)[:180])
    weather_collected.sort(key=lambda x: x.get("publishedAt") or "", reverse=True)

    # Reuse existing weather-card previews, then fetch Open Graph images for new stories.
    old_weather_metadata = {key_for(item): item for item in previous_weather}
    for item in weather_collected:
        cached = old_weather_metadata.get(key_for(item), {})
        for field in ("publisherUrl", "publisherName", "previewTitle", "previewSummary",
                      "previewImage", "previewScreenshot", "previewCheckedAt", "previewMetadataStatus", "videoUrl"):
            if cached.get(field) not in (None, ""):
                item[field] = cached[field]
    weather_preview_candidates = weather_collected[:12]
    weather_enriched = 0
    weather_cached = 0
    weather_unavailable = 0
    weather_rss_fallback = 0
    for item in weather_preview_candidates:
        cached_image = weather_preview_image(item)
        if cached_image and preview_cache_is_fresh(item):
            item["previewImage"] = cached_image
            weather_cached += 1
            continue
        metadata = publisher_metadata(item.get("link", ""))
        if metadata:
            item.update(metadata)
            item["previewMetadataStatus"] = "success"
            weather_enriched += 1
        else:
            item["previewMetadataStatus"] = "fallback"
            weather_unavailable += 1
        item["publisherName"] = clean(item.get("publisherName") or item.get("source") or "Original publisher")
        item["previewTitle"] = clean(item.get("previewTitle") or item.get("title") or "")
        item["previewSummary"] = clean(item.get("previewSummary") or item.get("summary") or "")
        # RSS, Open Graph, Twitter Card, and structured metadata all remain valid preview sources.
        fallback_image = weather_preview_image(item)
        if fallback_image:
            if not item.get("previewImage"):
                weather_rss_fallback += 1
            item["previewImage"] = fallback_image
        item["previewCheckedAt"] = datetime.now(timezone.utc).isoformat()
    weather_items = weather_collected[:12]
    weather_with_preview = sum(1 for item in weather_items if item.get("previewImage"))
    print("Weather/disaster previews: candidates:", len(weather_preview_candidates),
          "metadata_fetched:", weather_enriched, "cached/reused:", weather_cached,
          "publisher_unavailable:", weather_unavailable, "RSS_image_fallback:", weather_rss_fallback,
          "with_preview_total:", weather_with_preview)

    # Reject undated or older-than-seven-day headlines before preview enrichment.
    collected = [item for item in collected if within_feed_retention(item)]

    # Reuse publisher metadata from the last feed run for unchanged stories.
    old_metadata = {key_for(item): item for item in previous}
    preview_fields = ("publisherUrl", "publisherName", "previewTitle", "previewSummary", "previewImage", "previewScreenshot", "iframeAllowed", "previewCheckedAt", "previewMetadataStatus")
    for item in collected:
        cached = old_metadata.get(key_for(item), {})
        for field in preview_fields:
            if cached.get(field) not in (None, ""):
                item[field] = cached[field]

    # Enrich the ten Bangladesh carousel candidates first; limit network work per run.
    sorted_items = sorted(collected, key=lambda x: x.get("publishedAt") or "", reverse=True)
    preview_candidates = [x for x in sorted_items if x.get("category") == "Bangladesh"][:10]
    preview_candidates += [x for x in sorted_items if x.get("category") != "Bangladesh"][:4]
    enriched = 0
    resolved_count = 0
    metadata_attempts = 0
    metadata_unavailable = 0
    metadata_cached = 0
    metadata_cached_success = 0
    metadata_cached_fallback = 0
    for item in preview_candidates:
        if preview_cache_is_fresh(item):
            metadata_cached += 1
            if item.get("previewMetadataStatus") == "success":
                metadata_cached_success += 1
            else:
                metadata_cached_fallback += 1
            continue
        source_link = item.get("link", "")
        resolved_link = resolve_google_news_url(source_link) if urlparse(source_link).hostname and urlparse(source_link).hostname.endswith("news.google.com") else source_link
        if resolved_link and resolved_link.startswith("https://"):
            item["publisherUrl"] = resolved_link
            resolved_count += int(resolved_link != source_link)
            metadata_attempts += 1
            metadata = publisher_metadata(resolved_link)
        else:
            metadata_attempts += 1
            metadata = {}
        if metadata:
            item.update(metadata)
            # Prefer publisher metadata, but never discard an image already supplied by RSS.
            if not item.get("previewImage"):
                item["previewImage"] = weather_preview_image(item)
            item["previewMetadataStatus"] = "success"
            enriched += 1
        else:
            metadata_unavailable += 1
            item["previewMetadataStatus"] = "fallback"
            # Keep useful RSS attribution and media when publisher pages block automated requests.
            item["publisherName"] = clean(item.get("publisherName") or item.get("source") or "Original publisher")
            item["previewTitle"] = clean(item.get("previewTitle") or item.get("title") or "")
            item["previewSummary"] = clean(item.get("previewSummary") or item.get("summary") or "")
            item["previewImage"] = item.get("previewImage") or weather_preview_image(item)
            item["previewCheckedAt"] = datetime.now(timezone.utc).isoformat()
    print("Publisher preview checks: attempted:", metadata_attempts, "metadata fetched:", enriched,
          "unavailable:", metadata_unavailable, "cached/reused:", metadata_cached,
          "cached_success:", metadata_cached_success, "cached_fallback:", metadata_cached_fallback,
          "Google News URLs resolved:", resolved_count)

    # Merge recent known-good items behind fresh results so a temporary RSS outage
    # doesn't shrink the feed or erase useful headlines.
    merged = []
    for item in collected + previous:
        key = key_for(item)
        if key in seen and item not in collected:
            continue
        if key not in seen:
            seen.add(key)
        # Only dated stories inside the configured 90-day retention window reach the public feed.
        if within_feed_retention(item):
            merged.append(item)
    # An empty but fresh feed is safer than leaving expired headlines visible.
    # Keep every unique story inside the configured retention window.
    selected = []
    selected_keys = set()
    for item in merged:
        category = item.get("category", "World")
        if category not in ("Bangladesh", "World", "Technology"):
            continue
        key = key_for(item)
        if not key or key in selected_keys:
            continue
        item["subCategory"] = classify_subcategory(item)
        selected_keys.add(key)
        selected.append(item)
    selected.sort(key=lambda x: x.get("publishedAt") or "", reverse=True)
    now_iso = datetime.now(timezone.utc).isoformat()
    annotate_seen_items(selected, previous, datetime.fromisoformat(now_iso))
    change_metrics = calculate_feed_changes(selected, previous, previous_raw, baseline_available)
    added_count = change_metrics["added"]
    updated_count = change_metrics["updated"]
    unchanged_count = change_metrics["unchanged"]
    removed_count = change_metrics["removed"]
    previous_count = change_metrics["previous"]
    net_change = change_metrics["net_change"]
    bd_count = sum(1 for x in selected if x.get("category") == "Bangladesh")
    if successful_feeds == 0:
        print("WARNING: all RSS requests failed; only retained headlines are available.")
    if len(selected) < 100 or bd_count < 50:
        print("WARNING: target not met by currently available sources. Total:", len(selected), "Bangladesh:", bd_count)
    history_by_title = {key_for(item): item for item in breaking_history}
    for item in collected:
        if not item.get("isBreaking"):
            continue
        key = key_for(item)
        if not key:
            continue
        history_by_title[key] = {
            "title": item.get("title", ""),
            "link": item.get("link", ""),
            "source": item.get("source", ""),
            "category": item.get("category", "Bangladesh"),
            "publishedAt": item.get("publishedAt"),
            "detectedAt": history_by_title.get(key, {}).get("detectedAt", now_iso),
            "isBreaking": True,
        }
    history_cutoff = datetime.now(timezone.utc) - timedelta(days=BREAKING_HISTORY_DAYS)
    history = []
    for item in history_by_title.values():
        stamp_text = item.get("detectedAt") or item.get("publishedAt")
        try:
            stamp = datetime.fromisoformat(stamp_text.replace("Z", "+00:00")) if stamp_text else None
            if stamp and stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
        except (ValueError, AttributeError):
            stamp = None
        if stamp and stamp >= history_cutoff:
            history.append(item)
    history.sort(key=lambda item: item.get("detectedAt") or item.get("publishedAt") or "", reverse=True)
    alert_items = build_alert_items(selected + weather_collected)
    full_payload = {"updatedAt": now_iso, "latestBatchAt": now_iso, "items": selected, "weatherItems": weather_items, "alertItems": alert_items, "breakingHistory": history[:500]}
    validation = validate_feed_payload(full_payload)
    if not validation["valid"]:
        print("Feed validation: FAIL; items:", len(selected), "; invalid:", validation["invalid"],
              "; duplicates:", validation["duplicates"])
        raise ValueError("Generated news feed failed validation: " + "; ".join(validation["issues"]))

    latest_items, archive_items = split_feed_items(selected)
    latest_payload = {
        "updatedAt": now_iso,
        "latestBatchAt": now_iso,
        "items": latest_items,
        "weatherItems": weather_items,
        "alertItems": alert_items,
        "breakingHistory": history[:500],
    }
    # Store the 90-day archive in month-sized files so no individual static asset grows beyond GitHub's recommended size.
    archive_by_month = {}
    for item in archive_items:
        stamp = datetime.fromisoformat(str(item.get("publishedAt") or "").replace("Z", "+00:00"))
        month = stamp.strftime("%Y-%m")
        archive_by_month.setdefault(month, []).append(item)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    expected_chunk_names = set()
    for month, month_items in archive_by_month.items():
        part_count = (len(month_items) + 4999) // 5000
        expected_chunk_names.update(f"{month}-{part_number:02d}.json" for part_number in range(1, part_count + 1))
    for stale_path in ARCHIVE_DIR.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]*.json"):
        if stale_path.name not in expected_chunk_names:
            stale_path.unlink()
    chunk_index = []
    written_archive_count = 0
    for month, month_items in sorted(archive_by_month.items(), reverse=True):
        for part_number, offset in enumerate(range(0, len(month_items), 5000), start=1):
            part_items = month_items[offset:offset + 5000]
            chunk_name = f"{month}-{part_number:02d}.json"
            chunk_payload = {"updatedAt": now_iso, "month": month, "part": part_number, "items": part_items}
            chunk_path = ARCHIVE_DIR / chunk_name
            with chunk_path.open("w", encoding="utf-8") as file:
                json.dump(chunk_payload, file, ensure_ascii=False, separators=(",", ":"))
                file.write("\n")
            with chunk_path.open("r", encoding="utf-8") as file:
                verified_chunk = json.load(file)
            chunk_validation = validate_feed_payload({"updatedAt": now_iso, "items": verified_chunk["items"], "weatherItems": []})
            if not chunk_validation["valid"]:
                raise ValueError("Archive chunk failed validation: " + chunk_name + "; " + "; ".join(chunk_validation["issues"]))
            written_archive_count += len(verified_chunk["items"])
            chunk_index.append({
                "file": chunk_name,
                "month": month,
                "part": part_number,
                "count": len(part_items),
                "firstPublishedAt": part_items[-1].get("publishedAt"),
                "lastPublishedAt": part_items[0].get("publishedAt"),
            })
    archive_index = {"updatedAt": now_iso, "itemsCount": written_archive_count, "chunks": chunk_index}
    with open(ARCHIVE_OUTPUT, "w", encoding="utf-8") as file:
        json.dump(archive_index, file, ensure_ascii=False, indent=2)
        file.write("\n")
    with open(OUTPUT, "w", encoding="utf-8") as file:
        json.dump(latest_payload, file, ensure_ascii=False, indent=2)
        file.write("\n")

    with open(OUTPUT, "r", encoding="utf-8") as file:
        written_latest = json.load(file)
    latest_validation = validate_feed_payload(written_latest)
    if not latest_validation["valid"]:
        raise ValueError("Generated latest feed failed validation: " + "; ".join(latest_validation["issues"]))
    if len(written_latest["items"]) + written_archive_count != len(selected):
        raise ValueError("Generated news partitions do not account for every retained headline.")

    content_metrics = feed_content_metrics(selected, weather_items)
    category_counts = {
        "Bangladesh": sum(1 for item in selected if item.get("category") == "Bangladesh"),
        "World": sum(1 for item in selected if item.get("category") == "World"),
        "Technology": sum(1 for item in selected if item.get("category") == "Technology"),
    }
    subcategory_counts = {
        category: {name: sum(1 for item in selected if item.get("category") == category and item.get("subCategory") == name)
                   for name in (*SUBCATEGORY_NAMES.get(category, ()), DEFAULT_SUBCATEGORY)}
        for category in ("Bangladesh", "World", "Technology")
    }
    print("Wrote", len(selected), "headlines; Bangladesh:", bd_count, "from", successful_feeds, "successful RSS queries.")
    print("Item changes: added:", added_count, "updated:", updated_count, "unchanged:", unchanged_count,
          "removed:", removed_count if removed_count is not None else "not_available",
          "net:", format_signed(net_change), "baseline:", "available" if baseline_available else "establishing",
          "previous:", previous_count if previous_count is not None else "not_available")
    print("Category breakdown: Bangladesh:", category_counts["Bangladesh"], "World:", category_counts["World"],
          "Technology:", category_counts["Technology"])
    for category, counts in subcategory_counts.items():
        print("Subcategory breakdown:", category, "; ".join(f"{name}: {count}" for name, count in counts.items()))
    print("Feed breakdown: latest_24h:", content_metrics["latest_24h"], "archive:", content_metrics["archive"],
          "latest_tag_15m:", content_metrics["latest_tag_15m"], "preview_image_urls:", content_metrics["image_preview_urls"],
          "bd_slider_preview_candidates:", content_metrics["bd_slider_preview_candidates"],
          "weather_cards:", content_metrics["weather_cards"],
          "weather_cards_with_preview:", content_metrics["weather_cards_with_preview"])
    print("Feed validation: PASS; latest:", len(latest_items), "; archive:", written_archive_count,
          "; archive chunks:", len(chunk_index), "; invalid:", latest_validation["invalid"],
          "; duplicates:", latest_validation["duplicates"])
    attempted_feeds = len(DIRECT_FEEDS) + len(QUERIES) + len(WEATHER_QUERIES)
    print("Feed diagnostics:", successful_feeds, "/", attempted_feeds, "successful; failures:", " | ".join(feed_failures[:20]) or "none")
    print("Feed partition sizes: latest_bytes:", Path(OUTPUT).stat().st_size, "archive_index_bytes:", Path(ARCHIVE_OUTPUT).stat().st_size,
          "archive_chunk_bytes:", sum(path.stat().st_size for path in ARCHIVE_DIR.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]*.json")))

if __name__ == "__main__":
    main()
