import os
import asyncio
import requests
from typing import List
from dotenv import load_dotenv

# Import AI clients
from tavily import TavilyClient
from brightdata import bdclient
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI

from core.kyc_prompts import (
    get_summarization_prompt,
    get_manus_unified_all_sections_prompt
)

from core.kyc_database import save_profile_to_db
# Load environment variables
load_dotenv()
tavily_api_key = os.getenv("TAVILY_API_KEY")
brightdata_api_key = os.getenv("BRIGHTDATA_API_KEY")
anthropic_api_key = os.getenv("ANTHROPIC_API_KEY")
openai_api_key = os.getenv("OPENAI_API_KEY")
manus_api_key = os.getenv("MANUS_API_KEY")

# Validate API keys are loaded
if not brightdata_api_key:
    print("WARNING: BRIGHTDATA_API_KEY not found in environment variables")
if not tavily_api_key:
    print("WARNING: TAVILY_API_KEY not found in environment variables")
if not anthropic_api_key:
    print("WARNING: ANTHROPIC_API_KEY not found in environment variables")
if not openai_api_key:
    print("WARNING: OPENAI_API_KEY not found in environment variables")
if not manus_api_key:
    print("WARNING: MANUS_API_KEY not found in environment variables")


# ============= Helper Functions =============
def get_llm_model(model_type: str, max_tokens: int = 5000):
    """Get the appropriate LLM model based on model_type selection"""
    if model_type == "openai":
        return ChatOpenAI(
            model="gpt-4o",
            api_key=openai_api_key,
            max_tokens=max_tokens
        )
    else:  # default to anthropic
        return ChatAnthropic(
            model="claude-sonnet-4-5-20250929",
            api_key=anthropic_api_key,
            max_tokens=max_tokens
        )


# ============= Tavily Search Functions =============
async def search_linkedin_posts(person_name: str, company_name: str) -> List[str]:
    """Search for person's LinkedIn post URLs using Tavily"""
    try:
        client = TavilyClient(tavily_api_key)
        response = client.search(
            query=f"I want urls of posts made by {person_name}(works at {company_name}) on Linkedin. Make sure that the post was made by him",
            search_depth="advanced",
            max_results=10,
            start_date="2025-09-01",
        )
        results = response.get('results', [])
        post_urls = []
        for result in results:
            if 'posts/' in result.get('url', ''):
                post_urls.append(result['url'])
        return post_urls
    except Exception as e:
        raise Exception(f"Tavily posts search failed: {str(e)}")


# ============= BrightData Functions =============
async def scrape_linkedin_posts(post_urls: List[str]) -> List[dict]:
    """Scrape LinkedIn posts using BrightData"""
    try:
        if not post_urls:
            print("No post URLs provided, returning empty list")
            return []

        print(f"Starting to scrape {len(post_urls)} LinkedIn posts...")

        # Run blocking BrightData call in thread pool to avoid blocking event loop
        def _scrape():
            if not brightdata_api_key:
                raise Exception("BrightData API key not configured")
            print(f"Calling BrightData API with {len(post_urls)} URLs...")
            client = bdclient(api_token=brightdata_api_key)
            return client.scrape_linkedin.posts(post_urls)

        results = await asyncio.to_thread(_scrape)
        print(f"BrightData API call completed, response type: {type(results)}")

        # Check if results is valid
        if not results:
            print("BrightData returned no results")
            return []

        # Check if results is a list
        if not isinstance(results, list):
            print(f"BrightData returned unexpected type: {type(results)}")
            print(f"Full response: {results}")
            if isinstance(results, dict):
                print(f"Dict keys: {list(results.keys())}")
                for key, value in results.items():
                    print(f"  {key}: {type(value).__name__} = {repr(value)[:500]}")
            raise Exception(f"Unexpected response format from BrightData: {type(results).__name__}")

        print(f"BrightData scraping completed, processing {len(results)} results...")

        scraped_posts = []
        for i, result in enumerate(results):
            # Skip if result is not a dictionary
            if not isinstance(result, dict):
                print(f"Warning: Result {i} is not a dict (type: {type(result)}), skipping: {result}")
                continue

            post_data = {
                "url": result.get('url', ''),
                "title": result.get('title', ''),
                "headline": result.get('headline', ''),
                "post_text": result.get('post_text', ''),
                "date_posted": result.get('date_posted', '')
            }
            scraped_posts.append(post_data)

        print(f"Successfully scraped {len(scraped_posts)} posts out of {len(results)} results")
        return scraped_posts
    except Exception as e:
        print(f"Error scraping posts: {str(e)}")
        raise Exception(f"LinkedIn posts scraping failed: {str(e)}")


