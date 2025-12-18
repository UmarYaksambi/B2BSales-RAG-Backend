
# V2 API Documentation

## Overview

The **V2 API** is an enhanced version of the profile generation API with significantly more output sections, richer input parameters, and deeper analysis capabilities. V2 maintains full backward compatibility with V1

### Key Differences: V1 vs V2

| Feature | V1 | V2 |
|---------|----|----|
| **Output Sections** | 6 sections | **12 sections** |
| **Persona Generation** | LinkedIn posts only | **Web research + LinkedIn** |
| **LinkedIn Analysis** | Embedded in persona | **Integrated within persona profile** |
| **Seller Knowledge** | Company research only | **Brochure + research merged** |
| **New Sections** | - | ⭐ Competitor Analysis<br>⭐ Customer Challenges<br>⭐ Objection Handling<br>⭐ Seller Help (Company/Solution)<br>⭐ Use Cases |
| **Input Fields** | 7 fields | **17 fields** (10 new optional fields) |
| **Processing** | Parallel phases | **Sequential with granular progress** |
| **Progress Tracking** | 10 indicators | **20 granular indicators** |

---

## V2 Endpoints

All V2 endpoints are prefixed with `/api/profiles/v2`

### 1. Start V2 Profile Generation

**Endpoint:** `POST /api/profiles/v2/start`

**Description:** Initiates a new V2 profile generation job with enhanced analysis and additional sections.

#### Request Body

```json
{
  "seller_name": "string (required)",
  "seller_company": "string (required)",
  "seller_linkedin_url": "string (optional)",
  "seller_website": "string (optional)",
  "seller_job_profile": "string (optional)",
  "seller_target_solution": "string (optional)",
  "seller_brochure": "string (optional)",

  "buyer_name": "string (required)",
  "buyer_company": "string (required)",
  "buyer_linkedin_url": "string (optional)",
  "buyer_website": "string (optional)",
  "buyer_industry": "string (optional)",
  "buyer_job_profile": "string (optional)",
  "buyer_interest": "string (optional)",

  "prompt_type": "string (required: 'anthropic' or 'openai')"
}
```

#### Field Descriptions

**Seller Fields:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `seller_name` | string | ✅ Yes | Full name of the seller/salesperson |
| `seller_company` | string | ✅ Yes | Company name where seller works |
| `seller_linkedin_url` | string | ❌ No | LinkedIn profile URL (used to enhance persona research) |
| `seller_website` | string | ❌ No | Company website URL (used to enhance company research) |
| `seller_job_profile` | string | ❌ No | Job title/role of the seller |
| `seller_target_solution` | string | ❌ No | Specific product/solution to focus strategy on |
| `seller_brochure` | string | ❌ No | Product brochure, value proposition, or marketing copy (plain text) |

**Buyer Fields:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `buyer_name` | string | ✅ Yes | Full name of the buyer/customer |
| `buyer_company` | string | ✅ Yes | Company name where buyer works |
| `buyer_linkedin_url` | string | ❌ No | LinkedIn profile URL (used to enhance persona research) |
| `buyer_website` | string | ❌ No | Company website URL (used to enhance company research) |
| `buyer_industry` | string | ❌ No | Industry vertical (e.g., "SaaS", "Healthcare", "Finance") |
| `buyer_job_profile` | string | ❌ No | Job title/role of the buyer |
| `buyer_interest` | string | ❌ No | Specific areas of interest or pain points |

**Model Selection:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `prompt_type` | string | ✅ Yes | AI model: `"anthropic"` (Claude Sonnet 4.5) or `"openai"` (GPT-4o) |

#### Example Request - Full V2 Request

```bash
curl -X POST "http://localhost:8000/api/profiles/v2/start" \
  -H "Content-Type: application/json" \
  -d '{
    "seller_name": "Marc Benioff",
    "seller_company": "Salesforce",
    "seller_linkedin_url": "https://linkedin.com/in/benioff",
    "seller_website": "https://salesforce.com",
    "seller_job_profile": "CEO",
    "seller_target_solution": "Sales Cloud and Einstein AI",
    "seller_brochure": "Salesforce Sales Cloud is the #1 CRM platform...",

    "buyer_name": "Satya Nadella",
    "buyer_company": "Microsoft",
    "buyer_linkedin_url": "https://linkedin.com/in/satyanadella",
    "buyer_website": "https://microsoft.com",
    "buyer_industry": "Technology",
    "buyer_job_profile": "CEO",
    "buyer_interest": "AI and cloud infrastructure",

    "prompt_type": "anthropic"
  }'
```

