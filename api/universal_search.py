#!/usr/bin/env python3
from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
import uuid, datetime, aiohttp, os
from typing import List, Optional
from jobs.enrichment import trigger_enrichments_async

router = APIRouter(prefix="/api", tags=["universal"])

# In-memory storage for enrichment results (use Redis/DB in production)
enrichment_results = {}

class SearchIn(BaseModel):
    name: str
    entity_type: str  # "person" or "business"
    owner_name: Optional[str] = None
    ein: Optional[str] = None

class SearchOut(BaseModel):
    canon_id: str
    best_name: str
    status: str
    cost_cents: int
    owner_info: Optional[str] = None

class EnrichmentResult(BaseModel):
    canon_id: str
    status: str
    owner_info: Optional[dict] = None
    business_info: Optional[dict] = None
    relatives: Optional[List[dict]] = None
    raw_data: Optional[dict] = None

@router.post("/universal-search", response_model=SearchOut)
async def universal_search(search: SearchIn, background_tasks: BackgroundTasks):
    # 1. search using A-Leads (primary) or Data Axle (fallback)
    hits = await search_data_axle(search.entity_type, search.name, search.ein, search.owner_name)
    
    best_hit = {}
    owner_info = None
    
    if not hits:
        # Return 404 so the UI knows nothing was found
        raise HTTPException(status_code=404, detail="No records found matching your criteria.")
    else:
        best_hit = hits[0]
        # Try to extract owner info from professionals/contacts
        if "professionals" in best_hit:
            for prof in best_hit.get("professionals", []):
                title = prof.get("job_title", "").lower()
                if "owner" in title or "president" in title or "ceo" in title:
                    owner_info = f"{prof.get('first_name')} {prof.get('last_name')}"
                    break
            if not owner_info and best_hit.get("professionals"):
                 # Take the first one if no owner found
                 p = best_hit["professionals"][0]
                 owner_info = f"{p.get('first_name')} {p.get('last_name')}"

    # 2. create canon record
    canon_id = str(uuid.uuid4())
    
    # 3. prepare enrichment data
    initial_data = best_hit.copy()
    if owner_info:
        initial_data["owner_name"] = owner_info
    
    # Store initial data
    enrichment_results[canon_id] = {
        "canon_id": canon_id,
        "status": "enriching",
        "business_info": best_hit,
        "owner_info": {"name": owner_info} if owner_info else None,
        "relatives": [],
        "raw_data": initial_data
    }
        
    background_tasks.add_task(trigger_enrichments_async, search.entity_type, canon_id, initial_data, enrichment_results)
    
    # 4. return immediately
    return SearchOut(
        canon_id=canon_id, 
        best_name=best_hit.get("name"), 
        status="enriching", 
        cost_cents=0,
        owner_info=owner_info
    )

@router.get("/results/{canon_id}", response_model=EnrichmentResult)
async def get_results(canon_id: str):
    """Get enrichment results for a given canon_id"""
    if canon_id not in enrichment_results:
        raise HTTPException(status_code=404, detail="Results not found")
    
    return enrichment_results[canon_id]

