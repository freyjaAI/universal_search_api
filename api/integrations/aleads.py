import os
import aiohttp
from typing import List, Optional
from pydantic import BaseModel

ALEADS_API_URL = "https://api.a-leads.co/gateway/v1/search/advanced-search"

class AleadsContact(BaseModel):
    member_full_name: str
    member_name_first: Optional[str] = None
    member_name_last: Optional[str] = None
    job_title: Optional[str] = None
    seniority: Optional[str] = None
    department: Optional[str] = None
    linkedin_url: Optional[str] = None
    company_name: Optional[str] = None
    domain: Optional[str] = None
    phone: Optional[str] = None # A-Leads might return phone if available
    email: Optional[str] = None # A-Leads might return email if available

async def search_contacts_by_company(company_name: str) -> List[dict]:
    """
    Search for decision-makers (C-Suite, Finance, Owner) at a specific company using A-Leads.
    """
    api_key = os.getenv("ALEADS_API_KEY")
    if not api_key:
        print("Warning: ALEADS_API_KEY not set.")
        return []

    headers = {
        "x-api-key": api_key,
        "accept": "application/json",
        "Content-Type": "application/json"
    }

    # Simplified payload - just search by organization to avoid timeout
    # We'll get all contacts and filter client-side if needed
    payload = {
        "advanced_filters": {
            "organizations": [company_name]
        },
        "search_type": "total",
        "current_page": 1,
        "page_size": 10  # Start with just 10 to test
    }

    print(f"Searching A-Leads for contacts at: {company_name}")

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(ALEADS_API_URL, json=payload, headers=headers, timeout=60) as resp:
                if resp.status != 200:
                    print(f"A-Leads API Error: {resp.status}")
                    text = await resp.text()
                    print(f"Response: {text[:500]}")
                    return []
                
                data = await resp.json()
                # Response structure: {"data": [...], "meta_data": ...}
                results = data.get("data", [])
                print(f"A-Leads found {len(results)} contacts.")
                return results

    except Exception as e:
        import traceback
        print(f"A-Leads Exception: {type(e).__name__}: {str(e)}")
        print(f"Traceback: {traceback.format_exc()}")
        return []

async def search_by_domain(domain: str) -> List[dict]:
    """
    Search for contacts by company domain.
    """
    api_key = os.getenv("ALEADS_API_KEY")
    if not api_key:
        return []

    headers = {
        "x-api-key": api_key,
        "accept": "application/json",
        "Content-Type": "application/json"
    }

    payload = {
        "advanced_filters": {
            "bulk_domains": domain
        },
        "search_type": "total",
        "current_page": 1
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(ALEADS_API_URL, json=payload, headers=headers, timeout=30) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("data", [])
                else:
                    print(f"A-Leads Domain Search Error: {resp.status}")
                    return []
    except Exception as e:
        print(f"A-Leads Domain Search Exception: {e}")
        return []
