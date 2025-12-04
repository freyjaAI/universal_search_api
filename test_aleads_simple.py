import asyncio
import aiohttp

async def test():
    api_key = "89abe94eaefce7732cbcba16"
    url = "https://api.a-leads.co/gateway/v1/search/advanced-search"
    
    # Test 1: Exact spec from user
    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "x-api-key": api_key
    }
    
    payload = {
        "advanced_filters": {
            "organizations": ["Google"]
        },
        "search_type": "total",
        "current_page": 1
    }
    
    print("Test 1: Exact user spec (lowercase content-type)")
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload, headers=headers) as resp:
            print(f"Status: {resp.status}")
            text = await resp.text()
            print(f"Response: {text[:500]}")
    
    # Test 2: Try with just search_type
    print("\n\nTest 2: Minimal payload")
    payload2 = {
        "search_type": "total",
        "current_page": 1
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload2, headers=headers) as resp:
            print(f"Status: {resp.status}")
            text = await resp.text()
            print(f"Response: {text[:500]}")

asyncio.run(test())