async def summarize_content(content: str, section_name: str, model_type: str) -> str:
    """Summarize a section's content to max 800 words"""
    try:
        print(f"Summarizing {section_name} using {model_type}...")

        def _summarize():
            model = get_llm_model(model_type, max_tokens=2000)
            prompt = get_summarization_prompt(content, section_name)
            response = model.invoke(prompt)
            return response.content

        # Run in thread pool to avoid blocking event loop
        summary = await asyncio.to_thread(_summarize)
        print(f"{section_name} summarized successfully")
        return summary
    except Exception as e:
        print(f"Error summarizing {section_name}: {str(e)}")
        raise Exception(f"Summarization failed for {section_name}: {str(e)}")


# ============= Manus API Functions =============
async def create_manus_task(prompt: str) -> str:
    """Create a task on Manus API and return task_id"""
    url = "https://api.manus.ai/v1/tasks"
    headers = {
        "API_KEY": manus_api_key,
        "Content-Type": "application/json"
    }
    payload = {
        "prompt": prompt,
        "agentProfile": "manus-1.5-lite",
        "taskMode": "agent"
    }

    def _create_task():
        response = requests.post(url, headers=headers, json=payload)
        response.raise_for_status()
        return response.json().get("task_id")

    task_id = await asyncio.to_thread(_create_task)
    return task_id


async def poll_manus_task(task_id: str, max_attempts: int = 60, poll_interval: int = 25) -> str:
    """Poll Manus API until task is completed and return the result"""
    url = f"https://api.manus.ai/v1/tasks/{task_id}"
    headers = {
        "API_KEY": manus_api_key
    }

    def _poll():
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        return response.json()

    for attempt in range(max_attempts):
        print(f"[Manus] Polling task {task_id}, attempt {attempt + 1}/{max_attempts}...")
        data = await asyncio.to_thread(_poll)

        if data.get("status") == "completed":
            print(f"[Manus] Task {task_id} completed!")
            # Extract text and file URL from output
            try:
                final_text = None
                final_file_url = None
                final_file_name = None

                # Iterate through output messages
                for message in data.get('output', []):
                    if message.get('role') == 'assistant':
                        # Iterate through content blocks
                        for block in message.get('content', []):
                            if block.get('type') == 'output_text':
                                final_text = block.get('text')
                            elif block.get('type') == 'output_file':
                                final_file_url = block.get('fileUrl')
                                final_file_name = block.get('fileName')

                # Format the result with file link at the bottom
                if final_text:
                    result = final_text

                    if final_file_url and final_file_name:
                        # Try to fetch the markdown file content
                        try:
                            print(f"[Manus] Fetching file content from: {final_file_url}")
                            file_response = requests.get(final_file_url, timeout=30)
                            file_response.raise_for_status()

                            # Get the markdown content
                            file_content = file_response.text

                            # Replace analysis text with file content, keep download link
                            result = file_content
                            result += f"\n\n---\n\n**Download Report:** [{final_file_name}]({final_file_url})"
                            print(f"[Manus] Successfully fetched and using file content: {final_file_name}")

                        except Exception as file_error:
                            # Fallback: use analysis text + download link
                            print(f"[Manus] Error fetching file content: {file_error}, using analysis text as fallback")
                            result += f"\n\n---\n\n**Download Report:** [{final_file_name}]({final_file_url})"
                    else:
                        print(f"[Manus] Extracted text only (no file)")

                    return result
                else:
                    print(f"[Manus] No text found in output")
                    return str(data.get('output', 'No output available'))

            except Exception as e:
                print(f"[Manus] Error extracting result: {e}")
                return str(data.get('output', 'No output available'))

        print(f"[Manus] Task still in progress, waiting {poll_interval} seconds...")
        await asyncio.sleep(poll_interval)

    raise Exception(f"Manus task {task_id} did not complete within {max_attempts * poll_interval} seconds")


