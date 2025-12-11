# KYC API - Frontend Integration Guide



All profile endpoints are prefixed with `/api/profiles`

---

## Table of Contents
1. [Endpoints](#endpoints)
2. [Data Models](#data-models)
3. [Workflow & Usage Examples](#workflow--usage-examples)
4. [Error Handling](#error-handling)
5. [Job Lifecycle](#job-lifecycle)

---


## Endpoints

### 1. Start Profile Generation

**Endpoint:** `POST /api/profiles/start`

**Description:** Initiates a new profile generation job. This is an asynchronous operation that returns immediately with a job ID.

#### Request Body

```json
{
  "buyer_name": "string (required)",
  "buyer_company": "string (required)",
  "buyer_job_profile": "string (optional)",
  "seller_name": "string (optional)",
  "seller_company": "string (optional)",
  "target_products": "string (optional)",
  "prompt_type": "string (required: 'anthropic' or 'openai')"
}
```

#### Field Descriptions

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `buyer_name` | string | ✅ Yes | Full name of the buyer/customer |
| `buyer_company` | string | ✅ Yes | Company name where buyer works |
| `buyer_job_profile` | string | ❌ No | Job title/role of the buyer (helps tailor analysis) |
| `seller_name` | string | ❌ No | Name of the salesperson (if analyzing seller-buyer match) |
| `seller_company` | string | ❌ No | Company name where seller works |
| `target_products` | string | ❌ No | Products/services being sold (for strategy generation) |
| `prompt_type` | string | ✅ Yes | AI model to use: `"anthropic"` (Claude) or `"openai"` (GPT-4) |

#### Example Request - Buyer Only

```bash
curl -X POST "http://localhost:8000/api/profiles/start" \
  -H "Content-Type: application/json" \
  -d '{
    "buyer_name": "Satya Nadella",
    "buyer_company": "Microsoft",
    "buyer_job_profile": "CEO",
    "prompt_type": "anthropic"
  }'
```

```javascript
// JavaScript/Frontend Example
const response = await fetch('http://localhost:8000/api/profiles/start', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
  },
  body: JSON.stringify({
    buyer_name: "Satya Nadella",
    buyer_company: "Microsoft",
    buyer_job_profile: "CEO",
    prompt_type: "anthropic"
  })
});

const data = await response.json();
console.log(data.job_id); // Save this for status checks
```

#### Example Request - Buyer + Seller (Full Analysis)

```json
{
  "buyer_name": "Satya Nadella",
  "buyer_company": "Microsoft",
  "buyer_job_profile": "CEO",
  "seller_name": "Marc Benioff",
  "seller_company": "Salesforce",
  "target_products": "CRM and Cloud Solutions",
  "prompt_type": "anthropic"
}
```

#### Response (200 OK)

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "running"
}
```

#### Response Fields

| Field | Type | Description |
|-------|------|-------------|
| `job_id` | string (UUID) | Unique identifier for this job. **Save this!** |
| `status` | string | Initial status, always `"running"` |

---

### 2. Get Job Status

**Endpoint:** `GET /api/profiles/status/{job_id}`

**Description:** Check the current status and progress of a profile generation job. Poll this endpoint to get real-time updates.

#### Path Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `job_id` | string (UUID) | The job ID returned from `/start` endpoint |

#### Example Request

```bash
curl "http://localhost:8000/api/profiles/status/550e8400-e29b-41d4-a716-446655440000"
```

```javascript
// JavaScript polling example
async function pollJobStatus(jobId) {
  const response = await fetch(
    `http://localhost:8000/api/profiles/status/${jobId}`
  );
  return await response.json();
}

// Poll every 5 seconds
const intervalId = setInterval(async () => {
  const status = await pollJobStatus(jobId);

  if (status.status === 'completed' || status.status === 'error') {
    clearInterval(intervalId);
    // Handle completion
  }

  // Update UI with progress
  console.log('Progress:', status.progress);
}, 5000);
```

#### Response (200 OK) - Job Running

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "running",
  "progress": {
    "buyer_tavily_search": "completed",
    "buyer_posts_scraping": "completed",
    "seller_tavily_search": "running",
    "seller_posts_scraping": "pending",
    "buyer_company_queries": "completed",
    "seller_company_queries": "running",
    "company_mapping_generation": "pending",
    "company_mapping_manus_generation": "pending",
    "strategy_generation": "pending",
    "internal_analysis_generation": "pending"
  },
  "sections": {
    "buyer_profile": {
      "status": "completed",
      "content": "# KNOW YOUR CUSTOMER PROFILE\n\n## Personal Background...",
      "name": "Satya Nadella"
    },
    "seller_profile": {
      "status": "running",
      "content": "",
      "name": "Marc Benioff"
    },
    "company_mapping": {
      "status": "pending",
      "content": "",
      "buyer_company": "Microsoft",
      "seller_company": "Salesforce"
    },
    "company_mapping_manus": {
      "status": "pending",
      "content": "",
      "buyer_company": "Microsoft",
      "seller_company": "Salesforce"
    },
    "strategy": {
      "status": "pending",
      "content": ""
    },
    "internal_analysis": {
      "status": "pending",
      "content": "",
      "name": "Satya Nadella"
    }
  },
  "errors": []
}
```

#### Response (200 OK) - Job Completed

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "progress": {
    "buyer_tavily_search": "completed",
    "buyer_posts_scraping": "completed",
    "seller_tavily_search": "completed",
    "seller_posts_scraping": "completed",
    "buyer_company_queries": "completed",
    "seller_company_queries": "completed",
    "company_mapping_generation": "completed",
    "company_mapping_manus_generation": "completed",
    "strategy_generation": "completed",
    "internal_analysis_generation": "completed"
  },
  "sections": {
    "buyer_profile": {
      "status": "completed",
      "content": "# KNOW YOUR CUSTOMER PROFILE\n\n## Personal Background\n[Full markdown content here...]",
      "name": "Satya Nadella"
    },
    "seller_profile": {
      "status": "completed",
      "content": "# SELLER PROFILE\n\n## Analysis\n[Full markdown content here...]",
      "name": "Marc Benioff"
    },
    "company_mapping": {
      "status": "completed",
      "content": "# COMPANY ALIGNMENT ANALYSIS\n\n[Full markdown content here...]",
      "buyer_company": "Microsoft",
      "seller_company": "Salesforce"
    },
    "company_mapping_manus": {
      "status": "completed",
      "content": "# ADVANCED COMPANY MAPPING\n\n[Full markdown content here...]",
      "buyer_company": "Microsoft",
      "seller_company": "Salesforce"
    },
    "strategy": {
      "status": "completed",
      "content": "# DEAL-CLOSING STRATEGY\n\n[Full markdown content here...]"
    },
    "internal_analysis": {
      "status": "completed",
      "content": "# INTERNAL SALES ANALYSIS\n\n[Full markdown content here...]",
      "name": "Satya Nadella"
    }
  },
  "errors": []
}
```

#### Response (200 OK) - Buyer Only Mode (No Seller)

When no seller information is provided, seller-related sections are skipped:

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "progress": {
    "buyer_tavily_search": "completed",
    "buyer_posts_scraping": "completed",
    "seller_tavily_search": "skipped",
    "seller_posts_scraping": "skipped",
    "buyer_company_queries": "completed",
    "seller_company_queries": "skipped",
    "company_mapping_generation": "skipped",
    "company_mapping_manus_generation": "skipped",
    "strategy_generation": "skipped",
    "internal_analysis_generation": "completed"
  },
  "sections": {
    "buyer_profile": {
      "status": "completed",
      "content": "# KNOW YOUR CUSTOMER PROFILE...",
      "name": "Satya Nadella"
    },
    "seller_profile": {
      "status": "skipped",
      "content": "Seller profile not requested",
      "name": "N/A"
    },
    "company_mapping": {
      "status": "skipped",
      "content": "Company mapping requires company research data...",
      "buyer_company": "Microsoft",
      "seller_company": "N/A"
    },
    "company_mapping_manus": {
      "status": "skipped",
      "content": "Manus company mapping requires seller company information.",
      "buyer_company": "Microsoft",
      "seller_company": "N/A"
    },
    "strategy": {
      "status": "skipped",
      "content": "Deal strategy requires seller profile information..."
    },
    "internal_analysis": {
      "status": "completed",
      "content": "# INTERNAL SALES ANALYSIS...",
      "name": "Satya Nadella"
    }
  },
  "errors": []
}
```

#### Response (200 OK) - Job with Errors

If some steps fail but job continues:

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "progress": {
    "buyer_tavily_search": "error",
    "buyer_posts_scraping": "error",
    "seller_tavily_search": "completed",
    "seller_posts_scraping": "completed",
    "buyer_company_queries": "completed",
    "seller_company_queries": "completed",
    "company_mapping_generation": "completed",
    "company_mapping_manus_generation": "completed",
    "strategy_generation": "completed",
    "internal_analysis_generation": "completed"
  },
  "sections": {
    "buyer_profile": {
      "status": "completed",
      "content": "# Customer Profile - Limited Data Available\n\nUnfortunately, no LinkedIn posts were found...",
      "name": "Satya Nadella"
    },
    "seller_profile": {
      "status": "completed",
      "content": "# SELLER PROFILE...",
      "name": "Marc Benioff"
    }
  },
  "errors": [
    "Buyer Tavily search: API rate limit exceeded",
    "Buyer posts scraping: No posts found"
  ]
}
```

#### Response (404 Not Found)

```json
{
  "detail": "Job not found"
}
```

---

### 3. Summarize Job Results

**Endpoint:** `POST /api/profiles/summarize/{job_id}`

**Description:** Summarize all completed sections to ~800 words each. Useful for generating executive summaries. **Can only be called once per job.**

#### Path Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `job_id` | string (UUID) | The job ID of a **completed** job |

#### Example Request

```bash
curl -X POST "http://localhost:8000/api/profiles/summarize/550e8400-e29b-41d4-a716-446655440000"
```

```javascript
// JavaScript Example
async function summarizeJob(jobId) {
  const response = await fetch(
    `http://localhost:8000/api/profiles/summarize/${jobId}`,
    { method: 'POST' }
  );
  return await response.json();
}
```

#### Response (200 OK)

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "summarized",
  "sections": {
    "buyer_profile": {
      "status": "completed",
      "content": "# EXECUTIVE SUMMARY - BUYER PROFILE\n\n[Condensed 800-word summary...]",
      "name": "Satya Nadella"
    },
    "seller_profile": {
      "status": "completed",
      "content": "# EXECUTIVE SUMMARY - SELLER PROFILE\n\n[Condensed 800-word summary...]",
      "name": "Marc Benioff"
    },
    "company_mapping": {
      "status": "completed",
      "content": "# EXECUTIVE SUMMARY - COMPANY MAPPING\n\n[Condensed summary...]",
      "buyer_company": "Microsoft",
      "seller_company": "Salesforce"
    },
    "company_mapping_manus": {
      "status": "completed",
      "content": "# EXECUTIVE SUMMARY - ADVANCED MAPPING\n\n[Condensed summary...]",
      "buyer_company": "Microsoft",
      "seller_company": "Salesforce"
    },
    "strategy": {
      "status": "completed",
      "content": "# EXECUTIVE SUMMARY - STRATEGY\n\n[Condensed summary...]"
    }
  }
}
```

#### Response (400 Bad Request) - Job Not Completed

```json
{
  "detail": "Job is not completed yet"
}
```

#### Response (400 Bad Request) - Already Summarized

```json
{
  "detail": "Job has already been summarized"
}
```

#### Response (404 Not Found)

```json
{
  "detail": "Job not found"
}
```

---

## Data Models

### Progress Status Values

Each progress item can have these values:

| Status | Description |
|--------|-------------|
| `"pending"` | Task not started yet |
| `"running"` | Task is currently executing |
| `"completed"` | Task finished successfully |
| `"error"` | Task failed (check `errors` array) |
| `"skipped"` | Task was not needed (e.g., no seller provided) |

### Section Status Values

Each section can have these statuses:

| Status | Description |
|--------|-------------|
| `"pending"` | Section generation not started |
| `"running"` | Section is being generated |
| `"completed"` | Section successfully generated (content available) |
| `"error"` | Section generation failed |
| `"skipped"` | Section not needed for this request |

### Sections Breakdown

| Section Key | Description | Content Format | When Available |
|-------------|-------------|----------------|----------------|
| `buyer_profile` | Psychological profile of buyer | Markdown | Always |
| `seller_profile` | Profile of seller/salesperson | Markdown | Only if `seller_name` provided |
| `company_mapping` | Analysis of buyer-seller company alignment | Markdown | Only if both companies provided |
| `company_mapping_manus` | Advanced company mapping using Manus AI | Markdown | Only if both companies provided |
| `strategy` | Deal-closing strategy and recommendations | Markdown | Only if both buyer and seller provided |
| `internal_analysis` | Internal sales analysis | Markdown | Always |

---

## Workflow & Usage Examples

### Basic Workflow: Buyer-Only Profile

```javascript
// 1. Start the job
const startResponse = await fetch('http://localhost:8000/api/profiles/start', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    buyer_name: "Satya Nadella",
    buyer_company: "Microsoft",
    buyer_job_profile: "CEO",
    prompt_type: "anthropic"
  })
});

const { job_id } = await startResponse.json();

// 2. Poll for status
const pollInterval = setInterval(async () => {
  const statusResponse = await fetch(
    `http://localhost:8000/api/profiles/status/${job_id}`
  );
  const statusData = await statusResponse.json();

  // Update UI with progress
  updateProgressBar(statusData.progress);

  // Check if completed
  if (statusData.status === 'completed') {
    clearInterval(pollInterval);
    displayResults(statusData.sections);
  } else if (statusData.status === 'error') {
    clearInterval(pollInterval);
    showErrors(statusData.errors);
  }
}, 5000); // Poll every 5 seconds