```javascript
// JavaScript/React Example
const startV2Job = async () => {
  const response = await fetch('http://localhost:8000/api/profiles/v2/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      seller_name: "Marc Benioff",
      seller_company: "Salesforce",
      seller_target_solution: "Sales Cloud and Einstein AI",
      seller_brochure: "Detailed product information...",

      buyer_name: "Satya Nadella",
      buyer_company: "Microsoft",
      buyer_industry: "Technology",
      buyer_job_profile: "CEO",

      prompt_type: "anthropic"
    })
  });

  const { job_id } = await response.json();
  return job_id;
};
```

#### Response (200 OK)

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "running"
}
```

---

### 2. Check V2 Job Status

**Endpoint:** `GET /api/profiles/v2/status/{job_id}`

**Description:** Retrieves the current status and results of a V2 profile generation job.

#### Response Structure

```json
{
  "job_id": "string",
  "status": "running|completed|error",
  "progress": {
    "buyer_person_research": "pending|running|completed|error",
    "seller_person_research": "pending|running|completed|error",
    "buyer_linkedin_search": "pending|running|completed|error",
    "seller_linkedin_search": "pending|running|completed|error",
    "buyer_linkedin_scraping": "pending|running|completed|error",
    "seller_linkedin_scraping": "pending|running|completed|error",
    "buyer_company_research": "pending|running|completed|error",
    "seller_company_research": "pending|running|completed|error",
    "buyer_persona_generation": "pending|running|completed|error (includes LinkedIn insights)",
    "seller_persona_generation": "pending|running|completed|error (includes LinkedIn insights)",
    "seller_knowledge_base_generation": "pending|running|completed|error",
    "company_mapping_generation": "pending|running|completed|error",
    "company_mapping_manus_generation": "pending|running|completed|error",
    "competitor_analysis_generation": "pending|running|completed|error",
    "customer_challenges_generation": "pending|running|completed|error",
    "objection_handling_generation": "pending|running|completed|error",
    "seller_help_company_generation": "pending|running|completed|error",
    "seller_help_solution_generation": "pending|running|completed|error",
    "seller_use_cases_generation": "pending|running|completed|error",
    "strategy_generation": "pending|running|completed|error"
  },
  "sections": {
    "buyer_persona": {
      "status": "completed",
      "content": "# BUYER PERSONA PROFILE\n\n## Professional Overview...\n## 7. LINKEDIN INSIGHTS...",
      "name": "Satya Nadella"
    },
    "seller_persona": {
      "status": "completed",
      "content": "# SELLER PERSONA PROFILE...\n## 7. LINKEDIN INSIGHTS...",
      "name": "Marc Benioff"
    },
    "seller_knowledge_base": {
      "status": "completed",
      "content": "# SELLER KNOWLEDGE BASE..."
    },
    "company_mapping": {
      "status": "completed",
      "content": "# COMPANY MAPPING ANALYSIS...",
      "buyer_company": "Microsoft",
      "seller_company": "Salesforce"
    },
    "company_mapping_manus": {
      "status": "completed",
      "content": "# COMPANY MAPPING (MANUS AI)...",
      "buyer_company": "Microsoft",
      "seller_company": "Salesforce"
    },
    "competitor_analysis": {
      "status": "completed",
      "content": "# COMPETITIVE ANALYSIS..."
    },
    "customer_challenges": {
      "status": "completed",
      "content": "# CUSTOMER CHALLENGES ANALYSIS..."
    },
    "objection_handling": {
      "status": "completed",
      "content": "# OBJECTION HANDLING PLAYBOOK..."
    },
    "seller_help_company_level": {
      "status": "completed",
      "content": "# HOW SELLER HELPS BUYER - COMPANY LEVEL..."
    },
    "seller_help_solution_level": {
      "status": "completed",
      "content": "# HOW SELLER HELPS BUYER - SOLUTION LEVEL..."
    },
    "seller_use_cases": {
      "status": "completed",
      "content": "# SELLER USE CASES FOR THIS BUYER..."
    },
    "strategy": {
      "status": "completed",
      "content": "# DEAL-CLOSING STRATEGY..."
    }
  },
  "errors": []
}
```

#### V2 Section Descriptions

| Section | Description |
|---------|-------------|
| **buyer_persona** | Comprehensive psychological and professional profile based on web research + **integrated LinkedIn insights** (including dedicated LinkedIn section) |
| **seller_persona** | Comprehensive seller profile based on web research + **integrated LinkedIn insights** (including dedicated LinkedIn section) |
| **seller_knowledge_base** | ⭐ **NEW**: Unified knowledge base merging seller brochure + Perplexity research |
| **company_mapping** | Strategic alignment analysis between companies (LLM-based) |
| **company_mapping_manus** | Strategic alignment analysis (Manus AI-based with online research) |
| **competitor_analysis** | ⭐ **NEW**: Competitive landscape from buyer & seller perspectives |
| **customer_challenges** | ⭐ **NEW**: Organizational and role-specific pain points |
| **objection_handling** | ⭐ **NEW**: Comprehensive objection frameworks and responses |
| **seller_help_company_level** | ⭐ **NEW**: How seller helps buyer at strategic/organizational level |
| **seller_help_solution_level** | ⭐ **NEW**: Tactical product-to-problem solution mapping |
| **seller_use_cases** | ⭐ **NEW**: Scenario-based demonstrations of seller solutions |
| **strategy** | Deal-closing strategy and sales playbook |

#### Example Status Check (JavaScript)

```javascript
const checkV2Status = async (jobId) => {
  const response = await fetch(`http://localhost:8000/api/profiles/v2/status/${jobId}`);
  const data = await response.json();

  console.log('Job Status:', data.status);
  console.log('Progress:', data.progress);

  // Check if specific sections are ready
  if (data.sections.buyer_persona?.status === 'completed') {
    console.log('Buyer persona ready!');
  }

  if (data.sections.competitor_analysis?.status === 'completed') {
    console.log('Competitor analysis ready!');
  }

  return data;
};
```

---

### 3. Summarize V2 Job

**Endpoint:** `POST /api/profiles/v2/summarize/{job_id}`

**Description:** Condenses all completed V2 sections to approximately 400 words each. Useful for generating executive summaries.

#### Response (200 OK)

```json
{
  "job_id": "string",
  "status": "summarized",
  "sections": {
    "buyer_persona": {
      "status": "completed",
      "content": "Condensed 400-word summary (includes LinkedIn insights)..."
    },
    "seller_persona": {
      "status": "completed",
      "content": "Condensed 400-word summary (includes LinkedIn insights)..."
    },
    "seller_knowledge_base": { "..." },
    "company_mapping": { "..." },
    "competitor_analysis": { "..." },
    "customer_challenges": { "..." },
    "objection_handling": { "..." },
    "seller_help_company_level": { "..." },
    "seller_help_solution_level": { "..." },
    "seller_use_cases": { "..." },
    "strategy": { "..." }
  }
}
```

---

## V2 Processing Pipeline

The V2 API processes jobs in **3 sequential phases** with granular progress tracking:

### Phase 1: Data Collection (8 Steps)

1. **buyer_person_research** - Perplexity web research (5 queries about buyer)
2. **seller_person_research** - Perplexity web research (5 queries about seller)
3. **buyer_linkedin_search** - Tavily search for buyer's LinkedIn posts
4. **seller_linkedin_search** - Tavily search for seller's LinkedIn posts
5. **buyer_linkedin_scraping** - BrightData scraping of buyer posts
6. **seller_linkedin_scraping** - BrightData scraping of seller posts
7. **buyer_company_research** - Perplexity company research (5 queries)
8. **seller_company_research** - Perplexity company research (3 queries)

### Phase 2: Base Section Generation (5 Steps)

9. **buyer_persona_generation** - Generate comprehensive buyer persona from web data + integrated LinkedIn insights
10. **seller_persona_generation** - Generate comprehensive seller persona from web data + integrated LinkedIn insights
11. **seller_knowledge_base_generation** - Merge seller brochure + research into unified KB
12. **company_mapping_generation** - Generate strategic company alignment (LLM)
13. **company_mapping_manus_generation** - Generate strategic company alignment (Manus AI)

### Phase 3: Advanced Section Generation (7 Steps)

14. **competitor_analysis_generation** - Analyze competitive landscapes
15. **customer_challenges_generation** - Identify organizational and role-specific challenges
16. **seller_help_company_generation** - Map seller capabilities to buyer strategic goals
17. **seller_help_solution_generation** - Map specific solutions to specific problems
18. **seller_use_cases_generation** - Create relevant use case scenarios
19. **strategy_generation** - Generate deal-closing strategy (Manus with LLM fallback)
20. **objection_handling_generation** - Generate objection handling frameworks

**Total Processing Time:** Approximately 15-25 minutes (sequential execution)
**Total Steps:** 20 (8 data collection + 5 base sections + 7 advanced sections)

---

## V2 vs V1 Migration Guide

### Migration Checklist

If migrating from V1 to V2:

1. **Update API Endpoint URLs:**
   - `/api/profiles/start` → `/api/profiles/v2/start`
   - `/api/profiles/status/{id}` → `/api/profiles/v2/status/{id}`
   - `/api/profiles/summarize/{id}` → `/api/profiles/v2/summarize/{id}`

2. **Update Request Body:**
   - Add new optional fields (seller_linkedin_url, seller_brochure, buyer_industry, etc.)
   - Rename `target_products` → `seller_target_solution`

3. **Update Progress Tracking:**
   - Handle 20 progress indicators instead of 10
   - Update UI to show sequential phases

4. **Update Section Handling:**
   - Handle 12 sections instead of 6
   - Rename section keys:
     - `buyer_profile` → `buyer_persona` (now includes integrated LinkedIn insights)
     - `seller_profile` → `seller_persona` (now includes integrated LinkedIn insights)
   - Add handlers for new sections:
     - `seller_knowledge_base`
     - `competitor_analysis`
     - `customer_challenges`
     - `objection_handling`
     - `seller_help_company_level`
     - `seller_help_solution_level`
     - `seller_use_cases`
   - **Note:** `buyer_linkedin_insights` and `seller_linkedin_insights` are now integrated within persona sections

5. **Adjust Polling Intervals:**
   - V1: Poll every 5-10 seconds
   - V2: Poll every 10-15 seconds (longer processing time)

---

## V2 React Integration Example

```javascript
import { useState, useEffect } from 'react';

