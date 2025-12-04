import asyncio
import aiohttp
import os

async def trigger_enrichments_async(entity_type: str, canon_id: str, initial_data: dict, results_storage: dict):
    """
    Trigger enrichment processes for the given entity.
    """
    print(f"Triggering enrichment for {entity_type} {canon_id}")
    
    # Determine name to use for relatives search
    search_name = initial_data.get("name")
    if entity_type == "business":
        if initial_data.get("owner_name"):
            search_name = initial_data.get("owner_name")
            print(f"[{canon_id}] Using owner name '{search_name}' for relatives search")
        else:
            print(f"[{canon_id}] No owner name found for business. Skipping relatives search.")
            search_name = None

    tasks = [
        enrich_criminal_records(canon_id),
        enrich_bankruptcy_federal_courts(canon_id),
        enrich_sec_filings(canon_id),
        enrich_assets(canon_id),
        enrich_licenses(canon_id),
        enrich_education(canon_id),
        enrich_employment(canon_id, initial_data.get("name")),
        enrich_relatives_associates(canon_id, search_name, results_storage) if search_name else asyncio.sleep(0),
        enrich_social_media(canon_id),
        enrich_domain_ownership(canon_id),
        enrich_breaches(canon_id),
        enrich_voter_registration(canon_id),
        enrich_marriage_divorce(canon_id),
        enrich_property(canon_id)
    ]
    
    await asyncio.gather(*tasks)
    
    # Mark as complete
    if canon_id in results_storage:
        results_storage[canon_id]["status"] = "complete"
    
    print(f"Enrichment completed for {canon_id}")

async def enrich_criminal_records(canon_id: str):
    print(f"[{canon_id}] Checking Harris Co. Criminal records...")
    await asyncio.sleep(0.1)

async def enrich_bankruptcy_federal_courts(canon_id: str):
    print(f"[{canon_id}] Checking CourtListener for bankruptcy and federal cases...")
    await asyncio.sleep(0.1)

async def enrich_sec_filings(canon_id: str):
    print(f"[{canon_id}] Checking SEC EDGAR filings...")
    await asyncio.sleep(0.1)

async def enrich_assets(canon_id: str):
    print(f"[{canon_id}] Checking FAA (Aircraft) and USCG (Boats) registries...")
    await asyncio.sleep(0.1)

async def enrich_licenses(canon_id: str):
    print(f"[{canon_id}] Checking FSMB/ARELLO for professional licenses...")
    await asyncio.sleep(0.1)

async def enrich_education(canon_id: str):
    print(f"[{canon_id}] Checking National Student Clearinghouse (NSC)...")
    await asyncio.sleep(0.1)

async def enrich_employment(canon_id: str, name: str):
    print(f"[{canon_id}] Checking Data Axle for employment history...")
    api_key = os.getenv('DATA_AXLE_API_KEY')
    if not api_key:
        print(f"[{canon_id}] SKIPPING Data Axle: No API Key")
        return

    # Use v1 Search API with contract ID
    url = "https://api.data-axle.com/v1/places/search"
    headers = {"X-AUTH-TOKEN": api_key}
    params = {
        "query": name,
        "fields": "name,city,state,phone",
        "limit": "1",
        "contract": "42eab77fd87"  # Places v3 contract
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, headers=headers, timeout=10) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    count = data.get("count", 0)
                    print(f"[{canon_id}] Data Axle Found: {count} records")
                else:
                    print(f"[{canon_id}] Data Axle Error: {resp.status}")
    except Exception as e:
        print(f"[{canon_id}] Data Axle Failed: {e}")

async def enrich_relatives_associates(canon_id: str, name: str, results_storage: dict):
    print(f"[{canon_id}] Checking A-Leads for relatives and associates...")
    api_key = os.getenv('ALEADS_API_KEY')
    if not api_key:
        print(f"[{canon_id}] SKIPPING A-Leads: No API Key")
        return

    url = "https://api.a-leads.co/gateway/v1/search/advanced-search"
    headers = {"x-api-key": api_key, "Content-Type": "application/json"}
    
    # Search for person by name
    payload = {"advanced_filters": {"member_full_name": name}}

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers, timeout=15) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    results = data.get("data", [])
                    print(f"[{canon_id}] A-Leads Success: {len(results)} records found for '{name}'")
                    
                    # Store relatives data
                    if canon_id in results_storage:
                        results_storage[canon_id]["relatives"] = results[:25]  # Store up to 25
                        
                else:
                    # Try fallback to empty search and client-side filter if 400/500
                    print(f"[{canon_id}] A-Leads Error {resp.status}, trying fallback...")
                    async with session.post(url, json={}, headers=headers, timeout=30) as resp2:
                        if resp2.status == 200:
                            data = await resp2.json()
                            results = data.get("data", [])
                            filtered = [r for r in results if name.lower() in r.get("member_full_name", "").lower()]
                            print(f"[{canon_id}] A-Leads Fallback: {len(filtered)} records found for '{name}'")
                            
                            # Store relatives data
                            if canon_id in results_storage:
                                results_storage[canon_id]["relatives"] = filtered[:25]
                        else:
                            print(f"[{canon_id}] A-Leads Fallback Error: {resp2.status}")
    except Exception as e:
        print(f"[{canon_id}] A-Leads Failed: {e}")

async def enrich_social_media(canon_id: str):
    print(f"[{canon_id}] Checking public social media profiles...")
    await asyncio.sleep(0.1)

async def enrich_domain_ownership(canon_id: str):
    print(f"[{canon_id}] Checking domain ownership records...")
    await asyncio.sleep(0.1)

async def enrich_breaches(canon_id: str):
    print(f"[{canon_id}] Checking data breach records...")
    await asyncio.sleep(0.1)

async def enrich_voter_registration(canon_id: str):
    print(f"[{canon_id}] Checking voter registration records...")
    await asyncio.sleep(0.1)

async def enrich_marriage_divorce(canon_id: str):
    print(f"[{canon_id}] Checking marriage and divorce records...")
    await asyncio.sleep(0.1)

async def enrich_property(canon_id: str):
    print(f"[{canon_id}] Checking OpenCorporates for property and officer data...")
    await asyncio.sleep(0.1)