// 3. Optional: Summarize results
async function getSummary() {
  const summaryResponse = await fetch(
    `http://localhost:8000/api/profiles/summarize/${job_id}`,
    { method: 'POST' }
  );
  const summaryData = await summaryResponse.json();
  displaySummary(summaryData.sections);
}
```

### Full Workflow: Buyer + Seller Analysis

```javascript
// 1. Start comprehensive analysis
const startResponse = await fetch('http://localhost:8000/api/profiles/start', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    buyer_name: "Satya Nadella",
    buyer_company: "Microsoft",
    buyer_job_profile: "CEO",
    seller_name: "Marc Benioff",
    seller_company: "Salesforce",
    target_products: "CRM and Cloud Solutions",
    prompt_type: "anthropic"
  })
});

const { job_id } = await startResponse.json();

// 2. Smart polling with progress tracking
async function smartPoll(jobId, onProgress, onComplete, onError) {
  const poll = async () => {
    try {
      const response = await fetch(
        `http://localhost:8000/api/profiles/status/${jobId}`
      );
      const data = await response.json();

      // Calculate overall progress percentage
      const progressItems = Object.values(data.progress);
      const completed = progressItems.filter(s => s === 'completed').length;
      const total = progressItems.length;
      const percentage = Math.round((completed / total) * 100);

      onProgress(percentage, data);

      if (data.status === 'completed') {
        onComplete(data);
      } else if (data.status === 'error') {
        onError(data);
      } else {
        setTimeout(poll, 5000);
      }
    } catch (error) {
      onError({ errors: [error.message] });
    }
  };

  poll();
}

