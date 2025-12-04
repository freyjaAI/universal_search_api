#!/usr/bin/env python3
"""
Owner-Focused Lookup MVP with Enrichment
-----------------------------------------
Given a business name, find:
1. OWNER names, addresses, phone numbers
2. ASSOCIATES (executives, managers) with titles, addresses, phone numbers

Sources:
- A-Leads API (primary: names, titles, locations)  
- A-Leads CSV Import (full data: phones, emails, addresses)
- Gemini AI (enrichment: find phone/address from public sources)
"""
from fastapi import APIRouter, HTTPException, File, UploadFile
from pydantic import BaseModel
from typing import List, Optional
import aiohttp
import os
import asyncio
from api.csv_import import parse_uploaded_csv, ImportedContact

router = APIRouter(prefix="/api", tags=["mvp"])

# ========== REQUEST/RESPONSE MODELS ==========

class LookupIn(BaseModel):
    business_name: str

class PersonInfo(BaseModel):
    name: str
    title: str
    phone: Optional[str] = None
    address: Optional[str] = None
    linkedin: Optional[str] = None
    email: Optional[str] = None
    enriched: bool = False  # True if we enriched via Gemini

class LookupOut(BaseModel):
    business_name: str
    owners: List[PersonInfo]  # CEOs, Owners, Founders, Presidents
    associates: List[PersonInfo]  # VPs, Directors, Managers, etc.
    total_contacts_found: int
    enrichment_status: str  # "none", "partial", "complete"


# ========== MAIN ENDPOINT ==========

@router.post("/phone-lookup-mvp", response_model=LookupOut)
async def phone_lookup_mvp(lookup: LookupIn):
    """
    Look up OWNERS and ASSOCIATES for a given business.
    Returns names, titles, phone numbers, and addresses.
    Enriches top contacts with Gemini AI for additional details.
    """
    business_name = lookup.business_name.strip()
    
    # Get contacts from A-Leads
    contacts = await search_aleads_contacts(business_name)
    
    if not contacts:
        raise HTTPException(
            status_code=404, 
            detail=f"No contacts found for '{business_name}'. Try a different business name or check spelling."
        )
    
    # Separate OWNERS vs ASSOCIATES based on job title
    owners = []
    associates = []
    
    OWNER_TITLES = ['owner', 'ceo', 'chief executive', 'founder', 'president', 'principal', 'proprietor', 'managing partner', 'chairman', 'cfo', 'chief financial', 'coo', 'chief operating']
    
    for contact in contacts:
        person = extract_person_info(contact)
        
        # Check if this person is an owner/executive
        title_lower = (person.title or '').lower()
        is_owner = any(owner_title in title_lower for owner_title in OWNER_TITLES)
        
        if is_owner:
            owners.append(person)
        else:
            associates.append(person)
    
    # If no owners identified, promote top contacts
    if not owners and associates:
        owners = associates[:2]
        associates = associates[2:]
    
    # Limit results
    owners = owners[:5]
    associates = associates[:10]
    
    # Limit results
    owners = owners[:5]
    associates = associates[:10]
    
    # 1. Data Axle Enrichment (Hybrid Strategy)
    enrichment_status = "none"
    enriched_count = 0
    
    # A. Get Business Phone (Fallback)
    business_phone = await search_data_axle_phone(business_name)
    
    # B. Enrich Owners
    for owner in owners:
        if not owner.phone and owner.address:
            # Parse city/state from address
            city = None
            state = None
            parts = [p.strip() for p in owner.address.split(',')]
            if len(parts) >= 2:
                city = parts[0]
                state_part = parts[1].split(' ')[0]
                state = state_part
            
            # Try Person Search First (Specific)
            person_phone = await search_data_axle_person(owner.name, city, state)
            
            if person_phone:
                owner.phone = person_phone
                owner.enriched = True
                enriched_count += 1
            elif business_phone:
                # Fallback to Business Phone
                owner.phone = business_phone
                owner.enriched = True
                enriched_count += 1
    
    if enriched_count > 0:
        enrichment_status = "partial" if enriched_count < len(owners) else "complete"
    
    # 2. Gemini Enrichment (for other details if needed)
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        for i, owner in enumerate(owners[:3]):  # Enrich top 3 owners
            enriched = await enrich_contact_with_gemini(owner, business_name)
            if enriched:
                owners[i] = enriched
                enriched_count += 1
        
        if enriched_count > 0:
            enrichment_status = "complete" if enriched_count == len(owners[:3]) else "partial"
    
    return LookupOut(
        business_name=business_name,
        owners=owners,
        associates=associates,
        total_contacts_found=len(contacts),
        enrichment_status=enrichment_status
    )


