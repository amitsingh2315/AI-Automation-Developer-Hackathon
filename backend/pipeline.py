"""Groq-powered company enrichment pipeline based on the hackathon notebook."""

import json
import os
import re
import time

import lxml  # noqa: F401 - imported by the original notebook pipeline
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from fake_useragent import UserAgent  # noqa: F401 - imported by the original notebook pipeline
from rapidfuzz import fuzz

load_dotenv()

API_KEY = os.environ.get("GROQ_API_KEY", "YOUR_API_KEY")
_GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

_RELEVANCE_KEYWORDS = [
    "about",
    "contact",
    "services",
    "team",
    "company",
    "who-we-are",
    "our-story",
    "reach-us",
    "get-in-touch",
    "about-us",
    "contact-us",
]

_REQUIRED_KEYS = [
    "website_name",
    "company_name",
    "address",
    "mobile_number",
    "mail",
    "core_service",
    "target_customer",
    "probable_pain_point",
    "outreach_opener",
]

_MODELS_TO_TRY = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]


def clean_html(html: str) -> dict:
    """
    Parses raw HTML and extracts clean text, emails, and phone numbers.
    Returns: { "text": str, "emails": list, "phones": list }
    """
    try:
        # 1. Parse HTML with BeautifulSoup using the lxml parser
        soup = BeautifulSoup(html, "lxml")

        # 2. Remove all unwanted structural tags
        for tag in soup.find_all(["script", "style", "nav", "footer", "header", "aside"]):
            try:
                tag.decompose()
            except Exception:
                pass

        # 3. Remove any tag whose class or id contains noise keywords
        noise_keywords = [
            "cookie",
            "banner",
            "gdpr",
            "popup",
            "modal",
            "overlay",
            "advertisement",
        ]

        # Collect tags to decompose FIRST (avoid modifying tree during iteration)
        tags_to_remove = []
        for tag in soup.find_all(True):
            try:
                tag_classes = " ".join(tag.get("class") or []).lower()
                tag_id = str(tag.get("id") or "").lower()
                combined = tag_classes + " " + tag_id
                if any(kw in combined for kw in noise_keywords):
                    tags_to_remove.append(tag)
            except Exception:
                pass

        for tag in tags_to_remove:
            try:
                tag.decompose()
            except Exception:
                pass

        # Get raw text for regex-based extraction
        try:
            raw_text = soup.get_text(separator=" ")
        except Exception:
            raw_text = ""

        # 4. Extract all email addresses
        email_pattern = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
        emails = list(set(re.findall(email_pattern, raw_text)))

        # 5. Extract all phone numbers
        phone_pattern = r"[\+]?[(]?[0-9]{3}[)]?[-\s\.]?[(]?[0-9]{3}[)]?[-\s\.]?[0-9]{4,6}"
        phones = list(set(re.findall(phone_pattern, raw_text)))

        # 6. Get clean text only from meaningful tags
        meaningful_tags = soup.find_all(
            ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "span"]
        )
        lines = []
        for tag in meaningful_tags:
            try:
                text = tag.get_text(separator=" ").strip()
                if text:
                    lines.append(text)
            except Exception:
                pass

        # 7. Collapse extra whitespace and remove duplicate lines
        seen = set()
        unique = []
        for line in lines:
            normalized = re.sub(r"\s+", " ", line).strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                unique.append(normalized)

        cleaned_text = " ".join(unique)

        # 8. Truncate to MAX 3000 words for token optimization
        words = cleaned_text.split()
        if len(words) > 3000:
            cleaned_text = " ".join(words[:3000])

        # 9. Return structured dict
        return {"text": cleaned_text, "emails": emails, "phones": phones}

    except Exception as e:
        print(f"        clean_html error: {e}")
        return {"text": "", "emails": [], "phones": []}


def _safe_get(url: str):
    """Safely fetch a URL. Returns Response or None on failure."""
    try:
        time.sleep(1.2)
        resp = requests.get(url, headers=_HEADERS, timeout=10)
        if resp.status_code == 200:
            return resp
    except Exception:
        pass
    return None


def _fuzzy_score(text: str) -> int:
    """Return the best fuzzy match score against any relevance keyword."""
    text = text.lower()
    best = 0
    for kw in _RELEVANCE_KEYWORDS:
        score = fuzz.partial_ratio(kw, text)
        if score > best:
            best = score
    return best


def _merge_results(pages: list) -> dict:
    """Merge text, emails, and phones from multiple cleaned page dicts."""
    all_text = []
    all_emails = set()
    all_phones = set()
    for page in pages:
        if page is None:
            continue
        try:
            if page.get("text"):
                all_text.append(page["text"])
            all_emails.update(page.get("emails") or [])
            all_phones.update(page.get("phones") or [])
        except Exception:
            pass
    return {
        "combined_text": " ".join(all_text),
        "emails": list(all_emails),
        "phones": list(all_phones),
    }