# ============= COMPREHENSIVE MANUS GENERATION FUNCTIONS (New Unified Structure) =============

async def generate_all_sections_unified_manus(
    buyer_name: str,
    buyer_company: str,
    buyer_job_profile: str,
    seller_name: str,
    seller_company: str,
    seller_job_profile: str,
    model_type: str,
    buyer_linkedin_url: str = None,
    seller_linkedin_url: str = None,
    buyer_linkedin_posts: str = None,
    seller_linkedin_posts: str = None,
    seller_brochure: str = None,
    target_products: str = None
) -> dict:
    """
    Generate ALL 3 sections in a single Manus call (OPTIMIZED)

    Returns:
        dict with keys: 'buyer_snapshot', 'comprehensive_report', 'keywords'
    """
    print("[Manus] Generating ALL 3 sections in unified call...")

    try:
        # Try Manus first with unified prompt
        prompt = get_manus_unified_all_sections_prompt(
            buyer_name,
            buyer_company,
            buyer_job_profile,
            seller_name,
            seller_company,
            seller_job_profile,
            buyer_linkedin_url,
            seller_linkedin_url,
            buyer_linkedin_posts,
            seller_linkedin_posts,
            seller_brochure,
            target_products
        )

        print("[Manus] Creating unified task for all 3 sections...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Unified task created with ID: {task_id}")

        result = await poll_manus_task(task_id)
        print("[Manus] All sections generated successfully, parsing response...")

        # Parse the response to extract all 3 sections using markers
        buyer_snapshot = ""
        comprehensive_report = ""
        keywords = ""

        # Extract buyer snapshot
        snapshot_start = result.find("===BUYER_SNAPSHOT_START===")
        snapshot_end = result.find("===BUYER_SNAPSHOT_END===")
        if snapshot_start != -1 and snapshot_end != -1:
            buyer_snapshot = result[snapshot_start + len("===BUYER_SNAPSHOT_START==="):snapshot_end].strip()
            print(f"[Manus] Extracted buyer snapshot ({len(buyer_snapshot)} chars)")

        # Extract comprehensive report
        report_start = result.find("===COMPREHENSIVE_REPORT_START===")
        report_end = result.find("===COMPREHENSIVE_REPORT_END===")
        if report_start != -1 and report_end != -1:
            comprehensive_report = result[report_start + len("===COMPREHENSIVE_REPORT_START==="):report_end].strip()
            print(f"[Manus] Extracted comprehensive report ({len(comprehensive_report)} chars)")

        # Extract keywords
        keywords_start = result.find("===KEYWORDS_START===")
        keywords_end = result.find("===KEYWORDS_END===")
        if keywords_start != -1 and keywords_end != -1:
            keywords = result[keywords_start + len("===KEYWORDS_START==="):keywords_end].strip()
            print(f"[Manus] Extracted keywords ({len(keywords)} chars)")

        # Validate all sections were extracted
        if not buyer_snapshot or not comprehensive_report or not keywords:
            raise Exception(f"Failed to parse all sections. Snapshot: {bool(buyer_snapshot)}, Report: {bool(comprehensive_report)}, Keywords: {bool(keywords)}")

        print("[Manus] ✓ All 3 sections parsed successfully")
        return {
            "buyer_snapshot": buyer_snapshot,
            "comprehensive_report": comprehensive_report,
            "keywords": keywords
        }

    except Exception as manus_error:
        # Fallback to LLM - generate all 3 sections separately
        print(f"[Manus] Unified generation failed: {str(manus_error)}, falling back to LLM for all sections...")

        try:
            print("[LLM Fallback] Generating all 3 sections separately...")

            # Generate buyer snapshot
            snapshot_prompt = f"""Create a brief buyer snapshot (MAXIMUM 100 words) for:

Name: {buyer_name}
Company: {buyer_company}
Role: {buyer_job_profile}

Include:
1. Buyer psychology (core traits, decision-making style)
2. Top 3 buying triggers
3. Best approach (one sentence)

Format as plain text paragraph, no markdown. Under 100 words.

Example: "[Name] is a [personality] leader focused on [priority]. Top triggers: (1) [trigger], (2) [trigger], (3) [trigger]. Best approach: [recommendation]."
"""

            # Generate comprehensive report
            report_prompt = f"""
You are an elite B2B sales strategist. Create a comprehensive sales intelligence report for this buyer-seller relationship.

# BUYER:
- Name: {buyer_name}
- Company: {buyer_company}
- Role: {buyer_job_profile}
{f"- LinkedIn: {buyer_linkedin_url}" if buyer_linkedin_url else ""}

# SELLER:
- Name: {seller_name}
- Company: {seller_company}
- Role: {seller_job_profile}
{f"- LinkedIn: {seller_linkedin_url}" if seller_linkedin_url else ""}

{"# LINKEDIN POSTS:" + buyer_linkedin_posts if buyer_linkedin_posts else ""}
{"# SELLER BROCHURE:" + seller_brochure if seller_brochure else ""}

Create a comprehensive report with these chapters:
1. Detailed Buyer Profile & Persona
2. Seller Analysis
3. Company Mapping & Strategic Alignment
4. Competitive Landscape
5. Customer Challenges & Pain Points
6. Objection Handling Strategies
7. Deal-Closing Strategy

Use markdown formatting with clear headers (##, ###). Be detailed and actionable.
"""

            # Generate keywords
            keywords_prompt = f"""Extract 5-6 strategic keywords for this sales opportunity:

BUYER: {buyer_name}, {buyer_job_profile} at {buyer_company}
SELLER: {seller_name}, {seller_job_profile} at {seller_company}

Keywords should represent:
- Key buyer pain points/priorities
- Critical success factors
- Strategic themes/opportunities
- Competitive differentiators
- Core value propositions

Return ONLY keywords as comma-separated list. No explanations. Maximum 6 keywords.

Example: "Digital Transformation, Cost Optimization, AI Adoption, Legacy Modernization, Scalability"
"""

            def _generate_all():
                model = get_llm_model(model_type, max_tokens=8000)

                # Generate all 3 in sequence
                snapshot_response = model.invoke(snapshot_prompt)
                report_response = model.invoke(report_prompt)
                keywords_response = model.invoke(keywords_prompt)

                return {
                    "buyer_snapshot": snapshot_response.content,
                    "comprehensive_report": report_response.content,
                    "keywords": keywords_response.content
                }

            result_dict = await asyncio.to_thread(_generate_all)
            print("[LLM Fallback] All 3 sections generated successfully")
            return result_dict

        except Exception as llm_error:
            print(f"[LLM Fallback] All sections generation also failed: {str(llm_error)}")
            raise Exception(f"Both Manus and LLM failed for unified generation: Manus={str(manus_error)}, LLM={str(llm_error)}")