# ========== A-LEADS API ==========

ALEADS_API_URL = "https://api.a-leads.co/gateway/v1/search/advanced-search"

async def search_aleads_contacts(company_name: str) -> List[dict]:
    """
    Search A-Leads for contacts at a company.
    """
    api_key = os.getenv("ALEADS_API_KEY")
    if not api_key:
        print("ERROR: ALEADS_API_KEY not set!")
        return []
    
    headers = {
        "x-api-key": api_key,
        "accept": "application/json",
        "Content-Type": "application/json"
    }
    
    payload = {
        "advanced_filters": {
            "organizations": [company_name]
        },
        "search_type": "total",
        "current_page": 1,
        "page_size": 25
    }
    
    print(f"[A-Leads] Searching for contacts at: {company_name}")
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(ALEADS_API_URL, json=payload, headers=headers, timeout=60) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    print(f"[A-Leads] Error {resp.status}: {error_text[:300]}")
                    return []
                
                data = await resp.json()
                results = data.get("data", [])
                print(f"[A-Leads] Found {len(results)} contacts")
                return results
                
    except Exception as e:
        print(f"[A-Leads] Exception: {type(e).__name__}: {e}")
        return []


def extract_person_info(contact: dict) -> PersonInfo:
    """
    Extract standardized PersonInfo from A-Leads contact data.
    """
    # Name
    full_name = contact.get("member_full_name") or ""
    if not full_name:
        first = contact.get("member_name_first", "") or ""
        last = contact.get("member_name_last", "") or ""
        full_name = f"{first} {last}".strip()
    
    # Title
    title = contact.get("job_title") or contact.get("seniority") or "Unknown"
    
    # Phone - check all possible fields
    phone = (
        contact.get("phone") or 
        contact.get("phone_number") or
        contact.get("member_phone") or 
        contact.get("work_phone") or 
        contact.get("mobile_phone") or
        contact.get("direct_phone") or
        None
    )
    
    # Address - construct from available fields
    address_parts = []
    if contact.get("member_location_raw_address"):
        addr = contact.get("member_location_raw_address")
        # Clean up "United States" only addresses
        if addr.lower() not in ["united states", "united kingdom", "canada"]:
            address_parts.append(addr)
    
    if not address_parts:
        city = contact.get("member_location_city") or contact.get("hq_location_city")
        state = contact.get("member_location_state") or contact.get("hq_location_state")
        if city:
            address_parts.append(city)
        if state:
            address_parts.append(state)
    
    address = ", ".join(address_parts) if address_parts else None
    
    # If still no address, use HQ
    if not address and contact.get("hq_full_address"):
        address = contact.get("hq_full_address")
    
    # LinkedIn
    linkedin = contact.get("linkedin_url") or contact.get("member_linkedin_url")
    
    # Email
    email = contact.get("email") or contact.get("member_email")
    
    return PersonInfo(
        name=full_name or "Unknown",
        title=title,
        phone=phone,
        address=address,
        linkedin=linkedin,
        email=email,
        enriched=False
    )


# ========== GEMINI AI ENRICHMENT ==========