// 3. Use the smart polling
smartPoll(
  job_id,
  (percentage, data) => {
    console.log(`Progress: ${percentage}%`);
    // Update UI progress bar
  },
  (data) => {
    console.log('Job completed!');
    // Display all sections
    displaySection('Buyer Profile', data.sections.buyer_profile.content);
    displaySection('Seller Profile', data.sections.seller_profile.content);
    displaySection('Company Mapping', data.sections.company_mapping.content);
    displaySection('Strategy', data.sections.strategy.content);
  },
  (data) => {
    console.error('Job failed:', data.errors);
    // Show errors to user
  }
);
```

### React Example with State Management

```jsx
import { useState, useEffect } from 'react';

function ProfileGenerator() {
  const [jobId, setJobId] = useState(null);
  const [status, setStatus] = useState(null);
  const [progress, setProgress] = useState(0);
  const [sections, setSections] = useState({});
  const [errors, setErrors] = useState([]);

  // Start job
  const startAnalysis = async (formData) => {
    const response = await fetch('http://localhost:8000/api/profiles/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        buyer_name: formData.buyerName,
        buyer_company: formData.buyerCompany,
        buyer_job_profile: formData.buyerJobProfile,
        seller_name: formData.sellerName,
        seller_company: formData.sellerCompany,
        target_products: formData.targetProducts,
        prompt_type: "anthropic"
      })
    });

    const data = await response.json();
    setJobId(data.job_id);
  };

  // Poll for status
  useEffect(() => {
    if (!jobId) return;

    const pollStatus = async () => {
      const response = await fetch(
        `http://localhost:8000/api/profiles/status/${jobId}`
      );
      const data = await response.json();

      setStatus(data.status);
      setSections(data.sections);
      setErrors(data.errors);

      // Calculate progress
      const progressItems = Object.values(data.progress);
      const completed = progressItems.filter(s =>
        s === 'completed' || s === 'skipped'
      ).length;
      setProgress(Math.round((completed / progressItems.length) * 100));
    };

    const interval = setInterval(pollStatus, 5000);

    if (status === 'completed' || status === 'error') {
      clearInterval(interval);
    }

    return () => clearInterval(interval);
  }, [jobId, status]);

  // Summarize
  const summarize = async () => {
    const response = await fetch(
      `http://localhost:8000/api/profiles/summarize/${jobId}`,
      { method: 'POST' }
    );
    const data = await response.json();
    setSections(data.sections);
  };

  return (
    <div>
      {/* Your UI components */}
      <button onClick={() => startAnalysis(formData)}>
        Start Analysis
      </button>

      {jobId && (
        <>
          <ProgressBar value={progress} />
          <p>Status: {status}</p>

          {status === 'completed' && (
            <>
              <SectionDisplay sections={sections} />
              <button onClick={summarize}>Get Summary</button>
            </>
          )}

          {errors.length > 0 && (
            <ErrorDisplay errors={errors} />
          )}
        </>
      )}
    </div>
  );
}
```

---

## Error Handling

### HTTP Status Codes

| Code | Meaning | When It Happens |
|------|---------|----------------|
| `200` | Success | Request processed successfully |
| `400` | Bad Request | Invalid input or job not in correct state |
| `404` | Not Found | Job ID doesn't exist |
| `422` | Validation Error | Request body doesn't match schema |
| `500` | Server Error | Unexpected server error |

### Common Error Scenarios

#### 1. Invalid Job ID

**Request:**
```
GET /api/profiles/status/invalid-uuid-here
```

**Response (404):**
```json
{
  "detail": "Job not found"
}
```

#### 2. Validation Error - Missing Required Fields

**Request:**
```json
POST /api/profiles/start
{
  "buyer_name": "John Doe"
  // Missing buyer_company and prompt_type
}
```

**Response (422):**
```json
{
  "detail": [
    {
      "loc": ["body", "buyer_company"],
      "msg": "field required",
      "type": "value_error.missing"
    },
    {
      "loc": ["body", "prompt_type"],
      "msg": "field required",
      "type": "value_error.missing"
    }
  ]
}
```

#### 3. Summarize Before Completion

**Request:**
```
POST /api/profiles/summarize/{job_id}
// Job is still running
```

**Response (400):**
```json
{
  "detail": "Job is not completed yet"
}
```

#### 4. Partial Failures (Graceful Degradation)

The API continues processing even if some steps fail. Check the `errors` array:

```json
{
  "status": "completed",
  "errors": [
    "Buyer Tavily search: Rate limit exceeded",
    "Seller company queries: Timeout error"
  ],
  "sections": {
    "buyer_profile": {
      "status": "completed",
      "content": "# Customer Profile - Limited Data Available..."
    }
  }
}
```

**Frontend Handling:**
```javascript
if (data.errors.length > 0) {
  // Show warning to user
  showWarning(`Analysis completed with ${data.errors.length} warnings`);
  // Still display available results
  displayPartialResults(data.sections);
} else {
  // Full success
  displayResults(data.sections);
}
```

---

## Job Lifecycle

### State Diagram

```
START
  │
  ├─> POST /start
  │     │
  │     └─> Returns job_id, status: "running"
  │
  ├─> Poll GET /status/{job_id}
  │     │
  │     ├─> status: "running" (keep polling)
  │     │     ├─> Progress updates
  │     │     └─> Partial section completions
  │     │
  │     ├─> status: "completed" (stop polling)
  │     │     └─> All sections available
  │     │
  │     └─> status: "error" (stop polling)
  │           └─> Check errors array
  │
  └─> Optional: POST /summarize/{job_id}
        │
        └─> Returns condensed summaries
