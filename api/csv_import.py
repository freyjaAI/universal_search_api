#!/usr/bin/env python3
"""
A-Leads CSV Import Module
-------------------------
Parses A-Leads CSV exports to get the full contact data including:
- Phone numbers
- Email addresses
- LinkedIn profiles
- Full addresses
"""
import csv
import io
from typing import List, Optional
from pydantic import BaseModel
from fastapi import UploadFile

class ImportedContact(BaseModel):
    """Contact data from A-Leads CSV export"""
    name: str
    title: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    linkedin: Optional[str] = None
    address: Optional[str] = None
    company: Optional[str] = None
    # Additional fields A-Leads may include
    department: Optional[str] = None
    seniority: Optional[str] = None
    industry: Optional[str] = None
    company_size: Optional[str] = None
    website: Optional[str] = None

# Common A-Leads CSV column name mappings
COLUMN_MAPPINGS = {
    # Name fields
    'name': ['name', 'full_name', 'full name', 'member_full_name', 'contact_name', 'contact name'],
    'first_name': ['first_name', 'first name', 'firstname', 'member_name_first'],
    'last_name': ['last_name', 'last name', 'lastname', 'member_name_last'],
    
    # Contact info
    'phone': ['phone', 'phone_number', 'phone number', 'direct_phone', 'direct phone', 'mobile', 'mobile_phone', 'work_phone', 'telephone'],
    'email': ['email', 'email_address', 'email address', 'work_email', 'business_email'],
    'linkedin': ['linkedin', 'linkedin_url', 'linkedin url', 'linkedin_profile', 'member_linkedin_url'],
    
    # Job info
    'title': ['title', 'job_title', 'job title', 'position', 'role'],
    'department': ['department', 'dept'],
    'seniority': ['seniority', 'seniority_level', 'level'],
    
    # Company info
    'company': ['company', 'company_name', 'company name', 'organization', 'employer'],
    'industry': ['industry', 'sector'],
    'company_size': ['company_size', 'company size', 'employees', 'employee_count', 'headcount'],
    'website': ['website', 'company_website', 'url', 'domain'],
    
    # Location
    'city': ['city', 'location_city', 'member_location_city'],
    'state': ['state', 'location_state', 'member_location_state', 'region'],
    'country': ['country', 'location_country', 'member_location_country'],
    'address': ['address', 'full_address', 'location', 'member_location_raw_address', 'hq_full_address'],
}


def find_column(headers: List[str], field: str) -> Optional[int]:
    """Find the column index for a given field, checking multiple possible names."""
    possible_names = COLUMN_MAPPINGS.get(field, [field])
    headers_lower = [h.lower().strip() for h in headers]
    
    for name in possible_names:
        if name.lower() in headers_lower:
            return headers_lower.index(name.lower())
    return None


def parse_aleads_csv(csv_content: str) -> List[ImportedContact]:
    """
    Parse A-Leads CSV export and return list of contacts.
    
    Args:
        csv_content: The raw CSV string content
        
    Returns:
        List of ImportedContact objects
    """
    contacts = []
    
    # Parse CSV
    reader = csv.reader(io.StringIO(csv_content))
    rows = list(reader)
    
    if not rows:
        return contacts
    
    # First row is headers
    headers = rows[0]
    
    # Find column indices
    col_name = find_column(headers, 'name')
    col_first_name = find_column(headers, 'first_name')
    col_last_name = find_column(headers, 'last_name')
    col_phone = find_column(headers, 'phone')
    col_email = find_column(headers, 'email')
    col_linkedin = find_column(headers, 'linkedin')
    col_title = find_column(headers, 'title')
    col_company = find_column(headers, 'company')
    col_department = find_column(headers, 'department')
    col_seniority = find_column(headers, 'seniority')
    col_industry = find_column(headers, 'industry')
    col_company_size = find_column(headers, 'company_size')
    col_website = find_column(headers, 'website')
    col_address = find_column(headers, 'address')
    col_city = find_column(headers, 'city')
    col_state = find_column(headers, 'state')
    col_country = find_column(headers, 'country')
    
    # Parse each row
    for row in rows[1:]:
        if not row or all(cell.strip() == '' for cell in row):
            continue  # Skip empty rows
            
        def get_val(col_idx: Optional[int]) -> Optional[str]:
            if col_idx is None or col_idx >= len(row):
                return None
            val = row[col_idx].strip()
            return val if val else None
        
        # Build name
        name = get_val(col_name)
        if not name:
            first = get_val(col_first_name) or ''
            last = get_val(col_last_name) or ''
            name = f"{first} {last}".strip()
        
        if not name:
            continue  # Skip if no name
        
        # Build address
        address = get_val(col_address)
        if not address:
            city = get_val(col_city)
            state = get_val(col_state)
            country = get_val(col_country)
            parts = [p for p in [city, state, country] if p]
            address = ', '.join(parts) if parts else None
        
        contact = ImportedContact(
            name=name,
            title=get_val(col_title),
            phone=get_val(col_phone),
            email=get_val(col_email),
            linkedin=get_val(col_linkedin),
            address=address,
            company=get_val(col_company),
            department=get_val(col_department),
            seniority=get_val(col_seniority),
            industry=get_val(col_industry),
            company_size=get_val(col_company_size),
            website=get_val(col_website),
        )
        contacts.append(contact)
    
    return contacts


async def parse_uploaded_csv(file: UploadFile) -> List[ImportedContact]:
    """
    Parse an uploaded CSV file.
    
    Args:
        file: FastAPI UploadFile object
        
    Returns:
        List of ImportedContact objects
    """
    content = await file.read()
    
    # Try different encodings
    for encoding in ['utf-8', 'utf-8-sig', 'latin-1', 'cp1252']:
        try:
            csv_content = content.decode(encoding)
            return parse_aleads_csv(csv_content)
        except UnicodeDecodeError:
            continue
    
    raise ValueError("Could not decode CSV file. Please ensure it's a valid CSV with UTF-8 encoding.")
