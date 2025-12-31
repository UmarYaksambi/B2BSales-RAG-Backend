# Frontend Integration Guide - KYC Profile API

## 🎯 Overview

The KYC Profile API generates comprehensive B2B sales intelligence profiles using AI-powered research. All completed profiles are **automatically saved** to the database.



### Key Features:
- 🚀 **Optimized Performance:** All 3 sections generated in a single AI call (67-70% fewer API calls)
- 💾 **Auto-Save:** Completed profiles saved to database automatically
- 📊 **Real-time Progress:** Poll endpoint to track generation status
- 📁 **Historical Access:** Retrieve any previously generated profile
- 🔒 **Row-Level Security:** Users can only access their own profiles

### What's New (V2 Unified Generation):
- ✅ **Single AI Call:** All 3 sections (buyer_snapshot, comprehensive_report, keywords) generated together
- ✅ **Faster Processing:** Reduced from ~6-18 minutes to ~3-8 minutes
- ✅ **Simpler Progress Tracking:** One `unified_generation` field instead of tracking 3 separate sections
- ✅ **Better Quality:** AI maintains context across all sections for more coherent insights

### Expected Timing:
- Profile generation typically takes **3-8 minutes**
- Poll every **5 seconds** to check status
- LinkedIn data collection: ~30-60 seconds
- AI report generation: ~2-7 minutes

---

## 📖 Table of Contents

