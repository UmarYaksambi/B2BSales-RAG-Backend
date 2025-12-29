# Frontend Integration Guide - KYC Profile API

## 🎯 Overview

The KYC Profile API now **automatically saves** all completed V2 psychological profiles to the database. This guide shows you how to:
1. Start a profile generation (with automatic save)
2. Check job status
3. Retrieve saved profile history
4. Handle authentication

---

## 🔐 Authentication

All endpoints require a **Bearer token** in the Authorization header.

```javascript
headers: {
  'Authorization': `Bearer ${userToken}`,
  'Content-Type': 'application/json'
}
```

**Development Mode:** If backend is in development mode (`APP_ENV=development`), token is optional (uses test user).

**Production Mode:** Token is required, otherwise you'll get `401 Unauthorized`.

---

## 📡 API Endpoints

### Base URL
```
https://your-api-domain.com/api/profiles
```

---

## 1️⃣ Start Profile Generation (V2)

**Automatically saves to database when complete!**

### Endpoint
```
POST /api/profiles/v2/start
```

### Headers
```json
{
  "Authorization": "Bearer YOUR_JWT_TOKEN",
  "Content-Type": "application/json"
}
```

### Request Body
```json
{
  "seller_name": "Jane Smith",
  "seller_company": "TechSolutions Inc",
  "seller_linkedin_url": "https://linkedin.com/in/janesmith",  // Optional
  "seller_website": "https://techsolutions.com",  // Optional
  "seller_job_profile": "VP of Sales",  // Optional
  "seller_target_solution": "CRM Software",  // Optional
  "seller_brochure": "Our CRM helps...",  // Optional

  "buyer_name": "John Doe",
  "buyer_company": "ACME Corp",
  "buyer_linkedin_url": "https://linkedin.com/in/johndoe",  // Optional
  "buyer_website": "https://acmecorp.com",  // Optional
  "buyer_industry": "Manufacturing",  // Optional
  "buyer_job_profile": "Chief Technology Officer",  // Optional
  "buyer_interest": "Looking for CRM solutions",  // Optional

  "prompt_type": "anthropic"  // or "openai"
}
```

### Response
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "running"
}
```

### Example (JavaScript/Axios)
```javascript
const startProfile = async (profileData, userToken) => {
  try {
    const response = await axios.post(
      'https://your-api.com/api/profiles/v2/start',
      profileData,
      {
        headers: {
          'Authorization': `Bearer ${userToken}`,
          'Content-Type': 'application/json'
        }
      }
    );

    return response.data.job_id;
  } catch (error) {
    console.error('Failed to start profile:', error.response.data);
    throw error;
  }
};
```

---

## 2️⃣ Check Job Status

Poll this endpoint to check if the profile generation is complete.

### Endpoint
```
GET /api/profiles/v2/status/{job_id}
```

### Headers
```json
{
  "Authorization": "Bearer YOUR_JWT_TOKEN"
}
```

### Response
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",  // "running", "completed", or "error"
  "progress": {
    "buyer_person_research": "completed",
    "seller_person_research": "completed",
    // ... more progress fields
  },
  "sections": {
    "buyer_persona": {
      "status": "completed",
      "content": "Detailed persona analysis...",
      "name": "John Doe"
    },
    "seller_persona": {
      "status": "completed",
      "content": "Detailed seller analysis...",
      "name": "Jane Smith"
    },
    "company_mapping": {
      "status": "completed",
      "content": "Company fit analysis...",
      "buyer_company": "ACME Corp",
      "seller_company": "TechSolutions Inc"
    },
    // ... more sections
  },
  "errors": [],
  "database_record_id": "abc123-def456-..."  // Present if saved to DB
}
```

### Example (JavaScript/Axios)
```javascript
const checkJobStatus = async (jobId, userToken) => {
  try {
    const response = await axios.get(
      `https://your-api.com/api/profiles/v2/status/${jobId}`,
      {
        headers: {
          'Authorization': `Bearer ${userToken}`
        }
      }
    );

    return response.data;
  } catch (error) {
    console.error('Failed to get status:', error.response.data);
    throw error;
  }
};