# V2: Main Processing Pipeline (NEW UNIFIED STRUCTURE)
async def process_profile_v2(job_id: str, request, jobs: dict):
    """
    V2 Main processing pipeline - NEW UNIFIED STRUCTURE

    Generates 3 sections using Manus AI:
    1. buyer_snapshot - Brief executive summary (100 words max)
    2. comprehensive_report - Detailed sales intelligence report (all chapters)
    3. keywords - 5-6 strategic keywords

    Data sources: LinkedIn posts only (no Perplexity research)
    """

    job = jobs[job_id]

    try:
        print(f"\n{'='*80}\nStarting V2 Unified Profile Generation: {job_id}\n{'='*80}\n")

        # Initialize 3 sections in job structure (NEW UNIFIED STRUCTURE)
        job["sections"] = {
            "buyer_snapshot": {"status": "pending", "content": "", "name": request.buyer_name},
            "comprehensive_report": {"status": "pending", "content": ""},
            "keywords": {"status": "pending", "content": ""}
        }

        # Initialize progress tracking (simplified for 3-section structure)
        job["progress"] = {
            "buyer_linkedin_search": "pending",
            "seller_linkedin_search": "pending",
            "buyer_linkedin_scraping": "pending",
            "seller_linkedin_scraping": "pending",
            "buyer_snapshot_generation": "pending",
            "comprehensive_report_generation": "pending",
            "keywords_generation": "pending"
        }

        job["data"] = {
            "buyer_post_urls": [],
            "seller_post_urls": [],
            "buyer_scraped_posts": [],
            "seller_scraped_posts": []
        }

        # ===== PHASE 1: DATA COLLECTION (LinkedIn Posts Only) =====
        print("\n--- PHASE 1: LINKEDIN DATA COLLECTION ---\n")

        # 1.1: Buyer LinkedIn Posts Search
        print("Step 1.1: Searching buyer LinkedIn posts...")
        job["progress"]["buyer_linkedin_search"] = "running"
        try:
            buyer_post_urls = await search_linkedin_posts(request.buyer_name, request.buyer_company)
            job["data"]["buyer_post_urls"] = buyer_post_urls
            job["progress"]["buyer_linkedin_search"] = "completed"
            print(f"✓ Found {len(buyer_post_urls)} buyer LinkedIn posts")
        except Exception as e:
            print(f"✗ Buyer LinkedIn search failed: {str(e)}")
            job["progress"]["buyer_linkedin_search"] = "error"
            job["errors"].append(f"Buyer LinkedIn search: {str(e)}")

        # 1.2: Seller LinkedIn Posts Search
        print("\nStep 1.2: Searching seller LinkedIn posts...")
        job["progress"]["seller_linkedin_search"] = "running"
        try:
            seller_post_urls = await search_linkedin_posts(request.seller_name, request.seller_company)
            job["data"]["seller_post_urls"] = seller_post_urls
            job["progress"]["seller_linkedin_search"] = "completed"
            print(f"✓ Found {len(seller_post_urls)} seller LinkedIn posts")
        except Exception as e:
            print(f"✗ Seller LinkedIn search failed: {str(e)}")
            job["progress"]["seller_linkedin_search"] = "error"
            job["errors"].append(f"Seller LinkedIn search: {str(e)}")

        # 1.3: Buyer LinkedIn Posts Scraping
        print("\nStep 1.3: Scraping buyer LinkedIn posts...")
        job["progress"]["buyer_linkedin_scraping"] = "running"
        try:
            buyer_scraped_posts = await scrape_linkedin_posts(job["data"]["buyer_post_urls"])
            job["data"]["buyer_scraped_posts"] = buyer_scraped_posts
            job["progress"]["buyer_linkedin_scraping"] = "completed"
            print(f"✓ Scraped {len(buyer_scraped_posts)} buyer posts")
        except Exception as e:
            print(f"✗ Buyer post scraping failed: {str(e)}")
            job["progress"]["buyer_linkedin_scraping"] = "error"
            job["errors"].append(f"Buyer post scraping: {str(e)}")

        # 1.4: Seller LinkedIn Posts Scraping
        print("\nStep 1.4: Scraping seller LinkedIn posts...")
        job["progress"]["seller_linkedin_scraping"] = "running"
        try:
            seller_scraped_posts = await scrape_linkedin_posts(job["data"]["seller_post_urls"])
            job["data"]["seller_scraped_posts"] = seller_scraped_posts
            job["progress"]["seller_linkedin_scraping"] = "completed"
            print(f"✓ Scraped {len(seller_scraped_posts)} seller posts")
        except Exception as e:
            print(f"✗ Seller post scraping failed: {str(e)}")
            job["progress"]["seller_linkedin_scraping"] = "error"
            job["errors"].append(f"Seller post scraping: {str(e)}")



        # ===== PHASE 2: GENERATE 3 SECTIONS USING MANUS AI =====
        print("\n--- PHASE 2: MANUS AI REPORT GENERATION ---\n")

        # Prepare LinkedIn posts data
        buyer_linkedin_posts_str = str(job["data"]["buyer_scraped_posts"]) if job["data"]["buyer_scraped_posts"] else None
        seller_linkedin_posts_str = str(job["data"]["seller_scraped_posts"]) if job["data"]["seller_scraped_posts"] else None

        # 2.1: Generate ALL 3 SECTIONS in single unified Manus call (OPTIMIZED)
        print("Step 2.1: Generating ALL sections in unified call (Manus AI)...")
        print("This may take several minutes as Manus conducts extensive research...")

        # Mark all sections as running
        job["sections"]["buyer_snapshot"]["status"] = "running"
        job["sections"]["comprehensive_report"]["status"] = "running"
        job["sections"]["keywords"]["status"] = "running"
        job["progress"]["unified_generation"] = "running"

        try:
            # Single unified call for all 3 sections
            all_sections = await generate_all_sections_unified_manus(
                request.buyer_name,
                request.buyer_company,
                request.buyer_job_profile,
                request.seller_name,
                request.seller_company,
                request.seller_job_profile,
                request.prompt_type,
                request.buyer_linkedin_url,
                request.seller_linkedin_url,
                buyer_linkedin_posts_str,
                seller_linkedin_posts_str,
                request.seller_brochure,
                request.seller_target_solution
            )

            # Update all sections with results
            job["sections"]["buyer_snapshot"]["content"] = all_sections["buyer_snapshot"]
            job["sections"]["buyer_snapshot"]["status"] = "completed"
            print("✓ Buyer snapshot extracted")

            job["sections"]["comprehensive_report"]["content"] = all_sections["comprehensive_report"]
            job["sections"]["comprehensive_report"]["status"] = "completed"
            print("✓ Comprehensive report extracted")

            job["sections"]["keywords"]["content"] = all_sections["keywords"]
            job["sections"]["keywords"]["status"] = "completed"
            print("✓ Keywords extracted")

            job["progress"]["unified_generation"] = "completed"
            print("\n✓✓✓ All 3 sections generated successfully in single call! ✓✓✓")

        except Exception as e:
            print(f"✗ Unified generation failed: {str(e)}")
            # Mark all sections as error
            job["sections"]["buyer_snapshot"]["status"] = "error"
            job["sections"]["comprehensive_report"]["status"] = "error"
            job["sections"]["keywords"]["status"] = "error"
            job["progress"]["unified_generation"] = "error"
            job["errors"].append(f"Unified generation: {str(e)}")

        # Mark job as completed
        job["status"] = "completed"
        print(f"\n{'='*80}\n✓✓✓ Job {job_id} completed successfully! ✓✓✓\n{'='*80}\n")

        # Auto-save to Supabase
        try:
            user_id = job.get("user_id")
            if user_id:
                print(f"\n--- Saving profile to database for user {user_id} ---")
                saved_record = await save_profile_to_db(
                    user_id=user_id,
                    job_id=job_id,
                    sections=job["sections"]
                )
                print(f"✓ Profile saved to database! Record ID: {saved_record.get('id')}")
                job["database_record_id"] = saved_record.get('id')
            else:
                print("⚠ Warning: No user_id found in job, skipping database save")
        except Exception as db_error:
            print(f"✗ Failed to save to database: {str(db_error)}")
            job["errors"].append(f"Database save failed: {str(db_error)}")
            # Don't fail the entire job if database save fails

    except Exception as e:
        print(f"Job {job_id} failed with error: {str(e)}")