async def search_data_axle(entity_type: str, name: str, ein: Optional[str] = None, owner_name: Optional[str] = None) -> List[dict]:
    """
    MVP Search Strategy: Owner Name First
    This is what works best with A-Leads - search by person, get their businesses + contact info
    """
    aleads_key = os.getenv('ALEADS_API_KEY')
    
    if not aleads_key:
        print("No A-Leads API key found")
        return []
    
    if entity_type != "business":
        print("Only business search supported in MVP")
        return []
    
    url = "https://api.a-leads.co/gateway/v1/search/advanced-search"
    headers = {"x-api-key": aleads_key, "accept": "application/json", "content-type": "application/json"}
    
    # MVP Strategy: If owner name provided, search by that FIRST
    # This gives us: owner details + their businesses + phone/address
    if owner_name:
        print(f"[MVP] Searching by owner name: '{owner_name}'")
        payload = {"advanced_filters": {"member_full_name": owner_name}}
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(url, json=payload, headers=headers, timeout=30) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        results = data.get("data", [])
                        if results:
                            print(f"[MVP] Found {len(results)} records for owner '{owner_name}'")
                            # Filter by business name if provided
                            if name:
                                # Check if any result matches the business name
                                filtered = [r for r in results if name.lower() in (r.get("company_name") or "").lower()]
                                if filtered:
                                    print(f"[MVP] Filtered to {len(filtered)} matching business '{name}'")
                                    return [transform_aleads_result(r) for r in filtered[:5]]
                            # Return all businesses for this owner
                            return [transform_aleads_result(r) for r in results[:5]]
            except Exception as e:
                print(f"[MVP] Owner search error: {e}")
    
    # Fallback: Try business name only (less reliable)
    if name:
        print(f"[MVP] No owner name provided, trying business name: '{name}'")
        payload = {"advanced_filters": {"company_name": name}}
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(url, json=payload, headers=headers, timeout=30) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        results = data.get("data", [])
                        if results:
                            print(f"[MVP] Found {len(results)} businesses matching '{name}'")
                            return [transform_aleads_result(r) for r in results[:5]]
            except Exception as e:
                print(f"[MVP] Business search error: {e}")
    
    print(f"[MVP] No results found")
    return []
    
    # Fallback to Data Axle Match API v2 (for Places v3 contract)
    api_key = os.getenv('DATA_AXLE_API_KEY')
    if not api_key:
        return []
        
    if entity_type == "business":
        url = "https://api.data-axle.com/v2/places/match"
        headers = {"X-AUTH-TOKEN": api_key, "Content-Type": "application/json"}
        
        # Match API v2 uses identifiers
        identifiers = {"name": name}
        if ein:
            identifiers["ein"] = ein
            
        payload = {
            "identifiers": identifiers,
            "contract": "42eab77fd87",  # Places v3 contract ID from screenshot
            "fields": ["name", "street", "city", "state", "postal_code", "phone"],
            "limit": 5
        }
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(url, json=payload, headers=headers, timeout=15) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        # Match API returns single document or documents array depending on limit
                        if "documents" in data:
                            return [transform_match_result(doc) for doc in data.get("documents", [])]
                        elif "document" in data and data["document"]:
                            return [transform_match_result(data["document"])]
                        else:
                            print(f"Data Axle Match: No results")
                            return []
                    else:
                        error_text = await resp.text()
                        print(f"Data Axle Match Error {resp.status}: {error_text}")
                        return []
            except Exception as e:
                import traceback
                print(f"Data Axle Match Exception: {e}")
                print(f"Traceback: {traceback.format_exc()}")
                return []
    else:
        # For people search, use v1 endpoint
        url = "https://api.data-axle.com/v1/people/search"
        params = {
            "query": name,
            "fields": "name,address,phone",
            "limit": "5"
        }
        headers = {"X-AUTH-TOKEN": api_key}
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(url, params=params, headers=headers, timeout=15) as resp:
                    if resp.status != 200:
                        print(f"Data Axle Error: {resp.status}")
                        return []
                    data = await resp.json()
                    return data.get("documents", [])
            except Exception as e:
                print(f"Data Axle Exception: {e}")
                return []

def transform_match_result(match_data: dict) -> dict:
    """Transform Data Axle Match API v2 result to our standard format"""
    attrs = match_data.get("attributes", {})
    result = {
        "name": attrs.get("name", ""),
        "address": f"{attrs.get('street', '')} {attrs.get('city', '')} {attrs.get('state', '')} {attrs.get('postal_code', '')}".strip(),
        "phone": attrs.get("phone", ""),
        "ein": attrs.get("ein", ""),
        "professionals": []
    }
    
    # Extract primary contact
    primary_contact = attrs.get("primary_contact", {})
    if primary_contact and (primary_contact.get("first_name") or primary_contact.get("last_name")):
        professional = {
            "first_name": primary_contact.get("first_name", ""),
            "last_name": primary_contact.get("last_name", ""),
            "job_title": primary_contact.get("professional_title", "Contact"),
            "email": primary_contact.get("email", ""),
            "phone": primary_contact.get("phone", "")
        }
        result["professionals"].append(professional)
    
    return result

def transform_aleads_result(aleads_data: dict) -> dict:
    """Transform A-Leads result to our standard format
    
    A-Leads returns people WITH company info - perfect for finding business owners!
    """
    result = {
        "name": aleads_data.get("company_name", ""),
        "address": aleads_data.get("hq_full_address", aleads_data.get("hq_location", "")),
        "phone": "",  # A-Leads has phone_number_available flag but not the actual number in free tier
        "ein": "",
        "domain": aleads_data.get("domain", ""),
        "website": aleads_data.get("website", ""),
        "professionals": []
    }
    
    # Extract the contact/person information (this is the business owner/key contact!)
    if aleads_data.get("member_full_name"):
        professional = {
            "first_name": aleads_data.get("member_name_first", ""),
            "last_name": aleads_data.get("member_name_last", ""),
            "job_title": aleads_data.get("job_title", "Contact"),
            "email": "",  # email_found flag exists but actual email requires credits
            "phone": "",
            "linkedin": aleads_data.get("member_linkedin_url", ""),
            "location": aleads_data.get("member_location_raw_address", ""),
            "connections": aleads_data.get("member_connections_count", 0)
        }
        result["professionals"].append(professional)
    
    return result