// Poll every 5 seconds until complete
const pollUntilComplete = async (jobId, userToken) => {
  while (true) {
    const status = await checkJobStatus(jobId, userToken);

    if (status.status === 'completed') {
      console.log('Profile saved to DB with ID:', status.database_record_id);
      return status;
    } else if (status.status === 'error') {
      throw new Error('Job failed');
    }

    // Wait 5 seconds before next poll
    await new Promise(resolve => setTimeout(resolve, 5000));
  }
};
```

---

## 3️⃣ Get Profile History (NEW!)

Retrieve all previously saved profiles for the authenticated user.

### Endpoint
```
GET /api/profiles/v2/history?limit=10&offset=0
```

### Headers
```json
{
  "Authorization": "Bearer YOUR_JWT_TOKEN"
}
```

### Query Parameters
- `limit` (optional, default: 10) - Number of profiles to return
- `offset` (optional, default: 0) - Number of profiles to skip (for pagination)

### Response
```json
{
  "user_id": "fd3ff615-b248-4e8f-84f1-ff458bf30d48",
  "profiles": [
    {
      "id": "abc123-def456-...",
      "user_id": "fd3ff615-b248-4e8f-84f1-ff458bf30d48",
      "job_id": "550e8400-e29b-41d4-a716-446655440000",
      "job_data": {
        "buyer_persona": {
          "status": "completed",
          "content": "...",
          "name": "John Doe"
        },
        // ... all completed sections
      },
      "created_at": "2025-12-29T10:30:00Z",
      "updated_at": "2025-12-29T10:30:00Z"
    },
    // ... more profiles
  ],
  "count": 10,
  "limit": 10,
  "offset": 0
}
```

### Example (JavaScript/Axios)
```javascript
const getProfileHistory = async (userToken, limit = 10, offset = 0) => {
  try {
    const response = await axios.get(
      `https://your-api.com/api/profiles/v2/history?limit=${limit}&offset=${offset}`,
      {
        headers: {
          'Authorization': `Bearer ${userToken}`
        }
      }
    );

    return response.data;
  } catch (error) {
    console.error('Failed to get history:', error.response.data);
    throw error;
  }
};
```

---

## 4️⃣ Get Specific Profile by Job ID (NEW!)

Retrieve a specific saved profile by its job_id.

### Endpoint
```
GET /api/profiles/v2/history/{job_id}
```

### Headers
```json
{
  "Authorization": "Bearer YOUR_JWT_TOKEN"
}
```

### Response
```json
{
  "id": "abc123-def456-...",
  "user_id": "fd3ff615-b248-4e8f-84f1-ff458bf30d48",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "job_data": {
    "buyer_persona": {
      "status": "completed",
      "content": "Detailed persona analysis...",
      "name": "John Doe"
    },
    "seller_persona": {
      "status": "completed",
      "content": "...",
      "name": "Jane Smith"
    },
    // ... all sections
  },
  "created_at": "2025-12-29T10:30:00Z",
  "updated_at": "2025-12-29T10:30:00Z"
}
```

### Example (JavaScript/Axios)
```javascript
const getProfileByJobId = async (jobId, userToken) => {
  try {
    const response = await axios.get(
      `https://your-api.com/api/profiles/v2/history/${jobId}`,
      {
        headers: {
          'Authorization': `Bearer ${userToken}`
        }
      }
    );

    return response.data;
  } catch (error) {
    if (error.response.status === 404) {
      console.log('Profile not found');
    }
    throw error;
  }
};
```

---

## 🔄 Complete Workflow Example

```javascript
const generateAndSaveProfile = async (profileData, userToken) => {
  try {
    // Step 1: Start profile generation
    console.log('Starting profile generation...');
    const jobId = await startProfile(profileData, userToken);
    console.log('Job started:', jobId);

    // Step 2: Poll until complete
    console.log('Waiting for completion...');
    const completedJob = await pollUntilComplete(jobId, userToken);
    console.log('Profile completed!');
    console.log('Saved to database with ID:', completedJob.database_record_id);

    // Step 3: Access the results
    console.log('Buyer Persona:', completedJob.sections.buyer_persona.content);
    console.log('Company Mapping:', completedJob.sections.company_mapping.content);

    // Step 4: Later, retrieve from history
    const savedProfile = await getProfileByJobId(jobId, userToken);
    console.log('Retrieved from database:', savedProfile);

    return completedJob;
  } catch (error) {
    console.error('Error:', error);
    throw error;
  }
};
```

---

## 🎨 React Component Example

```jsx
import React, { useState, useEffect } from 'react';
import axios from 'axios';

