import os
import asyncio
import aiohttp
from google import genai

async def test_aleads():
    print("\n--- Testing A-Leads ---")
    api_key = os.getenv("ALEADS_API_KEY")
    print(f"Key: {api_key}")
    url = "https://api.a-leads.co/gateway/v1/search/advanced-search"
    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "x-api-key": api_key
    }
    # Simple payload
    payload = {
        "advanced_filters": {"organizations": ["Google"]},
        "search_type": "total",
        "current_page": 1
    }
    
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload, headers=headers) as resp:
            print(f"Status: {resp.status}")
            print(f"Response: {await resp.text()}")

def test_gemini():
    print("\n--- Testing Gemini ---")
    api_key = os.getenv("GOOGLE_GENAI_API_KEY")
    print(f"Key: {api_key[:5]}...")
    
    client = genai.Client(api_key=api_key)
    try:
        print("Listing models...")
        # The SDK might have a different way to list models, let's try the standard client method if available
        # or just try a simple generation with 'gemini-1.5-flash' again to see if it works in isolation
        
        # Try to generate content with a fallback model if flash fails
        models_to_try = ["gemini-1.5-flash", "gemini-1.5-pro", "gemini-1.0-pro"]
        
        for model in models_to_try:
            print(f"Trying model: {model}")
            try:
                response = client.models.generate_content(
                    model=model,
                    contents="Hello, are you working?"
                )
                print(f"Success with {model}: {response.text}")
                break
            except Exception as e:
                print(f"Failed with {model}: {e}")

    except Exception as e:
        print(f"Gemini Client Error: {e}")

if __name__ == "__main__":
    import asyncio
    asyncio.run(test_aleads())
    test_gemini()
