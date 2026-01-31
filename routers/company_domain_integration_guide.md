# `/companyDomains` Endpoint Integration Guide

## Endpoint
```
POST /companyDomains
```

## Authentication
Include the user's authentication token in the request headers:
```javascript
headers: {
  'Authorization': 'Bearer YOUR_ACCESS_TOKEN'
}
```

## Request Body
```json
{
  "company_url": "https://www.example.com"
}
```

## Response (Success - 200)
```json
{
  "primary_domain": "Technology",
  "sub_domains": "Software, Cloud Services, AI/ML"
}
```

## Example Frontend Code
```javascript
async function getCompanyDomains(companyUrl, accessToken) {
  const response = await fetch('/companyDomains', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${accessToken}`
    },
    body: JSON.stringify({
      company_url: companyUrl
    })
  });

  if (!response.ok) {
    throw new Error(`Error: ${response.status}`);
  }

  return await response.json();
}

// Usage
const result = await getCompanyDomains('https://www.microsoft.com', userToken);
console.log(result.primary_domain);  // "Technology"
console.log(result.sub_domains);     // "Software, Cloud Services, Operating Systems"
```

## Error Responses
- **400**: Invalid/empty company URL
- **401**: Missing/invalid authentication token
- **500/502**: Server or AI model error

## Notes
- `sub_domains` is a comma-separated string, split it if you need an array
- The endpoint uses web search, so it may take 5-10 seconds to respond
- Both fields return "Unknown" or empty string if information cannot be determined