1. [⚡ Quick Start](#-quick-start-30-seconds)
2. [🔐 Authentication](#-authentication)
3. [📡 API Endpoints](#-api-endpoints)
   - [Start Profile Generation](#1️⃣-start-profile-generation-v2)
   - [Check Job Status](#2️⃣-check-job-status)
   - [Get Profile History](#3️⃣-get-profile-history-new)
   - [Get Specific Profile](#4️⃣-get-specific-profile-by-job-id-new)
4. [🔄 Complete Workflow Example](#-complete-workflow-example)
5. [🎨 React Component Example](#-react-component-example)
6. [⚠️ Error Handling](#️-error-handling)
7. [📊 Available Sections](#-available-sections-in-v2-new-unified-structure)
8. [🧪 Testing](#-testing)
9. [🔧 Troubleshooting & Best Practices](#-troubleshooting--best-practices)

---

## ⚡ Quick Start (30 seconds)

Here's a minimal example to get started:

```javascript
// 1. Start profile generation
const response = await axios.post('/api/profiles/v2/start', {
  seller_name: "Jane Smith",
  seller_company: "TechSolutions Inc",
  buyer_name: "John Doe",
  buyer_company: "ACME Corp",
  prompt_type: "anthropic"
}, {
  headers: { 'Authorization': `Bearer ${token}` }
});

const jobId = response.data.job_id;

// 2. Poll for completion
const pollInterval = setInterval(async () => {
  const status = await axios.get(`/api/profiles/v2/status/${jobId}`, {
    headers: { 'Authorization': `Bearer ${token}` }
  });

  if (status.data.status === 'completed') {
    clearInterval(pollInterval);
    console.log('Profile ready:', status.data.sections);
  }
}, 5000);
```

**That's it!** The profile is automatically saved to the database when complete.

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
    "buyer_linkedin_search": "completed",
    "buyer_linkedin_scraping": "completed",
    "seller_linkedin_search": "completed",
    "seller_linkedin_scraping": "completed",
    "unified_generation": "completed"  // All 3 sections generated in single call
  },
  "sections": {
    "buyer_snapshot": {
      "status": "completed",
      "content": "John is a data-driven CTO focused on digital transformation. Top triggers: (1) ROI metrics, (2) scalability, (3) integration capabilities. Best approach: Lead with quantifiable outcomes.",
      "name": "John Doe"
    },
    "comprehensive_report": {
      "status": "completed",
      "content": "# CHAPTER 1: DETAILED BUYER PROFILE & PERSONA\n\n## 1.1 Professional Overview...\n\n[Full 7-chapter report with all analysis]"
    },
    "keywords": {
      "status": "completed",
      "content": "Digital Transformation, Cost Optimization, AI Adoption, Legacy Modernization, Scalability, Cloud Migration"
    }
  },
  "errors": [],
  "database_record_id": "abc123-def456-..."  // Present if saved to DB
}
```

### Understanding Progress Tracking

The `progress` object shows real-time pipeline status:

**Phase 1: LinkedIn Data Collection** (~30-60 seconds)
- `buyer_linkedin_search`: Finding buyer's LinkedIn posts via Tavily
- `buyer_linkedin_scraping`: Extracting buyer's post content via BrightData
- `seller_linkedin_search`: Finding seller's LinkedIn posts via Tavily
- `seller_linkedin_scraping`: Extracting seller's post content via BrightData

**Phase 2: AI Report Generation** (~2-7 minutes)
- `unified_generation`: All 3 sections generated together in single AI call
  - Buyer snapshot (100 words max)
  - Comprehensive report (7 chapters)
  - Strategic keywords (5-6 keywords)

**Status Values:** Each field can be `"pending"`, `"running"`, `"completed"`, or `"error"`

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
    "buyer_snapshot": {
      "status": "completed",
      "content": "John is a data-driven CTO...",
      "name": "John Doe"
    },
    "comprehensive_report": {
      "status": "completed",
      "content": "# CHAPTER 1: DETAILED BUYER PROFILE & PERSONA..."
    },
    "keywords": {
      "status": "completed",
      "content": "Digital Transformation, Cost Optimization, AI Adoption..."
    }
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
    console.log('Buyer Snapshot:', completedJob.sections.buyer_snapshot.content);
    console.log('Comprehensive Report:', completedJob.sections.comprehensive_report.content);
    console.log('Keywords:', completedJob.sections.keywords.content);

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

## 📊 Available Sections in V2 (NEW UNIFIED STRUCTURE)

When a profile completes, these **3 sections** are available:

### 1. `buyer_snapshot`
**Brief executive summary (max 100 words)**
- Buyer psychology (core traits, decision-making style)
- Top 3 buying triggers
- Best approach recommendation
- Quick reference for sales team

### 2. `comprehensive_report`
**Detailed sales intelligence report covering:**
- **Chapter 1:** Detailed Buyer Profile & Persona
- **Chapter 2:** Seller Analysis
- **Chapter 3:** Company Mapping & Strategic Alignment
- **Chapter 4:** Competitive Landscape
- **Chapter 5:** Customer Challenges & Pain Points
- **Chapter 6:** Objection Handling Strategies
- **Chapter 7:** Deal-Closing Strategy
- **Implementation Roadmap** (30-day and 90-day plans)

### 3. `keywords`
**5-6 strategic keywords** representing:
- Key buyer pain points/priorities
- Critical success factors
- Strategic themes/opportunities
- Competitive differentiators
- Core value propositions

### Section Structure

Each section has:
```json
{
  "status": "completed" | "error" | "pending",
  "content": "The actual analysis text...",
  "name": "Section-specific metadata..."
}
```

### Example Response
```json
{
  "job_id": "abc-123",
  "status": "completed",
  "sections": {
    "buyer_snapshot": {
      "status": "completed",
      "content": "John is a data-driven leader focused on digital transformation. Top triggers: (1) ROI metrics, (2) scalability, (3) integration capabilities. Best approach: Lead with quantifiable outcomes.",
      "name": "John Doe"
    },
    "comprehensive_report": {
      "status": "completed",
      "content": "# CHAPTER 1: DETAILED BUYER PROFILE & PERSONA\n\n## 1.1 Professional Overview...\n\n[Full detailed report with all 7 chapters]"
    },
    "keywords": {
      "status": "completed",
      "content": "Digital Transformation, Cost Optimization, AI Adoption, Legacy Modernization, Scalability, Cloud Migration"
    }
  }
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

---

## 🔧 Troubleshooting & Best Practices

### Common Issues

#### 1. "Job not found" (404)
**Problem:** Polling status endpoint returns 404

**Solutions:**
- Verify job_id is correct (copy from start response)
- Check if using correct endpoint (`/v2/status/` not `/status/`)
- Job may have expired (jobs cleared after 24 hours)

#### 2. Job stuck in "running" status
**Problem:** Status never changes to "completed" after 10+ minutes

**Solutions:**
- Check `progress` field to see which step is stuck
- Look at `errors` array for specific error messages
- If `unified_generation` is stuck, AI service may be overloaded - wait or retry
- Contact support if stuck for more than 15 minutes

#### 3. "Authorization header is required" (401)
**Problem:** Token not being sent or recognized

**Solutions:**
- Verify token format: `Bearer YOUR_JWT_TOKEN` (note space after "Bearer")
- Check token expiration
- In production, ensure `APP_ENV=production` is set
- Ensure you're passing token in headers, not query params

#### 4. Empty sections in response
**Problem:** Section status is "completed" but content is empty

**Solutions:**
- Check `errors` array for details
- LinkedIn data may be insufficient (provide more optional fields)
- Retry the profile generation

#### 5. Slow generation (>10 minutes)
**Problem:** Profile takes longer than expected

**Solutions:**
- Normal range is 3-8 minutes, up to 10 minutes is acceptable
- Check your network connection
- Ensure polling interval is not too aggressive (use 5 seconds)

---

### Best Practices

#### ✅ DO:
- **Poll every 5 seconds** - optimal balance between responsiveness and server load
- **Use try-catch blocks** - handle errors gracefully
- **Show progress to users** - display the `progress` field values
- **Implement timeout** - stop polling after 15 minutes and show error
- **Store job_id** - save to local storage to resume polling after page refresh
- **Validate inputs** - check required fields before calling API
- **Handle errors array** - display specific error messages to users

#### ❌ DON'T:
- **Don't poll faster than 3 seconds** - may overload server
- **Don't poll slower than 10 seconds** - users will perceive as slow
- **Don't forget to clear intervals** - memory leaks in long-running apps
- **Don't assume immediate completion** - always implement polling
- **Don't retry immediately on error** - wait 30 seconds before retry
- **Don't hardcode tokens** - always use environment variables

---

### Recommended Polling Implementation

```javascript
const pollWithTimeout = async (jobId, userToken, maxAttempts = 180) => {
  let attempts = 0;

  return new Promise((resolve, reject) => {
    const interval = setInterval(async () => {
      attempts++;

      // Timeout after 15 minutes (180 attempts × 5 seconds)
      if (attempts >= maxAttempts) {
        clearInterval(interval);
        reject(new Error('Profile generation timed out after 15 minutes'));
        return;
      }

      try {
        const response = await axios.get(
          `/api/profiles/v2/status/${jobId}`,
          { headers: { 'Authorization': `Bearer ${userToken}` } }
        );

        const { status, sections, errors } = response.data;

        if (status === 'completed') {
          clearInterval(interval);
          resolve({ sections, jobId });
        } else if (status === 'error') {
          clearInterval(interval);
          reject(new Error(`Generation failed: ${errors.join(', ')}`));
        }
        // Still running - continue polling
      } catch (error) {
        clearInterval(interval);
        reject(error);
      }
    }, 5000); // Poll every 5 seconds
  });
};

// Usage
try {
  const { sections, jobId } = await pollWithTimeout(jobId, userToken);
  console.log('Profile ready!', sections);
} catch (error) {
  console.error('Profile generation failed:', error.message);
}
```

---

### Performance Tips

1. **Provide LinkedIn URLs** - significantly improves profile quality
2. **Include optional fields** - more context = better insights
3. **Use seller_brochure** - helps AI understand your product better
4. **Specify seller_target_solution** - focuses report on specific offerings
5. **Cache completed profiles** - use history endpoint to avoid regenerating

---

### Error Response Format

All errors return this structure:

```json
{
  "detail": "Error message here"
}
```

**HTTP Status Codes:**
- `400` - Bad request (validation error)
- `401` - Unauthorized (missing/invalid token)
- `404` - Not found (invalid job_id or profile_id)
- `500` - Server error (backend issue)

---