def _scrape_page_safe(url: str):
    """Fetch and clean a single page safely. Returns dict or None."""
    try:
        resp = _safe_get(url)
        if resp:
            return clean_html(resp.text)
    except Exception as e:
        print(f"        Failed to scrape {url}: {e}")
    return None


def smart_scrape(base_url: str) -> dict:
    """
    Scrapes relevant pages from a website using 3 fallback strategies.
    Returns: { "combined_text": str, "emails": list, "phones": list }
    """
    base_url = base_url.rstrip("/")
    scraped_pages = []

    # APPROACH 1: Sitemap Scraping
    print("    [Approach 1] Trying sitemap scraping...")
    sitemap_urls = [base_url + "/sitemap.xml", base_url + "/sitemap_index.xml"]
    candidate_urls = []

    for sitemap_url in sitemap_urls:
        try:
            resp = _safe_get(sitemap_url)
            if resp is None:
                continue
            sitemap_soup = BeautifulSoup(resp.content, "lxml-xml")
            locs = [loc.get_text(strip=True) for loc in sitemap_soup.find_all("loc")]
            candidate_urls.extend(locs)
            print(f"      Found {len(locs)} URLs in {sitemap_url}")
        except Exception as e:
            print(f"      Failed to parse sitemap {sitemap_url}: {e}")

    if candidate_urls:
        scored = []
        for u in candidate_urls:
            try:
                path = u.split("?")[0].split("#")[0]
                score = _fuzzy_score(path)
                if score >= 70:
                    scored.append((score, u))
            except Exception:
                pass

        scored.sort(key=lambda x: -x[0])
        top_urls = [u for _, u in scored[:4]]
        print(f"      Scraping top {len(top_urls)} matched sitemap pages...")

        for page_url in top_urls:
            result = _scrape_page_safe(page_url)
            if result is not None:
                scraped_pages.append(result)

        if scraped_pages:
            print("      Approach 1 succeeded.")
            return _merge_results(scraped_pages)

    # APPROACH 2: Homepage Link Extraction
    print("    [Approach 2] Trying homepage link extraction...")
    try:
        homepage_resp = _safe_get(base_url)
        if homepage_resp:
            home_soup = BeautifulSoup(homepage_resp.text, "lxml")
            links = home_soup.find_all("a", href=True)
            scored = []

            for link in links:
                try:
                    href = link.get("href", "")
                    link_text = link.get_text(strip=True)

                    if not href:
                        continue

                    if href.startswith("http"):
                        full_url = href
                    elif href.startswith("/"):
                        full_url = base_url + href
                    else:
                        continue

                    base_domain = base_url.split("//")[-1].split("/")[0]
                    if base_domain not in full_url:
                        continue

                    path = href.split("?")[0].split("#")[0]
                    score = max(_fuzzy_score(path), _fuzzy_score(link_text))
                    if score >= 70:
                        scored.append((score, full_url))
                except Exception:
                    pass

            seen_urls = set()
            unique_scored = []
            for score, u in sorted(scored, key=lambda x: -x[0]):
                if u not in seen_urls:
                    seen_urls.add(u)
                    unique_scored.append((score, u))

            top_urls = [u for _, u in unique_scored[:4]]
            print(f"      Found {len(top_urls)} relevant internal links.")

            for page_url in top_urls:
                result = _scrape_page_safe(page_url)
                if result is not None:
                    scraped_pages.append(result)

            if scraped_pages:
                print("      Approach 2 succeeded.")
                return _merge_results(scraped_pages)

    except Exception as e:
        print(f"      Approach 2 error: {e}")

    # APPROACH 3: Direct Path Guessing
    print("    [Approach 3] Trying direct path guessing...")
    direct_paths = [
        "/about",
        "/about-us",
        "/contact",
        "/contact-us",
        "/services",
        "/team",
        "/company",
    ]

    for path in direct_paths:
        result = _scrape_page_safe(base_url + path)
        if result is not None:
            print(f"      Found: {base_url + path}")
            scraped_pages.append(result)

    if scraped_pages:
        print("      Approach 3 succeeded.")
        return _merge_results(scraped_pages)

    # FALLBACK: Homepage only
    print("    All approaches failed - using homepage text only.")
    result = _scrape_page_safe(base_url)
    if result:
        return _merge_results([result])

    return {"combined_text": "", "emails": [], "phones": []}


