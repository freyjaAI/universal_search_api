import os
import json
from typing import Optional, List
from pydantic import BaseModel
from google import genai
from google.genai import types

class ExtractedContact(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    job_title: Optional[str] = None
    department: Optional[str] = None
    confidence_score: Optional[float] = None

async def extract_contacts_from_website(company_website: str) -> List[dict]:
    """
    Uses Gemini AI with Google Search and URL context to extract contacts from a company website.
    """
    api_key = os.getenv("GOOGLE_GENAI_API_KEY")
    if not api_key:
        print("Warning: GOOGLE_GENAI_API_KEY not set.")
        return []

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=120_000)
        )

        prompt = f"""
        You are tasked with extracting company contact details for: {company_website}
        
        1. Primary Sources: Check official website (Contact Us, About Us, Investor Relations)
        2. Contact Priority: Investment/sales contacts > Generic company emails > Employee contacts
        3. Extract: name, email, phone, job_title, job_level, department, confidence_score
        4. Return valid JSON only, as a list of objects.
        """

        print(f"Gemini Prompting for: {company_website}")
        response = client.models.generate_content(
            model="gemini-1.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.3,
                tools=[
                    types.Tool(google_search=types.GoogleSearch())
                ],
                response_mime_type="application/json"
            )
        )
        
        print(f"Gemini Response Text: {response.text[:200]}...") # Log first 200 chars
        
        if response.text:
            try:
                # Clean up json block if present
                text = response.text.strip()
                if text.startswith("```json"):
                    text = text[7:]
                if text.endswith("```"):
                    text = text[:-3]
                
                data = json.loads(text)
                print(f"Gemini Parsed Data: {data}")
                if isinstance(data, list):
                    return data
                elif isinstance(data, dict):
                    return [data]
            except json.JSONDecodeError:
                print(f"Gemini JSON Decode Error: {response.text[:100]}")
                
        return []

    except Exception as e:
        print(f"Gemini AI Exception: {e}")
        return []