function ProfileGenerator({ userToken }) {
  const [jobId, setJobId] = useState(null);
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(false);
  const [history, setHistory] = useState([]);

  // Start profile generation
  const startProfile = async (profileData) => {
    setLoading(true);
    try {
      const response = await axios.post(
        '/api/profiles/v2/start',
        profileData,
        {
          headers: {
            'Authorization': `Bearer ${userToken}`,
            'Content-Type': 'application/json'
          }
        }
      );
      setJobId(response.data.job_id);
    } catch (error) {
      console.error('Failed to start profile:', error);
    }
  };

  // Poll for status
  useEffect(() => {
    if (!jobId) return;

    const interval = setInterval(async () => {
      try {
        const response = await axios.get(
          `/api/profiles/v2/status/${jobId}`,
          {
            headers: {
              'Authorization': `Bearer ${userToken}`
            }
          }
        );

        setStatus(response.data);

        if (response.data.status === 'completed') {
          setLoading(false);
          clearInterval(interval);
          console.log('Saved to DB:', response.data.database_record_id);
        }
      } catch (error) {
        console.error('Failed to get status:', error);
        clearInterval(interval);
      }
    }, 5000);

    return () => clearInterval(interval);
  }, [jobId, userToken]);

  // Load history
  const loadHistory = async () => {
    try {
      const response = await axios.get(
        '/api/profiles/v2/history?limit=10',
        {
          headers: {
            'Authorization': `Bearer ${userToken}`
          }
        }
      );
      setHistory(response.data.profiles);
    } catch (error) {
      console.error('Failed to load history:', error);
    }
  };

  return (
    <div>
      <button onClick={() => startProfile(/* your data */)}>
        Generate Profile
      </button>

      {loading && <p>Generating... {status?.progress}</p>}

      {status?.status === 'completed' && (
        <div>
          <h2>Profile Complete!</h2>
          <p>Saved to database: {status.database_record_id}</p>
          {/* Display sections */}
        </div>
      )}

      <button onClick={loadHistory}>Load History</button>

      <ul>
        {history.map(profile => (
          <li key={profile.id}>
            Job {profile.job_id} - {profile.created_at}
          </li>
        ))}
      </ul>
    </div>
  );
}
```

---

## ⚠️ Error Handling

### Common Errors

**401 Unauthorized**
```json
{
  "detail": "Authorization header is required."
}
```
→ User needs to log in / provide valid token

**404 Not Found**
```json
{
  "detail": "Job not found"
}
```
→ Invalid job_id or profile doesn't exist

**404 Not Found (History)**
```json
{
  "detail": "Profile not found or you don't have permission to access it"
}
```
→ Job_id doesn't exist or belongs to another user (RLS blocks access)

**500 Internal Server Error**
```json
{
  "detail": "Failed to retrieve profiles: Database connection error"
}
```
→ Backend issue, retry or contact support

---

## 🔒 Security Notes

1. **Row Level Security (RLS):** Users can only access their own profiles
2. **JWT Required:** All endpoints need authentication in production
3. **Automatic Save:** Profiles are auto-saved when job completes
4. **No Manual Save Needed:** Just poll for completion and it's saved!

---

## 📊 Available Sections in V2

When a profile completes, these sections are available:

- `buyer_persona` - Detailed buyer psychological profile
- `seller_persona` - Detailed seller profile
- `seller_knowledge_base` - Seller's product/service knowledge
- `company_mapping` - How companies align
- `company_mapping_manus` - Advanced company mapping (Manus AI)
- `competitor_analysis` - Competitive landscape
- `customer_challenges` - Buyer's pain points
- `objection_handling` - How to handle objections
- `seller_help_company_level` - How seller helps at company level
- `seller_help_solution_level` - Solution-specific help
- `seller_use_cases` - Relevant use cases
- `strategy` - Deal-closing strategy

Each section has:
```json
{
  "status": "completed" | "error" | "pending",
  "content": "The actual analysis text...",
  // ... other metadata
}
```

---

## 🧪 Testing

### Development Environment
Set backend `APP_ENV=development` and you can test without tokens:

```javascript
// No Authorization header needed in dev mode
const response = await axios.post('/api/profiles/v2/start', profileData);
```

### Production Environment
Always include Authorization header:

```javascript
const response = await axios.post(
  '/api/profiles/v2/start',
  profileData,
  {
    headers: {
      'Authorization': `Bearer ${userToken}`
    }
  }
);
```