def extract_with_ai(scraped_data: dict, url: str) -> dict:
    """
    Sends scraped website data to Groq and extracts a structured profile.
    Returns: dict with 9 canonical fields
    """
    fallback = {
        "website_name": "",
        "company_name": "",
        "address": "",
        "mobile_number": "",
        "mail": [],
        "core_service": "",
        "target_customer": "",
        "probable_pain_point": "",
        "outreach_opener": "",
    }

    prompt = f"""You are a strict data extraction assistant. Your ONLY job is to extract information that is EXPLICITLY present in the provided website text. NEVER invent, guess, assume, or hallucinate any data whatsoever. If a piece of information does not appear in the text, return an empty string for that field. Output ONLY raw JSON with no markdown, no backticks, no explanation.

Website URL: {url}

--- EXTRACTED EMAILS (from scraper) ---
{json.dumps(scraped_data.get('emails', []))}

--- EXTRACTED PHONE NUMBERS (from scraper) ---
{json.dumps(scraped_data.get('phones', []))}

--- WEBSITE TEXT CONTENT ---
{scraped_data.get('combined_text', '')[:12000]}

---

Using ONLY the information above, return a single JSON object with exactly these 9 fields and no others:

{{
  "website_name": "short display name of the website",
  "company_name": "full legal or official company name",
  "address": "full physical address if found, else empty string",
  "mobile_number": "primary phone number if found, else empty string",
  "mail": ["list of email addresses found, empty list if none"],
  "core_service": "main product or service offering in one sentence",
  "target_customer": "who their ideal customers are in one sentence",
  "probable_pain_point": "the most likely business challenge their customers face",
  "outreach_opener": "a personalized, natural 2-sentence cold outreach message referencing specific things found on their website"
}}

STRICT RULES:
- For 'mail': use ONLY the emails from the EXTRACTED EMAILS list above. Do NOT invent new ones.
- For 'mobile_number': use ONLY from the EXTRACTED PHONE NUMBERS list above. Do NOT invent new ones.
- For 'address': only use what is literally written on the website text. Do NOT guess.
- For 'outreach_opener': make it specific to what you found on THIS website. NOT generic. Reference actual services, product names, or company-specific details.
- Output ONLY the raw JSON. No markdown, no backticks, no preamble."""

    try:
        print("      Calling Groq AI for extraction...")
        raw_response = ""
        last_error = None
        for model_name in _MODELS_TO_TRY:
            try:
                response = requests.post(
                    _GROQ_CHAT_COMPLETIONS_URL,
                    headers={
                        "Authorization": f"Bearer {API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model_name,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0,
                        "response_format": {"type": "json_object"},
                    },
                    timeout=45,
                )
                response.raise_for_status()
                raw_response = response.json()["choices"][0]["message"]["content"].strip()
                print(f"      Using model: {model_name}")
                break
            except Exception as me:
                last_error = me
                print(f"      Model {model_name} failed: {me}")
                continue
        if not raw_response:
            raise Exception(f"All models failed. Last error: {last_error}")

        # Strip any accidental markdown backticks
        raw_response = re.sub(r"^```[a-zA-Z]*\n?", "", raw_response)
        raw_response = re.sub(r"\n?```$", "", raw_response)
        raw_response = raw_response.strip()

        result = json.loads(raw_response)
        print("      AI extraction successful.")
        return result

    except json.JSONDecodeError as e:
        print(f"      JSON parse failed: {e}. Returning fallback schema.")
        return fallback
    except Exception as e:
        print(f"      AI extraction error: {e}. Returning fallback schema.")
        return fallback


def enrich_company(url: str) -> dict:
    """
    Input: Company URL
    Output: Structured company profile (STRICT FORMAT)
    """
    print(f"  Step 1: Smart scraping {url} ...")

    # Step 1: Smart scrape the website
    try:
        scraped_data = smart_scrape(url)
        print(
            f"    Scraped {len(scraped_data.get('combined_text','').split())} words, "
            f"{len(scraped_data.get('emails',[]))} emails, "
            f"{len(scraped_data.get('phones',[]))} phones."
        )
    except Exception as e:
        print(f"    Scraping error: {e}. Using empty data.")
        scraped_data = {"combined_text": "", "emails": [], "phones": []}

    print("  Step 2: Sending to AI for extraction...")

    # Step 2: Send to AI for extraction
    try:
        profile = extract_with_ai(scraped_data, url)
    except Exception as e:
        print(f"    AI call error: {e}. Using empty profile.")
        profile = {}

    print("  Step 3 & 4: Validating schema...")

    # Step 3 & 4: Validate schema - ensure ALL 9 fields exist, fill missing with ""
    for key in _REQUIRED_KEYS:
        if key not in profile or profile[key] is None:
            profile[key] = [] if key == "mail" else ""

    # Ensure 'mail' is always a list
    if not isinstance(profile["mail"], list):
        mail_val = profile["mail"]
        profile["mail"] = [mail_val] if mail_val else []

    # Ensure all string fields are actually strings
    for key in _REQUIRED_KEYS:
        if key != "mail" and not isinstance(profile[key], str):
            try:
                profile[key] = str(profile[key])
            except Exception:
                profile[key] = ""

    # Step 5: Return the validated dict
    return profile