function V2ProfileGenerator() {
  const [jobId, setJobId] = useState(null);
  const [status, setStatus] = useState(null);
  const [sections, setSections] = useState({});
  const [progress, setProgress] = useState({});

  // Start V2 job
  const startJob = async (formData) => {
    const response = await fetch('http://localhost:8000/api/profiles/v2/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        seller_name: formData.sellerName,
        seller_company: formData.sellerCompany,
        seller_brochure: formData.sellerBrochure,
        seller_target_solution: formData.targetSolution,

        buyer_name: formData.buyerName,
        buyer_company: formData.buyerCompany,
        buyer_industry: formData.buyerIndustry,
        buyer_job_profile: formData.buyerJobProfile,

        prompt_type: 'anthropic'
      })
    });

    const { job_id } = await response.json();
    setJobId(job_id);
  };

  // Poll for status
  useEffect(() => {
    if (!jobId) return;

    const interval = setInterval(async () => {
      const response = await fetch(`http://localhost:8000/api/profiles/v2/status/${jobId}`);
      const data = await response.json();

      setStatus(data.status);
      setProgress(data.progress);
      setSections(data.sections);

      if (data.status === 'completed' || data.status === 'error') {
        clearInterval(interval);
      }
    }, 10000); // Poll every 10 seconds

    return () => clearInterval(interval);
  }, [jobId]);

  // Calculate overall progress percentage
  const calculateProgress = () => {
    const total = Object.keys(progress).length;
    const completed = Object.values(progress).filter(s => s === 'completed').length;
    return Math.round((completed / total) * 100);
  };

  // Render progress phases
  const renderPhases = () => {
    const phases = {
      'Phase 1: Data Collection': [
        'buyer_person_research', 'seller_person_research',
        'buyer_linkedin_search', 'seller_linkedin_search',
        'buyer_linkedin_scraping', 'seller_linkedin_scraping',
        'buyer_company_research', 'seller_company_research'
      ],
      'Phase 2: Base Sections': [
        'buyer_persona_generation', 'seller_persona_generation',
        'seller_knowledge_base_generation', 'company_mapping_generation',
        'company_mapping_manus_generation'
      ],
      'Phase 3: Advanced Sections': [
        'competitor_analysis_generation', 'customer_challenges_generation',
        'seller_help_company_generation', 'seller_help_solution_generation',
        'seller_use_cases_generation', 'strategy_generation',
        'objection_handling_generation'
      ]
    };

    return Object.entries(phases).map(([phase, steps]) => (
      <div key={phase} className="phase">
        <h3>{phase}</h3>
        {steps.map(step => (
          <div key={step} className={`step ${progress[step]}`}>
            {step.replace(/_/g, ' ')}: {progress[step]}
          </div>
        ))}
      </div>
    ));
  };

  // Render completed sections
  const renderSections = () => {
    const sectionTitles = {
      buyer_persona: '👤 Buyer Persona (with LinkedIn Insights)',
      seller_persona: '👤 Seller Persona (with LinkedIn Insights)',
      seller_knowledge_base: '📚 Seller Knowledge Base',
      company_mapping: '🏢 Company Mapping',
      competitor_analysis: '⚔️ Competitor Analysis',
      customer_challenges: '🎯 Customer Challenges',
      objection_handling: '🛡️ Objection Handling',
      seller_help_company_level: '🤝 Seller Help (Company Level)',
      seller_help_solution_level: '💡 Seller Help (Solution Level)',
      seller_use_cases: '📋 Use Cases',
      strategy: '🎯 Deal Strategy'
    };

    return Object.entries(sections).map(([key, section]) => (
      section.status === 'completed' && (
        <div key={key} className="section">
          <h2>{sectionTitles[key]}</h2>
          <ReactMarkdown>{section.content}</ReactMarkdown>
        </div>
      )
    ));
  };

  return (
    <div className="v2-profile-generator">
      <h1>V2 Profile Generator</h1>

      {!jobId && (
        <ProfileForm onSubmit={startJob} />
      )}

      {jobId && status !== 'completed' && (
        <div className="progress">
          <h2>Progress: {calculateProgress()}%</h2>
          {renderPhases()}
        </div>
      )}

      {status === 'completed' && (
        <div className="results">
          <h2>✅ Analysis Complete!</h2>
          {renderSections()}
        </div>
      )}
    </div>
  );
}
```

---

## V2 Best Practices

### 1. Provide Rich Context
The more information you provide, the better the analysis:
```javascript
{
  seller_brochure: `
    Our AI-powered CRM helps sales teams close 40% more deals.
    Key features: predictive analytics, automated workflows, Einstein AI.
    Pricing: $150/user/month for Enterprise tier.
    ROI: Average 3.2x in first year.
  `,
  buyer_interest: "Looking to improve sales forecasting accuracy and reduce manual data entry",
  buyer_industry: "Financial Services"
}
```

### 2. Use Sequential Progress for UX
Display phases clearly to help users understand the process:
```javascript
const phaseDescriptions = {
  1: "Gathering data about buyer and seller...",
  2: "Analyzing personas and companies...",
  3: "Generating strategic insights..."
};
```

### 3. Handle Long Processing Times
V2 takes 15-25 minutes. Implement:
- Email notifications when complete
- Background processing indicators
- Save-for-later functionality

### 4. Leverage New Sections
Different users care about different sections:
- **Sales Reps:** buyer_persona (with LinkedIn insights), objection_handling, strategy, seller_use_cases
- **Sales Managers:** customer_challenges, competitor_analysis, seller_persona (with LinkedIn insights)
- **Executives:** company_mapping, seller_help_company_level


---

## V2 Error Handling

V2 jobs continue processing even if individual sections fail:

```javascript
const handleV2Status = (data) => {
  // Check for partial completion
  const completedSections = Object.values(data.sections)
    .filter(s => s.status === 'completed').length;

  const failedSections = Object.values(data.sections)
    .filter(s => s.status === 'error').length;

  if (data.status === 'completed' && failedSections > 0) {
    console.warn(`Job completed with ${failedSections} failed sections`);
    console.log('Errors:', data.errors);
  }

  // Show completed sections even if some failed
  return completedSections;
};
```

---

## V2 Testing Examples

### cURL Examples

```bash
# Start V2 job with full parameters
curl -X POST "http://localhost:8000/api/profiles/v2/start" \
  -H "Content-Type: application/json" \
  -d '{
    "seller_name": "Sarah Chen",
    "seller_company": "Acme Corp",
    "seller_brochure": "Acme provides enterprise AI solutions...",
    "seller_target_solution": "AI-Powered Analytics Platform",
    "buyer_name": "John Smith",
    "buyer_company": "TechCo",
    "buyer_industry": "SaaS",
    "buyer_job_profile": "VP of Sales",
    "prompt_type": "anthropic"
  }'

# Check V2 status
curl "http://localhost:8000/api/profiles/v2/status/{job_id}"

# Summarize V2 results
curl -X POST "http://localhost:8000/api/profiles/v2/summarize/{job_id}"
```

### Postman Collection (V2)

Import this collection to test V2 endpoints:

```json
{
  "info": { "name": "KYC API V2", "schema": "..." },
  "item": [
    {
      "name": "Start V2 Job",
      "request": {
        "method": "POST",
        "url": "{{base_url}}/api/profiles/v2/start",
        "body": {
          "mode": "raw",
          "raw": "{\n  \"seller_name\": \"Test Seller\",\n  \"seller_company\": \"Test Corp\",\n  \"buyer_name\": \"Test Buyer\",\n  \"buyer_company\": \"Buyer Inc\",\n  \"prompt_type\": \"anthropic\"\n}"
        }
      }
    },
    {
      "name": "Check V2 Status",
      "request": {
        "method": "GET",
        "url": "{{base_url}}/api/profiles/v2/status/{{job_id}}"
      }
    }
  ]
}
```

---

---