```

### Typical Processing Times

| Operation | Typical Duration | Factors |
|-----------|-----------------|---------|
| Buyer profile only | 2-5 minutes | Number of LinkedIn posts found |
| Full analysis (buyer + seller) | 5-15 minutes | Both profiles + company research + strategy |
| Summarization | 1-3 minutes | Depends on content length |

### Progress Tracking Stages

The job goes through these stages in order:

1. **LinkedIn Search & Scraping** (30-40% of time)
   - `buyer_tavily_search`
   - `buyer_posts_scraping`
   - `seller_tavily_search` (if applicable)
   - `seller_posts_scraping` (if applicable)

2. **Company Research** (20-30% of time)
   - `buyer_company_queries`
   - `seller_company_queries` (if applicable)

3. **AI Analysis & Generation** (30-50% of time)
   - Profile generation (happens during scraping)
   - `company_mapping_generation`
   - `company_mapping_manus_generation`
   - `strategy_generation`
   - `internal_analysis_generation`

---

## Best Practices for Frontend Integration

### 1. Always Store the Job ID
```javascript
// Store in component state, Redux, or localStorage
localStorage.setItem('currentJobId', job_id);
```

### 2. Implement Smart Polling
```javascript
// Start with 5 seconds, can increase to 10s after 2 minutes
let pollInterval = 5000;
let attempts = 0;

