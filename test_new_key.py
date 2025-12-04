import asyncio
import aiohttp

async def test():
    api_key = "8481b3211ce513e41ac500fe"
    url = "https://api.a-leads.co/gateway/v1/search/advanced-search"
    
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
    
    print("Testing new A-Leads key...")
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload, headers=headers) as resp:
            print(f"Status: {resp.status}")
            text = await resp.text()
            print(f"Response: {text[:1000]}")

asyncio.run(test())