async def enrich_contact_with_gemini(person: PersonInfo, company: str) -> Optional[PersonInfo]:
    """
    Use Gemini AI to find additional contact information like phone and address.
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    
    # Skip if we already have phone and address
    if person.phone and person.address:
        return person
    
    print(f"[Gemini] Enriching: {person.name} at {company}")
    
    # Build the prompt
    prompt = f"""You are a business intelligence assistant. Find the contact information for this executive:

Name: {person.name}
Title: {person.title}
Company: {company}
Current Location: {person.address or 'Unknown'}

Please search for and provide:
1. Phone number (business or direct line if available)
2. Full address (office address or city/state)
3. Email (if publicly available)

IMPORTANT: Only return information you are confident is accurate and publicly available.
If you cannot find reliable information, say "NOT_FOUND" for that field.

Respond in this exact format:
PHONE: [phone number or NOT_FOUND]
ADDRESS: [full address or NOT_FOUND]
EMAIL: [email or NOT_FOUND]
"""

    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
        
        payload = {
            "contents": [{
                "parts": [{"text": prompt}]
            }],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 200
            }
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=30) as resp:
                if resp.status != 200:
                    error = await resp.text()
                    print(f"[Gemini] Error {resp.status}: {error[:200]}")
                    return None
                
                data = await resp.json()
                
                # Extract response text
                candidates = data.get("candidates", [])
                if not candidates:
                    return None
                
                content = candidates[0].get("content", {})
                parts = content.get("parts", [])
                if not parts:
                    return None
                
                response_text = parts[0].get("text", "")
                print(f"[Gemini] Response: {response_text[:200]}")
                
                # Parse the response
                enriched = PersonInfo(
                    name=person.name,
                    title=person.title,
                    phone=person.phone,
                    address=person.address,
                    linkedin=person.linkedin,
                    email=person.email,
                    enriched=True
                )
                
                for line in response_text.split("\n"):
                    line = line.strip()
                    if line.startswith("PHONE:"):
                        value = line.replace("PHONE:", "").strip()
                        if value and value.upper() != "NOT_FOUND":
                            enriched.phone = value
                    elif line.startswith("ADDRESS:"):
                        value = line.replace("ADDRESS:", "").strip()
                        if value and value.upper() != "NOT_FOUND":
                            enriched.address = value
                    elif line.startswith("EMAIL:"):
                        value = line.replace("EMAIL:", "").strip()
                        if value and value.upper() != "NOT_FOUND":
                            enriched.email = value
                
                return enriched
                
    except Exception as e:
        print(f"[Gemini] Exception: {type(e).__name__}: {e}")
        return None


# ========== DATA AXLE ENRICHMENT ==========

async def search_data_axle_phone(business_name: str) -> Optional[str]:
    """
    Search Data Axle for a business phone number using the Places API v1.
    """
    api_key = os.getenv('DATA_AXLE_API_KEY')
    if not api_key:
        return None
        
    url = "https://api.data-axle.com/v1/places/search"
    headers = {"X-AUTH-TOKEN": api_key}
    
    # Simple search for the business
    params = {
        "query": business_name,
        "packages": "standard_v1",
        "limit": "1"
    }
    
    print(f"[Data Axle] Searching phone for: {business_name}")
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, params=params, headers=headers, timeout=10) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    documents = data.get("documents", [])
                    
                    if documents:
                        doc = documents[0]
                        phone = doc.get("phone")
                        if phone:
                            print(f"[Data Axle] Found phone: {phone}")
                            return phone
                else:
                    # Try fallback to v2 match if v1 fails (sometimes keys differ)
                    print(f"[Data Axle] v1 Error {resp.status}, trying fallback...")
                    return await search_data_axle_phone_v2(business_name)
                    
        except Exception as e:
            print(f"[Data Axle] Exception: {e}")
            
    return None

async def search_data_axle_person(name: str, city: str = None, state: str = None) -> Optional[str]:
    """
    Search Data Axle for a specific PERSON to get their direct/home phone.
    """
    api_key = os.getenv('DATA_AXLE_API_KEY')
    if not api_key:
        return None
        
    url = "https://api.data-axle.com/v1/people/search"
    headers = {"X-AUTH-TOKEN": api_key}
    
    # Construct query
    query = f"name:{name}"
    if state:
        query += f" state:{state}"
    if city:
        query += f" city:{city}"
        
    params = {
        "query": query,
        "fields": "phone",
        "limit": "1"
    }
    
    print(f"[Data Axle] Searching person: {name} in {city}, {state}")
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, params=params, headers=headers, timeout=10) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    documents = data.get("documents", [])
                    if documents:
                        phone = documents[0].get("phone")
                        if phone:
                            print(f"[Data Axle] Found person phone: {phone}")
                            return phone
                else:
                    print(f"[Data Axle] Person Search Error {resp.status}")
        except Exception as e:
            print(f"[Data Axle] Person Search Exception: {e}")
            
    return None

# ========== CSV IMPORT ENDPOINT ==========

class CSVImportOut(BaseModel):
    """Response for CSV import"""
    success: bool
    message: str
    company_name: Optional[str] = None
    owners: List[PersonInfo] = []
    associates: List[PersonInfo] = []
    total_imported: int = 0


@router.post("/import-csv", response_model=CSVImportOut)
async def import_aleads_csv(file: UploadFile = File(...)):
    """
    Import contacts from an A-Leads CSV export.
    
    This endpoint accepts a CSV file exported from A-Leads web portal
    and returns the contacts organized into owners and associates,
    complete with phone numbers, emails, and addresses.
    
    Steps:
    1. Export your search results from A-Leads as CSV
    2. Upload the CSV file to this endpoint
    3. Get organized owner/associate data with all contact info
    """
    # Validate file type
    if not file.filename.lower().endswith('.csv'):
        raise HTTPException(
            status_code=400,
            detail="Please upload a CSV file"
        )
    
    try:
        # Parse the CSV
        contacts = await parse_uploaded_csv(file)
        
        if not contacts:
            return CSVImportOut(
                success=False,
                message="No contacts found in CSV. Please check the file format.",
                total_imported=0
            )
        
        # Get company name from first contact
        company_name = contacts[0].company if contacts else "Unknown"
        
        # Separate owners vs associates
        owners = []
        associates = []
        
        OWNER_TITLES = ['owner', 'ceo', 'chief executive', 'founder', 'president', 
                       'principal', 'proprietor', 'managing partner', 'chairman',
                       'cfo', 'chief financial', 'coo', 'chief operating']
        
        for contact in contacts:
            person = PersonInfo(
                name=contact.name,
                title=contact.title or "Unknown",
                phone=contact.phone,
                address=contact.address,
                linkedin=contact.linkedin,
                email=contact.email,
                enriched=False  # From CSV, not AI enriched
            )
            
            # Check if owner
            title_lower = (contact.title or '').lower()
            seniority_lower = (contact.seniority or '').lower()
            
            is_owner = (
                any(t in title_lower for t in OWNER_TITLES) or
                'c_suite' in seniority_lower or
                'owner' in seniority_lower
            )
            
            if is_owner:
                owners.append(person)
            else:
                associates.append(person)
        
        # If no owners identified, promote top 2
        if not owners and associates:
            owners = associates[:2]
            associates = associates[2:]
        
        return CSVImportOut(
            success=True,
            message=f"Successfully imported {len(contacts)} contacts from CSV",
            company_name=company_name,
            owners=owners[:10],  # Cap at 10
            associates=associates[:20],  # Cap at 20
            total_imported=len(contacts)
        )
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"[CSV Import] Error: {type(e).__name__}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Error processing CSV: {str(e)}"
        )
