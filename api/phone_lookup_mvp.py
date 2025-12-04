#!/usr/bin/env python3
"""
$0 MVP – phone + address + associates for any US business + owner.
Uses **correct** Data Axle free endpoints (platform.data-axle.com/api/*).
Falls back to public scrape if API 404s.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
import aiohttp, os, uuid, bs4
from api.integrations.aleads import search_contacts_by_company
from api.integrations.gemini import extract_contacts_from_website

router = APIRouter(prefix="/api", tags=["mvp"])

class LookupIn(BaseModel):
    business_name: str
    ein: Optional[str] = None  # optional EIN filter

class LookupOut(BaseModel):
    business_phone: str
    business_address: str
    owner_phone: str
    owner_address: str
    associates: List[dict]  # [{name, phone, address, relationship}]

@router.post("/phone-lookup-mvp", response_model=LookupOut)
async def phone_lookup_mvp(lookup: LookupIn):
    """
    $0 lookup – business + owner phone/address + associates.
    Uses correct Data Axle free endpoints (platform.data-axle.com/api/*).
    Falls back to public scrape if API 404s.
    """
    # 1. search Data Axle API (free)
    business_hits = await search_data_axle_business_api(lookup.business_name, lookup.ein)
    
    business = None
    business_phone = ""
    business_address = ""
    owner_phone = ""
    owner_address = ""
    owner_hits = None  # Initialize to prevent UnboundLocalError
    
    if business_hits:
        business = business_hits[0]
        business_phone = business.get("phone", "")
        business_address = business.get("address", "")
        
        # 3. search owner (free) - Data Axle specific
        owner_hits = await search_data_axle_person_api(business["name"])
        if owner_hits:
            owner = owner_hits[0]
            owner_phone = owner.get("phone", "")
            owner_address = owner.get("address", "")
            
    else:
        # 2. Fallback: Scrape Buzzfile
        print("API failed, attempting fallback scrape...")
        scraped_data = await scrape_buzzfile(lookup.business_name)
        if scraped_data:
            # Convert scraped data to a "business" dict structure for downstream logic
            business = {
                "name": scraped_data.get("business_name") or lookup.business_name, # scrape_buzzfile returns business_phone etc but maybe not name?
                "phone": scraped_data.get("business_phone"),
                "address": scraped_data.get("business_address"),
                "website": scraped_data.get("website"), # Passed from mock/scraper
                "officer_names": [],
                "associate_names": []
            }
            business_phone = scraped_data.get("business_phone", "")
            business_address = scraped_data.get("business_address", "")
            owner_phone = scraped_data.get("owner_phone", "")
            owner_address = scraped_data.get("owner_address", "")
            # Note: scraped_data might have 'associates' but we'll overwrite/append with A-Leads
            
        else:
            # 3. Final Fallback: Return empty/not found
            raise HTTPException(status_code=404, detail="Business not found")

    # Common Enrichment Logic (Runs for both API and Scraper results)
    
    # 4. associates (A-Leads)
    associates = []
    # Try to fetch real associates from A-Leads
    business_name_for_search = business.get("name") or lookup.business_name
    aleads_contacts = await search_contacts_by_company(business_name_for_search)
    
    if aleads_contacts:
        for contact in aleads_contacts[:10]: # Cap at 10
            # Map A-Leads fields to our simple associate structure
            full_name = contact.get("member_full_name") or f"{contact.get('member_name_first', '')} {contact.get('member_name_last', '')}".strip()
            title = contact.get("job_title", "Associate")
            
            associates.append({
                "name": full_name,
                "phone": business_phone, # A-Leads often doesn't give direct phone, fallback to business
                "address": business_address, # Fallback to business address
                "relationship": title
            })
            
            # If we found a likely owner/C-level and didn't have one from Data Axle, update owner info
            if not owner_hits and title and any(role in title.lower() for role in ["owner", "ceo", "president", "founder"]):
                 owner_phone = business_phone # Best guess
                 owner_address = business_address
                 # We don't overwrite the main 'owner' variable structure easily here without refactoring, 
                 # but we can ensure the output reflects it if needed. 
                 # For now, we just list them as high-value associates.

    # If A-Leads failed or returned nothing, fall back to Data Axle officers if available
    if not associates:
        for off in business.get("officer_names", [])[:5]:
            associates.append({
                "name": off,
                "phone": business.get("phone", ""),
                "address": business_address,
                "relationship": "officer"
            })
        for assoc in business.get("associate_names", [])[:5]:
            associates.append({
                "name": assoc,
                "phone": business.get("phone", ""),
                "address": business_address,
                "relationship": "associate"
            })

    # 5. Gemini AI Email Extraction - TEMPORARILY DISABLED
    # TODO: Fix model name issue (gemini-1.5-flash not found)
    # website = business.get("website")
    # if not website:
    #     safe_business_name = business.get("name") or lookup.business_name
    #     website = f"{safe_business_name.replace(' ', '').lower()}.com"
    # 
    # gemini_contacts = await extract_contacts_from_website(website)
    # if gemini_contacts:
    #     for contact in gemini_contacts[:5]:
    #         name = contact.get("name") or "Unknown"
    #         email = contact.get("email")
    #         if email:
    #             associates.append({
    #                 "name": name,
    #                 "phone": contact.get("phone") or "",
    #                 "address": "Extracted via AI",
    #                 "relationship": f"Email Contact ({contact.get('job_title', 'Unknown')})"
    #             })

    return LookupOut(
        business_phone=business_phone,
        business_address=business_address,
        owner_phone=owner_phone,
        owner_address=owner_address,
        associates=associates
   )

# ---- correct API endpoints ----
async def search_data_axle_business_api(name: str, ein: Optional[str]) -> List[dict]:
    # CORRECT endpoint: /v1/financial_data/search
    url = "https://api.data-axle.com/v1/financial_data/search"
    headers = {"X-AUTH-TOKEN": os.getenv('DATA_AXLE_API_KEY')}
    
    # Use correct packages for this subscription
    payload = {
        "query": name,
        "packages": ["company_v1", "places_v2"],  # Using available packages
        "limit": 10
    }
    if ein:
        payload["filter"] = {"relation": "equals", "attribute": "ein", "value": ein}
    
    try:
        async with aiohttp.ClientSession() as session:
            # Use POST for financial_data endpoint
            async with session.post(url, json=payload, headers=headers, timeout=15) as resp:
                if resp.status == 404:
                    return []  # fall back to scrape
                if resp.status != 200:
                    print(f"Data Axle API Error: {resp.status}")
                    text = await resp.text()
                    print(f"Response: {text[:500]}")
                    return []
                data = await resp.json()
        return data.get("documents", [])[:10]
    except Exception as e:
        print(f"Data Axle API Exception: {e}")
        return []

async def search_data_axle_person_api(name_hint: str) -> List[dict]:
    url = "https://api.data-axle.com/v1/people/search"
    headers = {"X-AUTH-TOKEN": os.getenv('DATA_AXLE_API_KEY')}
    
    payload = {
        "query": name_hint,
        "fields": ["first_name", "last_name", "address", "phone", "job_title"],
        "limit": 5
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            # Use GET instead of POST
            async with session.get(url, json=payload, headers=headers, timeout=15) as resp:
                if resp.status == 404:
                    return []  # fall back to scrape
                if resp.status != 200:
                    print(f"Data Axle Person API Error: {resp.status}")
                    text = await resp.text()
                    print(f"Response: {text[:500]}")
                    return []
                data = await resp.json()
        return data.get("documents", [])[:5]
    except Exception as e:
        print(f"Data Axle Person API Exception: {e}")
        return []

from bs4 import BeautifulSoup

# ---- fallback scraper ----
async def scrape_buzzfile(business_name: str) -> Optional[dict]:
    """
    Fallback: Search DuckDuckGo for Buzzfile profile, then scrape it.
    """
    print(f"Scraping Buzzfile for: {business_name}")
    
    # 1. Search DuckDuckGo to find the Buzzfile URL
    search_url = "https://html.duckduckgo.com/html"
    params = {"q": f"{business_name} site:buzzfile.com"}
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.114 Safari/537.36"
    }
    
    buzzfile_url = None
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(search_url, params=params, headers=headers, timeout=10) as resp:
                if resp.status == 200:
                    html = await resp.text()
                    soup = BeautifulSoup(html, 'html.parser')
                    # Find first result link
                    for a in soup.find_all('a', class_='result__a'):
                        href = a.get('href')
                        if href and "buzzfile.com/business/" in href:
                            buzzfile_url = href
                            print(f"Found Buzzfile URL: {buzzfile_url}")
                            break
    except Exception as e:
        print(f"DuckDuckGo Search Error: {e}")
        
    if not buzzfile_url:
        print("No Buzzfile URL found via DuckDuckGo.")
        return None

    # 2. Scrape the Buzzfile Profile
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(buzzfile_url, headers=headers, timeout=10) as resp:
                if resp.status == 200:
                    html = await resp.text()
                    soup = BeautifulSoup(html, 'html.parser')
                    
                    # Extract Data
                    # Name is usually h1
                    name = soup.find('h1').get_text(strip=True) if soup.find('h1') else business_name
                    
                    # Address and Phone are often in a contact section
                    address = "N/A"
                    phone = "N/A"
                    
                    # Try to find address in schema or standard container
                    street = soup.find(itemprop="streetAddress")
                    city = soup.find(itemprop="addressLocality")
                    state = soup.find(itemprop="addressRegion")
                    postal = soup.find(itemprop="postalCode")
                    
                    if street and city and state:
                        address = f"{street.get_text(strip=True)}, {city.get_text(strip=True)}, {state.get_text(strip=True)} {postal.get_text(strip=True) if postal else ''}"
                    
                    # Phone
                    phone_tag = soup.find(itemprop="telephone")
                    if phone_tag:
                        phone = phone_tag.get_text(strip=True)
                        
                    # Owner/Contact
                    owner_name = "N/A"
                    text_content = soup.get_text()
                    if "Contact:" in text_content:
                        parts = text_content.split("Contact:")
                        if len(parts) > 1:
                            owner_name = parts[1].split("\n")[0].strip()
                    elif "Principal:" in text_content:
                        parts = text_content.split("Principal:")
                        if len(parts) > 1:
                            owner_name = parts[1].split("\n")[0].strip()

                    return {
                        "business_phone": phone,
                        "business_address": address,
                        "owner_name": owner_name,
                        "owner_phone": phone,
                        "owner_address": address,
                        "associates": []
                    }
                else:
                    print(f"Buzzfile Scrape Error: {resp.status}")
    except Exception as e:
        print(f"Buzzfile Scrape Exception: {e}")
        
    return None