const poll = () => {
  attempts++;
  if (attempts > 24) { // After 2 minutes (24 * 5s)
    pollInterval = 10000; // Increase to 10 seconds
  }
  // ... polling logic
  setTimeout(poll, pollInterval);
};
```

### 3. Handle Network Errors
```javascript
try {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  const data = await response.json();
} catch (error) {
  // Show user-friendly error message
  showError('Network error. Please check your connection.');
  // Optionally retry
}
```

### 4. Display Partial Results
```javascript
// Show completed sections even while job is running
Object.entries(sections).forEach(([key, section]) => {
  if (section.status === 'completed') {
    displaySection(key, section.content);
  }
});
```

### 5. Provide User Feedback
```javascript
// Map progress statuses to user-friendly messages
const statusMessages = {
  'buyer_tavily_search': 'Searching LinkedIn posts...',
  'buyer_posts_scraping': 'Analyzing LinkedIn activity...',
  'buyer_company_queries': 'Researching company information...',
  'strategy_generation': 'Generating sales strategy...'
};
```

### 6. Content is Markdown
All section content is returned as Markdown. You'll need a Markdown renderer:

```javascript
// Using react-markdown
import ReactMarkdown from 'react-markdown';

<ReactMarkdown>{section.content}</ReactMarkdown>
```

---

## Testing Endpoints

### Using cURL

```bash
# Start a job
JOB_ID=$(curl -X POST "http://localhost:8000/api/profiles/start" \
  -H "Content-Type: application/json" \
  -d '{
    "buyer_name": "Test User",
    "buyer_company": "Test Corp",
    "prompt_type": "anthropic"
  }' | jq -r '.job_id')

echo "Job ID: $JOB_ID"

# Check status
curl "http://localhost:8000/api/profiles/status/$JOB_ID"

# Summarize (after completion)
curl -X POST "http://localhost:8000/api/profiles/summarize/$JOB_ID"
```

### Using Postman

1. **Start Job**
   - Method: POST
   - URL: `http://localhost:8000/api/profiles/start`
   - Body (JSON):
     ```json
     {
       "buyer_name": "Satya Nadella",
       "buyer_company": "Microsoft",
       "prompt_type": "anthropic"
     }
     ```

2. **Check Status**
   - Method: GET
   - URL: `http://localhost:8000/api/profiles/status/{job_id}`

3. **Summarize**
   - Method: POST
   - URL: `http://localhost:8000/api/profiles/summarize/{job_id}`

---


