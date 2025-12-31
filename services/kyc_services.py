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
from langchain_perplexity import ChatPerplexity

from core.kyc_prompts import (
    get_posts_insights_prompt,
    get_strategy_prompt,
    get_company_mapping_prompt,
    get_internal_analysis_prompt,
    get_summarization_prompt,
    get_manus_company_mapping_prompt,
    get_manus_strategy_prompt,
    MOCK_INTERNAL_DATA,
    # V2 prompts
    get_persona_profile_v2_prompt,
    get_linkedin_insights_v2_prompt,
    get_seller_knowledge_base_v2_prompt,
    get_competitor_analysis_v2_prompt,
    get_customer_challenges_v2_prompt,
    get_objection_handling_v2_prompt,
    get_seller_help_company_v2_prompt,
    get_seller_help_solution_v2_prompt,
    get_seller_use_cases_v2_prompt,
    # Manus V2 prompts
    get_manus_persona_v2_prompt,
    get_manus_competitor_analysis_v2_prompt,
    get_manus_customer_challenges_v2_prompt,
    get_manus_objection_handling_v2_prompt,
    # Comprehensive Manus prompts (New unified structure)
    get_manus_comprehensive_report_prompt,
    get_manus_buyer_snapshot_prompt,
    get_manus_keywords_prompt,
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


# ============= LLM Functions =============
async def generate_posts_insights(posts_data: List[dict], model_type: str, buyer_job_profile: str = None) -> str:
    """Generate posts insights using selected LLM model"""
    try:
        print(f"Generating posts insights for {len(posts_data)} posts using {model_type}...")

        # Handle case where no posts were found
        if not posts_data or len(posts_data) == 0:
            print("No posts data available, generating profile with limited information")
            return """# Customer Profile - Limited Data Available

Unfortunately, no LinkedIn posts were found or scraped for this person. This significantly limits the depth of analysis possible.

## Recommendations:
1. Verify the person's LinkedIn profile is public and active
2. Check if the person's name and company information are correct
3. Try searching for the person manually on LinkedIn
4. Consider alternative data sources for customer insights

## Next Steps:
Without LinkedIn posts data, we recommend:
- Reaching out to colleagues who may have interacted with this person
- Reviewing any previous meeting notes or correspondence
- Using company research and industry analysis to inform your approach
- Conducting preliminary discovery calls to understand their needs and communication style
"""

        def _generate():
            model = get_llm_model(model_type, max_tokens=5000)
            data_str = f"Posts Data:\n{posts_data}"
            prompt = get_posts_insights_prompt("detailed", data_str, buyer_job_profile)  # Pass job profile
            response = model.invoke(prompt)
            return response.content

        # Run in thread pool to avoid blocking event loop
        content = await asyncio.to_thread(_generate)
        print(f"Posts insights generated successfully")
        return content
    except Exception as e:
        print(f"Error generating posts insights: {str(e)}")
        raise Exception(f"Posts insights generation failed: {str(e)}")


async def generate_strategy(buyer_profile: str, seller_profile: str, model_type: str) -> str:
    """Generate deal-closing strategy using selected LLM model"""
    try:
        print(f"Generating deal-closing strategy using {model_type}...")

        def _generate():
            model = get_llm_model(model_type, max_tokens=6000)
            # Truncate profiles to 70% of content
            buyer_truncated = buyer_profile[:int(len(buyer_profile) * 0.7)]
            seller_truncated = seller_profile[:int(len(seller_profile) * 0.7)]

            prompt = get_strategy_prompt("detailed", buyer_truncated, seller_truncated)  # Always use detailed
            response = model.invoke(prompt)
            return response.content

        # Run in thread pool to avoid blocking event loop
        content = await asyncio.to_thread(_generate)
        print(f"Strategy generated successfully")
        return content
    except Exception as e:
        print(f"Error generating strategy: {str(e)}")
        raise Exception(f"Strategy generation failed: {str(e)}")


# ============= Perplexity Company Query Functions =============
async def query_company_information(company_name: str, company_type: str, website_url: str = None, industry: str = None) -> str:
    """Query company information using Perplexity API (V1 & V2 compatible)"""
    try:
        print(f"[{company_type}] Querying company information for {company_name}...")

        # Build context for queries
        context = company_name
        if website_url:
            context += f" (website: {website_url})"
        if industry:
            context += f" in the {industry} industry"

        # Define the queries
        if company_type == "buyer":
            if industry:
                queries = [
                    f'what are the industry trends in the {industry} market where {context} operates? I am particulary interested in challenges, opportunities and changes',
                    f"what is the financial health of {context} recently?",
                    f"what is the mission, values and goals of {context}?",
                    f"who are the competitors of {context}? Give me a complete competitive landscape in the {industry} industry.",
                    f"get me the recent company news about {context}."
                ]
            else:
                queries = [
                    f'what are the industry trends in the market of {context}? I am particulary interested in challenges, opportunities and changes',
                    f"what is the financial health of {context} recently?",
                    f"what is the mission, values and goals of {context}?",
                    f"who are the competitors of {context}? Give me a complete competitive landscape.",
                    f"get me the recent company news about {context}."
                ]
        else:  # seller
            queries = [
                f'what are the industry trends in the market of {context}? I am particulary interested in challenges, opportunities and changes',
                f"what are the products and services offered by {context} with features and roadmap?",
                f"give me case studies and success stories of {context}."
            ]

        def _query():
            model = ChatPerplexity(model="sonar-pro")
            results = []
            for i, query in enumerate(queries, 1):
                print(f"[{company_type}] Running query {i}/{len(queries)}...")
                try:
                    response = model.invoke(query)
                    results.append(f"Query {i}: {query}\n\nAnswer:\n{response.content}\n\n{'='*80}\n")
                except Exception as e:
                    print(f"[{company_type}] Query {i} failed: {str(e)}")
                    results.append(f"Query {i}: {query}\n\nAnswer:\n[Query failed: {str(e)}]\n\n{'='*80}\n")

            return "\n".join(results)

        # Run in thread pool to avoid blocking event loop
        combined_info = await asyncio.to_thread(_query)
        print(f"[{company_type}] Company information gathered successfully")
        return combined_info

    except Exception as e:
        print(f"[{company_type}] Error querying company information: {str(e)}")
        raise Exception(f"Company information query failed: {str(e)}")


async def generate_company_mapping(buyer_company_info: str, seller_company_info: str, model_type: str, buyer_job_profile: str = None) -> str:
    """Generate company mapping analysis using selected LLM model"""
    try:
        print(f"Generating company mapping analysis using {model_type}...")

        def _generate():
            model = get_llm_model(model_type, max_tokens=4000)
            prompt = get_company_mapping_prompt("detailed", buyer_company_info, seller_company_info, buyer_job_profile)  # Pass job profile
            response = model.invoke(prompt)
            return response.content

        # Run in thread pool to avoid blocking event loop
        content = await asyncio.to_thread(_generate)
        print(f"Company mapping generated successfully")
        return content
    except Exception as e:
        print(f"Error generating company mapping: {str(e)}")
        raise Exception(f"Company mapping generation failed: {str(e)}")


async def generate_internal_analysis(model_type: str) -> str:
    """Generate internal sales analysis using selected LLM model and mock internal data"""
    try:
        print(f"Generating internal sales analysis using {model_type}...")

        def _generate():
            model = get_llm_model(model_type, max_tokens=4000)
            prompt = get_internal_analysis_prompt("detailed", MOCK_INTERNAL_DATA)  # Always use detailed
            response = model.invoke(prompt)
            return response.content

        # Run in thread pool to avoid blocking event loop
        content = await asyncio.to_thread(_generate)
        print(f"Internal analysis generated successfully")
        return content
    except Exception as e:
        print(f"Error generating internal analysis: {str(e)}")
        raise Exception(f"Internal analysis generation failed: {str(e)}")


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


async def generate_company_mapping_manus(buyer_company: str, seller_company: str, buyer_job_profile: str = None) -> str:
    """Generate company mapping using Manus API"""
    try:
        print(f"[Manus] Starting company mapping for {buyer_company} and {seller_company}...")

        # Get the prompt with company names and job profile
        prompt = get_manus_company_mapping_prompt(buyer_company, seller_company, buyer_job_profile)

        # Create task
        print(f"[Manus] Creating task...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Task created with ID: {task_id}")

        # Poll for completion
        result = await poll_manus_task(task_id)
        print(f"[Manus] Company mapping completed successfully")
        return result

    except Exception as e:
        print(f"[Manus] Error generating company mapping: {str(e)}")
        raise Exception(f"Manus company mapping failed: {str(e)}")


async def generate_strategy_manus(buyer_profile: str, seller_profile: str, buyer_job_profile: str = None, target_products: str = None) -> str:
    """Generate deal-closing strategy using Manus API"""
    try:
        print(f"[Manus] Starting deal-closing strategy generation...")

        # Get the prompt with profiles and optional fields
        prompt = get_manus_strategy_prompt(buyer_profile, seller_profile, buyer_job_profile, target_products)

        # Create task
        print(f"[Manus] Creating strategy task...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Strategy task created with ID: {task_id}")

        # Poll for completion
        result = await poll_manus_task(task_id)
        print(f"[Manus] Strategy generation completed successfully")
        return result

    except Exception as e:
        print(f"[Manus] Error generating strategy: {str(e)}")
        raise Exception(f"Manus strategy generation failed: {str(e)}")


# ============= Background Job Processing =============
async def process_company_profile(job_id: str, company_name: str, company_type: str, prompt_type: str, jobs: dict):
    """Process a single company's profile (buyer or seller company)"""
    job = jobs[job_id]

    try:
        print(f"[{company_type}_company] Starting company profile processing for {company_name}")

        # Query company information
        job["progress"][f"{company_type}_company_queries"] = "running"
        try:
            print(f"[{company_type}_company] Querying company information...")
            company_info = await query_company_information(company_name, company_type)
            job["progress"][f"{company_type}_company_queries"] = "completed"
            job["data"][f"{company_type}_company_info"] = company_info
            print(f"[{company_type}_company] Company information gathered successfully")
        except Exception as e:
            print(f"[{company_type}_company] Error querying company information: {str(e)}")
            job["progress"][f"{company_type}_company_queries"] = "error"
            job["errors"].append(f"{company_type.capitalize()} company queries: {str(e)}")
            job["data"][f"{company_type}_company_info"] = ""

    except Exception as e:
        print(f"[{company_type}_company] Unexpected error: {str(e)}")
        job["errors"].append(f"{company_type.capitalize()} company processing error: {str(e)}")


async def process_person_profile(job_id: str, person_name: str, person_company: str, person_type: str, prompt_type: str, buyer_job_profile: str, jobs: dict):
    """Process a single person's profile (buyer or seller)"""
    job = jobs[job_id]

    try:
        print(f"[{person_type}] Starting profile processing for {person_name}")

        # Phase 1: Tavily search for posts
        job["progress"][f"{person_type}_tavily_search"] = "running"
        try:
            print(f"[{person_type}] Searching LinkedIn posts...")
            post_urls = await search_linkedin_posts(person_name, person_company)
            job["progress"][f"{person_type}_tavily_search"] = "completed"
            job["data"][f"{person_type}_post_urls"] = post_urls
            print(f"[{person_type}] Found {len(post_urls)} post URLs")
        except Exception as e:
            print(f"[{person_type}] Error in Tavily search: {str(e)}")
            job["progress"][f"{person_type}_tavily_search"] = "error"
            job["errors"].append(f"{person_type.capitalize()} Tavily search: {str(e)}")
            job["data"][f"{person_type}_post_urls"] = []
            post_urls = []

        # Phase 2: Scrape posts
        job["progress"][f"{person_type}_posts_scraping"] = "running"
        try:
            print(f"[{person_type}] Scraping posts...")
            scraped_posts = await scrape_linkedin_posts(post_urls)
            job["progress"][f"{person_type}_posts_scraping"] = "completed"
            job["data"][f"{person_type}_scraped_posts"] = scraped_posts
            print(f"[{person_type}] Scraped {len(scraped_posts)} posts")
        except Exception as e:
            print(f"[{person_type}] Error scraping posts: {str(e)}")
            job["progress"][f"{person_type}_posts_scraping"] = "error"
            job["errors"].append(f"{person_type.capitalize()} posts scraping: {str(e)}")
            job["data"][f"{person_type}_scraped_posts"] = []
            scraped_posts = []

        # Phase 3: Generate profile insights (pass buyer_job_profile only for buyer)
        job["sections"][f"{person_type}_profile"]["status"] = "running"
        try:
            print(f"[{person_type}] Generating profile insights...")
            # Only pass job profile for buyer
            job_profile_to_pass = buyer_job_profile if person_type == "buyer" else None
            profile_insights = await generate_posts_insights(scraped_posts, prompt_type, job_profile_to_pass)
            job["sections"][f"{person_type}_profile"]["content"] = profile_insights
            job["sections"][f"{person_type}_profile"]["status"] = "completed"
            print(f"[{person_type}] Profile completed!")
        except Exception as e:
            print(f"[{person_type}] Error generating profile: {str(e)}")
            job["sections"][f"{person_type}_profile"]["status"] = "error"
            job["errors"].append(f"{person_type.capitalize()} profile generation: {str(e)}")

    except Exception as e:
        print(f"[{person_type}] Unexpected error: {str(e)}")
        job["errors"].append(f"{person_type.capitalize()} processing error: {str(e)}")


async def process_manus_company_mapping(job_id: str, buyer_company: str, seller_company: str, buyer_job_profile: str, jobs: dict):
    """Process company mapping using Manus API"""
    job = jobs[job_id]

    try:
        print(f"[Manus] Starting company mapping for {buyer_company} and {seller_company}")
        job["sections"]["company_mapping_manus"]["status"] = "running"
        job["progress"]["company_mapping_manus_generation"] = "running"

        # Add timeout protection for Manus call
        try:
            manus_content = await asyncio.wait_for(
                generate_company_mapping_manus(buyer_company, seller_company, buyer_job_profile),
                timeout=600  # 10 minute timeout
            )
            job["sections"]["company_mapping_manus"]["content"] = manus_content
            job["sections"]["company_mapping_manus"]["status"] = "completed"
            job["progress"]["company_mapping_manus_generation"] = "completed"
            print(f"[Manus] Company mapping completed successfully!")
        except asyncio.TimeoutError:
            print(f"[Manus] Company mapping timed out after 10 minutes")
            job["sections"]["company_mapping_manus"]["status"] = "error"
            job["progress"]["company_mapping_manus_generation"] = "error"
            job["sections"]["company_mapping_manus"]["content"] = "Manus company mapping timed out. Please try again."
            job["errors"].append(f"Manus company mapping: Timeout after 10 minutes")

    except Exception as e:
        print(f"[Manus] Error in company mapping: {str(e)}")
        job["sections"]["company_mapping_manus"]["status"] = "error"
        job["progress"]["company_mapping_manus_generation"] = "error"
        job["sections"]["company_mapping_manus"]["content"] = f"Error generating Manus company mapping: {str(e)}"
        job["errors"].append(f"Manus company mapping: {str(e)}")


async def process_profile_job(job_id: str, request, jobs: dict):
    """Background task to process buyer/seller profiles and companies in parallel, then generate company mapping and strategy"""
    job = jobs[job_id]

    try:
        print(f"Starting job {job_id}")
        print(f"Processing buyer: {request.buyer_name} at {request.buyer_company}")

        # Phase 1: Process buyer/seller persons AND companies in parallel
        tasks = [
            process_person_profile(job_id, request.buyer_name, request.buyer_company, "buyer", request.prompt_type, request.buyer_job_profile, jobs),
            process_company_profile(job_id, request.buyer_company, "buyer", request.prompt_type, jobs),
        ]

        # Only process seller if provided
        if request.seller_name and request.seller_company:
            print(f"Processing seller: {request.seller_name} at {request.seller_company}")
            tasks.extend([
                process_person_profile(job_id, request.seller_name, request.seller_company, "seller", request.prompt_type, request.buyer_job_profile, jobs),
                process_company_profile(job_id, request.seller_company, "seller", request.prompt_type, jobs),
                # Manus company mapping runs in parallel - pass buyer_job_profile
                process_manus_company_mapping(job_id, request.buyer_company, request.seller_company, request.buyer_job_profile, jobs)
            ])
        else:
            print("Seller information not provided - skipping seller profile generation")
            # Mark seller tasks as skipped
            job["progress"]["seller_tavily_search"] = "skipped"
            job["progress"]["seller_posts_scraping"] = "skipped"
            job["progress"]["seller_company_queries"] = "skipped"
            job["progress"]["company_mapping_manus_generation"] = "skipped"
            job["sections"]["seller_profile"]["status"] = "skipped"
            job["sections"]["seller_profile"]["content"] = "Seller profile not requested"
            job["sections"]["company_mapping_manus"]["status"] = "skipped"
            job["sections"]["company_mapping_manus"]["content"] = "Manus company mapping requires seller company information."

        # Run all tasks in parallel
        await asyncio.gather(*tasks, return_exceptions=True)

        # Phase 2: Generate company mapping, strategy, and internal analysis (can run in parallel if data sources are ready)
        company_mapping_task = None
        strategy_task = None
        internal_analysis_task = None

        # Check company mapping prerequisites
        try:
            print("Checking if company data is ready for mapping...")
            buyer_company_info = job["data"].get("buyer_company_info", "")
            seller_company_info = job["data"].get("seller_company_info", "")

            buyer_company_status = job["progress"].get("buyer_company_queries", "pending")
            seller_company_status = job["progress"].get("seller_company_queries", "pending")

            buyer_company_completed = buyer_company_status == "completed"
            seller_company_completed = seller_company_status == "completed"

            print(f"Buyer company status: {buyer_company_status}, Seller company status: {seller_company_status}")

            # Always run company mapping, even if one or both company queries failed/errored
            if buyer_company_completed and seller_company_completed and buyer_company_info and seller_company_info:
                print("Both company profiles completed, preparing company mapping generation...")
                job["sections"]["company_mapping"]["status"] = "running"
                job["progress"]["company_mapping_generation"] = "running"

                async def generate_company_mapping_task():
                    try:
                        # Add timeout protection
                        mapping_content = await asyncio.wait_for(
                            generate_company_mapping(
                                buyer_company_info,
                                seller_company_info,
                                request.prompt_type,
                                request.buyer_job_profile
                            ),
                            timeout=300  # 5 minute timeout
                        )
                        job["sections"]["company_mapping"]["content"] = mapping_content
                        job["sections"]["company_mapping"]["status"] = "completed"
                        job["progress"]["company_mapping_generation"] = "completed"
                        print("Company mapping generation completed successfully!")
                    except asyncio.TimeoutError:
                        print(f"Company mapping generation timed out after 5 minutes")
                        job["sections"]["company_mapping"]["status"] = "error"
                        job["progress"]["company_mapping_generation"] = "error"
                        job["sections"]["company_mapping"]["content"] = "Company mapping generation timed out. Please try again."
                        job["errors"].append(f"Company mapping generation: Timeout after 5 minutes")
                    except Exception as e:
                        print(f"Error generating company mapping: {str(e)}")
                        job["sections"]["company_mapping"]["status"] = "error"
                        job["progress"]["company_mapping_generation"] = "error"
                        job["sections"]["company_mapping"]["content"] = f"Error: {str(e)}"
                        job["errors"].append(f"Company mapping generation: {str(e)}")

                company_mapping_task = generate_company_mapping_task()
            elif buyer_company_status in ["error", "pending", "skipped"] or seller_company_status in ["error", "pending", "skipped"]:
                # If company queries are still pending, failed, or skipped - skip company mapping
                print(f"Company queries not ready (buyer: {buyer_company_status}, seller: {seller_company_status}). Skipping company mapping.")
                job["sections"]["company_mapping"]["status"] = "skipped"
                job["progress"]["company_mapping_generation"] = "skipped"
                job["sections"]["company_mapping"]["content"] = f"Company mapping requires company research data. Buyer company status: {buyer_company_status}, Seller company status: {seller_company_status}."
                company_mapping_task = None  # Explicitly set to None so it's not added to phase2_tasks
            else:
                # If either company query completed but with partial data
                print("One or both company queries completed with partial data, generating company mapping...")
                job["sections"]["company_mapping"]["status"] = "running"
                job["progress"]["company_mapping_generation"] = "running"

                async def generate_company_mapping_partial_task():
                    try:
                        # Use whatever data we have, even if partial, with timeout protection
                        mapping_content = await asyncio.wait_for(
                            generate_company_mapping(
                                buyer_company_info or "[No buyer company data available]",
                                seller_company_info or "[No seller company data available]",
                                request.prompt_type,
                                request.buyer_job_profile
                            ),
                            timeout=300  # 5 minute timeout
                        )
                        job["sections"]["company_mapping"]["content"] = mapping_content
                        job["sections"]["company_mapping"]["status"] = "completed"
                        job["progress"]["company_mapping_generation"] = "completed"
                        print("Company mapping generation completed with partial data!")
                    except asyncio.TimeoutError:
                        print(f"Company mapping generation (partial) timed out after 5 minutes")
                        job["sections"]["company_mapping"]["status"] = "error"
                        job["progress"]["company_mapping_generation"] = "error"
                        job["sections"]["company_mapping"]["content"] = "Company mapping generation timed out. Please try again."
                        job["errors"].append(f"Company mapping generation (partial data): Timeout after 5 minutes")
                    except Exception as e:
                        print(f"Error generating company mapping with partial data: {str(e)}")
                        job["sections"]["company_mapping"]["status"] = "error"
                        job["progress"]["company_mapping_generation"] = "error"
                        job["sections"]["company_mapping"]["content"] = f"Error: {str(e)}"
                        job["errors"].append(f"Company mapping generation (partial data): {str(e)}")

                company_mapping_task = generate_company_mapping_partial_task()

        except Exception as e:
            print(f"Unexpected error in company mapping phase: {str(e)}")
            if "company_mapping" in job["sections"]:
                job["sections"]["company_mapping"]["status"] = "error"
            if "company_mapping_generation" in job["progress"]:
                job["progress"]["company_mapping_generation"] = "error"
            job["errors"].append(f"Company mapping phase error: {str(e)}")

        # Check strategy prerequisites
        try:
            # Only generate strategy if seller profile was requested and both profiles completed
            if not request.seller_name or not request.seller_company:
                print("Seller profile not requested, skipping strategy generation")
                job["sections"]["strategy"]["status"] = "skipped"
                job["progress"]["strategy_generation"] = "skipped"
                job["sections"]["strategy"]["content"] = "Deal strategy requires seller profile information. Seller profile was not provided for this analysis."
            else:
                print("Checking if both profiles completed...")
                buyer_profile_content = job["sections"]["buyer_profile"].get("content", "")
                seller_profile_content = job["sections"]["seller_profile"].get("content", "")

                buyer_completed = job["sections"]["buyer_profile"]["status"] == "completed"
                seller_completed = job["sections"]["seller_profile"]["status"] == "completed"

                print(f"Buyer completed: {buyer_completed}, Seller completed: {seller_completed}")

                if buyer_completed and seller_completed and buyer_profile_content and seller_profile_content:
                    print("Both profiles completed successfully, preparing strategy generation...")
                    job["sections"]["strategy"]["status"] = "running"
                    job["progress"]["strategy_generation"] = "running"

                    async def generate_strategy_task():
                        try:
                            # Try Manus first (primary)
                            print("[Strategy] Using Manus as primary strategy generator...")
                            try:
                                strategy_content = await generate_strategy_manus(
                                    buyer_profile_content,
                                    seller_profile_content,
                                    request.buyer_job_profile,
                                    request.target_products
                                )
                                print("[Strategy] Manus strategy generation successful!")
                            except Exception as manus_error:
                                # Fallback to LLM if Manus fails
                                print(f"[Strategy] Manus failed: {str(manus_error)}, falling back to LLM...")
                                job["errors"].append(f"Manus strategy failed (using LLM fallback): {str(manus_error)}")
                                strategy_content = await generate_strategy(
                                    buyer_profile_content,
                                    seller_profile_content,
                                    request.prompt_type
                                )
                                print("[Strategy] LLM fallback strategy generation successful!")

                            job["sections"]["strategy"]["content"] = strategy_content
                            job["sections"]["strategy"]["status"] = "completed"
                            job["progress"]["strategy_generation"] = "completed"
                            print("Strategy generation completed successfully!")
                        except Exception as e:
                            print(f"Error generating strategy: {str(e)}")
                            job["sections"]["strategy"]["status"] = "error"
                            job["progress"]["strategy_generation"] = "error"
                            job["errors"].append(f"Strategy generation: {str(e)}")

                    strategy_task = generate_strategy_task()
                else:
                    # If either profile failed, mark strategy as error
                    print("One or both profiles failed, skipping strategy generation")
                    job["sections"]["strategy"]["status"] = "error"
                    job["progress"]["strategy_generation"] = "error"
                    job["errors"].append("Strategy generation skipped: One or both profiles failed to complete")
        except Exception as e:
            # Catch any errors in strategy generation phase
            print(f"Unexpected error in strategy phase: {str(e)}")
            if "strategy" in job["sections"]:
                job["sections"]["strategy"]["status"] = "error"
            if "strategy_generation" in job["progress"]:
                job["progress"]["strategy_generation"] = "error"
            job["errors"].append(f"Strategy phase error: {str(e)}")

        # Check internal analysis prerequisites (always runs - uses mock data)
        try:
            print("Preparing internal analysis generation...")
            job["sections"]["internal_analysis"]["status"] = "running"
            job["progress"]["internal_analysis_generation"] = "running"

            async def generate_internal_analysis_task():
                try:
                    internal_analysis_content = await generate_internal_analysis(request.prompt_type)
                    job["sections"]["internal_analysis"]["content"] = internal_analysis_content
                    job["sections"]["internal_analysis"]["status"] = "completed"
                    job["progress"]["internal_analysis_generation"] = "completed"
                    print("Internal analysis generation completed successfully!")
                except Exception as e:
                    print(f"Error generating internal analysis: {str(e)}")
                    job["sections"]["internal_analysis"]["status"] = "error"
                    job["progress"]["internal_analysis_generation"] = "error"
                    job["errors"].append(f"Internal analysis generation: {str(e)}")

            internal_analysis_task = generate_internal_analysis_task()
        except Exception as e:
            # Catch any errors in internal analysis generation phase
            print(f"Unexpected error in internal analysis phase: {str(e)}")
            if "internal_analysis" in job["sections"]:
                job["sections"]["internal_analysis"]["status"] = "error"
            if "internal_analysis_generation" in job["progress"]:
                job["progress"]["internal_analysis_generation"] = "error"
            job["errors"].append(f"Internal analysis phase error: {str(e)}")

        # Run company mapping, strategy, and internal analysis generation in parallel if ready
        phase2_tasks = []
        if company_mapping_task:
            phase2_tasks.append(company_mapping_task)
        if strategy_task:
            phase2_tasks.append(strategy_task)
        if internal_analysis_task:
            phase2_tasks.append(internal_analysis_task)

        if phase2_tasks:
            print(f"Running {len(phase2_tasks)} generation tasks in parallel...")
            await asyncio.gather(*phase2_tasks, return_exceptions=True)

        # Mark job as completed
        job["status"] = "completed"
        print(f"Job {job_id} completed successfully")

    except Exception as e:
        print(f"Job {job_id} failed with error: {str(e)}")
        job["status"] = "error"
        job["errors"].append(f"Unexpected error: {str(e)}")


# ============= V2 API FUNCTIONS =============

# V2: Person Research Functions using Perplexity
async def query_person_information(person_name: str, company_name: str = None, linkedin_url: str = None, website_url: str = None) -> str:
    """Query Perplexity for comprehensive information about a person (V2)"""
    print(f"Querying person information for {person_name}...")

    # Build context for queries
    context = f"{person_name}"
    if company_name:
        context += f" at {company_name}"
    if linkedin_url:
        context += f" (LinkedIn: {linkedin_url})"
    if website_url:
        context += f" (Company website: {website_url})"

    # Define queries to get comprehensive person information
    queries = [
        f"What is {context}'s professional background, career history, and current role?",
        f"What are {context}'s areas of expertise, skills, and specializations?",
        f"What are {context}'s recent achievements, projects, thought leadership, and public contributions?",
        f"What is {context}'s professional reputation, leadership style, and decision-making approach?",
        f"What are the key responsibilities and challenges someone in {context}'s position typically faces?"
    ]

    # Run queries in thread pool to avoid blocking event loop
    def _query():
        model = ChatPerplexity(
            model="sonar-pro",
            temperature=0
        )
        results = []
        for query in queries:
            print(f"Running query: {query}")
            response = model.invoke(query)
            results.append(f"Query: {query}\n\nResponse: {response.content}\n\n{'='*80}\n")
        return "\n".join(results)

    try:
        result = await asyncio.to_thread(_query)
        print(f"Person information query completed for {person_name}")
        return result
    except Exception as e:
        print(f"Error querying person information: {str(e)}")
        raise


# V2: Generate Persona Profile using Perplexity data + LinkedIn posts
async def generate_persona_profile_v2(person_web_data: str, model_type: str, linkedin_url: str = None, job_profile: str = None, linkedin_posts_data: str = None) -> str:
    """Generate V2 persona profile using web research data and LinkedIn posts"""
    print("Generating V2 persona profile with LinkedIn insights...")

    prompt = get_persona_profile_v2_prompt(person_web_data, linkedin_url, job_profile, linkedin_posts_data)

    # Run LLM generation in thread pool
    def _generate():
        model = get_llm_model(model_type, max_tokens=5000)  # Increased token limit for LinkedIn data
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 persona profile with LinkedIn insights generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 persona profile: {str(e)}")
        raise


# V2: Generate LinkedIn Insights (separate from persona)
async def generate_linkedin_insights_v2(posts_data: str, model_type: str, job_profile: str = None) -> str:
    """Generate V2 LinkedIn insights as separate section"""
    print("Generating V2 LinkedIn insights...")

    prompt = get_linkedin_insights_v2_prompt(posts_data, job_profile)

    def _generate():
        model = get_llm_model(model_type, max_tokens=3000)
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 LinkedIn insights generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 LinkedIn insights: {str(e)}")
        raise


# V2: Generate Competitor Analysis
async def generate_competitor_analysis_v2(buyer_company_info: str, seller_company_info: str, model_type: str) -> str:
    """Generate V2 competitor analysis section"""
    print("Generating V2 competitor analysis...")

    prompt = get_competitor_analysis_v2_prompt(buyer_company_info, seller_company_info)

    def _generate():
        model = get_llm_model(model_type, max_tokens=3500)
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 competitor analysis generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 competitor analysis: {str(e)}")
        raise


# V2: Generate Customer Challenges
async def generate_customer_challenges_v2(buyer_company_info: str, buyer_persona: str, model_type: str, buyer_interest: str = None) -> str:
    """Generate V2 customer challenges section"""
    print("Generating V2 customer challenges...")

    prompt = get_customer_challenges_v2_prompt(buyer_company_info, buyer_persona, buyer_interest)

    def _generate():
        model = get_llm_model(model_type, max_tokens=3500)
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 customer challenges generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 customer challenges: {str(e)}")
        raise


# V2: Generate Objection Handling
async def generate_objection_handling_v2(buyer_persona: str, seller_knowledge_base: str, strategy_context: str, model_type: str) -> str:
    """Generate V2 objection handling section"""
    print("Generating V2 objection handling...")

    prompt = get_objection_handling_v2_prompt(buyer_persona, seller_knowledge_base, strategy_context)

    def _generate():
        model = get_llm_model(model_type, max_tokens=4000)
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 objection handling generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 objection handling: {str(e)}")
        raise


# ============= MANUS V2 GENERATION FUNCTIONS (with LLM fallback) =============

async def generate_persona_profile_v2_manus(
    person_name: str,
    company_name: str,
    person_web_data: str,
    model_type: str,
    linkedin_url: str = None,
    job_profile: str = None,
    linkedin_posts_data: str = None
) -> str:
    """Generate V2 persona profile using Manus AI with LLM fallback"""
    print(f"[Manus] Generating persona profile for {person_name}...")

    try:
        # Try Manus first
        prompt = get_manus_persona_v2_prompt(
            person_name,
            company_name,
            person_web_data,
            linkedin_url,
            job_profile,
            linkedin_posts_data
        )

        print(f"[Manus] Creating persona task for {person_name}...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Persona task created with ID: {task_id}")

        result = await poll_manus_task(task_id)
        print(f"[Manus] Persona profile for {person_name} generated successfully")
        return result

    except Exception as manus_error:
        # Fallback to LLM
        print(f"[Manus] Persona generation failed: {str(manus_error)}, falling back to LLM...")

        try:
            print(f"[LLM Fallback] Generating persona profile for {person_name}...")
            result = await generate_persona_profile_v2(
                person_web_data,
                model_type,
                linkedin_url,
                job_profile,
                linkedin_posts_data
            )
            print(f"[LLM Fallback] Persona profile for {person_name} generated successfully")
            return result
        except Exception as llm_error:
            print(f"[LLM Fallback] Persona generation also failed: {str(llm_error)}")
            raise Exception(f"Both Manus and LLM failed for persona generation: Manus={str(manus_error)}, LLM={str(llm_error)}")


async def generate_competitor_analysis_v2_manus(
    buyer_company_name: str,
    seller_company_name: str,
    buyer_company_info: str,
    seller_company_info: str,
    model_type: str
) -> str:
    """Generate V2 competitor analysis using Manus AI with LLM fallback"""
    print("[Manus] Generating competitor analysis...")

    try:
        # Try Manus first
        prompt = get_manus_competitor_analysis_v2_prompt(
            buyer_company_name,
            seller_company_name,
            buyer_company_info,
            seller_company_info
        )

        print("[Manus] Creating competitor analysis task...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Competitor analysis task created with ID: {task_id}")

        result = await poll_manus_task(task_id)
        print("[Manus] Competitor analysis generated successfully")
        return result

    except Exception as manus_error:
        # Fallback to LLM
        print(f"[Manus] Competitor analysis failed: {str(manus_error)}, falling back to LLM...")

        try:
            print("[LLM Fallback] Generating competitor analysis...")
            result = await generate_competitor_analysis_v2(
                buyer_company_info,
                seller_company_info,
                model_type
            )
            print("[LLM Fallback] Competitor analysis generated successfully")
            return result
        except Exception as llm_error:
            print(f"[LLM Fallback] Competitor analysis also failed: {str(llm_error)}")
            raise Exception(f"Both Manus and LLM failed for competitor analysis: Manus={str(manus_error)}, LLM={str(llm_error)}")


async def generate_customer_challenges_v2_manus(
    buyer_company_name: str,
    buyer_name: str,
    buyer_company_info: str,
    buyer_persona: str,
    model_type: str,
    buyer_job_profile: str = None,
    buyer_interest: str = None
) -> str:
    """Generate V2 customer challenges using Manus AI with LLM fallback"""
    print("[Manus] Generating customer challenges...")

    try:
        # Try Manus first
        prompt = get_manus_customer_challenges_v2_prompt(
            buyer_company_name,
            buyer_name,
            buyer_company_info,
            buyer_persona,
            buyer_job_profile,
            buyer_interest
        )

        print("[Manus] Creating customer challenges task...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Customer challenges task created with ID: {task_id}")

        result = await poll_manus_task(task_id)
        print("[Manus] Customer challenges generated successfully")
        return result

    except Exception as manus_error:
        # Fallback to LLM
        print(f"[Manus] Customer challenges failed: {str(manus_error)}, falling back to LLM...")

        try:
            print("[LLM Fallback] Generating customer challenges...")
            result = await generate_customer_challenges_v2(
                buyer_company_info,
                buyer_persona,
                model_type,
                buyer_interest
            )
            print("[LLM Fallback] Customer challenges generated successfully")
            return result
        except Exception as llm_error:
            print(f"[LLM Fallback] Customer challenges also failed: {str(llm_error)}")
            raise Exception(f"Both Manus and LLM failed for customer challenges: Manus={str(manus_error)}, LLM={str(llm_error)}")


async def generate_objection_handling_v2_manus(
    buyer_company_name: str,
    seller_company_name: str,
    buyer_persona: str,
    seller_company_info: str,
    strategy_context: str,
    model_type: str
) -> str:
    """Generate V2 objection handling using Manus AI with LLM fallback"""
    print("[Manus] Generating objection handling...")

    try:
        # Try Manus first
        prompt = get_manus_objection_handling_v2_prompt(
            buyer_company_name,
            seller_company_name,
            buyer_persona,
            seller_company_info,
            strategy_context
        )

        print("[Manus] Creating objection handling task...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Objection handling task created with ID: {task_id}")

        result = await poll_manus_task(task_id)
        print("[Manus] Objection handling generated successfully")
        return result

    except Exception as manus_error:
        # Fallback to LLM
        print(f"[Manus] Objection handling failed: {str(manus_error)}, falling back to LLM...")

        try:
            print("[LLM Fallback] Generating objection handling...")
            # For LLM fallback, we use seller_company_info instead of seller_knowledge_base
            result = await generate_objection_handling_v2(
                buyer_persona,
                seller_company_info,
                strategy_context,
                model_type
            )
            print("[LLM Fallback] Objection handling generated successfully")
            return result
        except Exception as llm_error:
            print(f"[LLM Fallback] Objection handling also failed: {str(llm_error)}")
            raise Exception(f"Both Manus and LLM failed for objection handling: Manus={str(manus_error)}, LLM={str(llm_error)}")


# ============= COMPREHENSIVE MANUS GENERATION FUNCTIONS (New Unified Structure) =============

async def generate_comprehensive_report_manus(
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
) -> str:
    """Generate comprehensive sales intelligence report using Manus AI with LLM fallback"""
    print("[Manus] Generating comprehensive sales intelligence report...")

    try:
        # Try Manus first
        prompt = get_manus_comprehensive_report_prompt(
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

        print("[Manus] Creating comprehensive report task...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Comprehensive report task created with ID: {task_id}")

        result = await poll_manus_task(task_id)
        print("[Manus] Comprehensive sales intelligence report generated successfully")
        return result

    except Exception as manus_error:
        # Fallback to LLM
        print(f"[Manus] Comprehensive report generation failed: {str(manus_error)}, falling back to LLM...")

        try:
            print("[LLM Fallback] Generating comprehensive report using combined sections...")

            # For LLM fallback, create a simplified comprehensive report
            fallback_prompt = f"""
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

            def _generate():
                model = get_llm_model(model_type, max_tokens=8000)
                response = model.invoke(fallback_prompt)
                return response.content

            result = await asyncio.to_thread(_generate)
            print("[LLM Fallback] Comprehensive report generated successfully")
            return result
        except Exception as llm_error:
            print(f"[LLM Fallback] Comprehensive report also failed: {str(llm_error)}")
            raise Exception(f"Both Manus and LLM failed for comprehensive report: Manus={str(manus_error)}, LLM={str(llm_error)}")


async def generate_buyer_snapshot_manus(
    buyer_name: str,
    buyer_company: str,
    buyer_job_profile: str,
    model_type: str,
    buyer_linkedin_url: str = None,
    buyer_linkedin_posts: str = None
) -> str:
    """Generate buyer snapshot (max 100 words) using Manus AI with LLM fallback"""
    print("[Manus] Generating buyer snapshot...")

    try:
        # Try Manus first
        prompt = get_manus_buyer_snapshot_prompt(
            buyer_name,
            buyer_company,
            buyer_job_profile,
            buyer_linkedin_url,
            buyer_linkedin_posts
        )

        print("[Manus] Creating buyer snapshot task...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Buyer snapshot task created with ID: {task_id}")

        result = await poll_manus_task(task_id)
        print("[Manus] Buyer snapshot generated successfully")
        return result

    except Exception as manus_error:
        # Fallback to LLM
        print(f"[Manus] Buyer snapshot generation failed: {str(manus_error)}, falling back to LLM...")

        try:
            print("[LLM Fallback] Generating buyer snapshot...")

            fallback_prompt = f"""Create a brief buyer snapshot (MAXIMUM 100 words) for:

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

            def _generate():
                model = get_llm_model(model_type, max_tokens=300)
                response = model.invoke(fallback_prompt)
                return response.content

            result = await asyncio.to_thread(_generate)
            print("[LLM Fallback] Buyer snapshot generated successfully")
            return result
        except Exception as llm_error:
            print(f"[LLM Fallback] Buyer snapshot also failed: {str(llm_error)}")
            raise Exception(f"Both Manus and LLM failed for buyer snapshot: Manus={str(manus_error)}, LLM={str(llm_error)}")


async def generate_keywords_manus(
    buyer_name: str,
    buyer_company: str,
    buyer_job_profile: str,
    seller_name: str,
    seller_company: str,
    seller_job_profile: str,
    model_type: str,
    buyer_linkedin_posts: str = None,
    seller_linkedin_posts: str = None
) -> str:
    """Generate strategic keywords (5-6) using Manus AI with LLM fallback"""
    print("[Manus] Generating strategic keywords...")

    try:
        # Try Manus first
        prompt = get_manus_keywords_prompt(
            buyer_name,
            buyer_company,
            buyer_job_profile,
            seller_name,
            seller_company,
            seller_job_profile,
            buyer_linkedin_posts,
            seller_linkedin_posts
        )

        print("[Manus] Creating keywords task...")
        task_id = await create_manus_task(prompt)
        print(f"[Manus] Keywords task created with ID: {task_id}")

        result = await poll_manus_task(task_id)
        print("[Manus] Strategic keywords generated successfully")
        return result

    except Exception as manus_error:
        # Fallback to LLM
        print(f"[Manus] Keywords generation failed: {str(manus_error)}, falling back to LLM...")

        try:
            print("[LLM Fallback] Generating keywords...")

            fallback_prompt = f"""Extract 5-6 strategic keywords for this sales opportunity:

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

            def _generate():
                model = get_llm_model(model_type, max_tokens=200)
                response = model.invoke(fallback_prompt)
                return response.content

            result = await asyncio.to_thread(_generate)
            print("[LLM Fallback] Keywords generated successfully")
            return result
        except Exception as llm_error:
            print(f"[LLM Fallback] Keywords also failed: {str(llm_error)}")
            raise Exception(f"Both Manus and LLM failed for keywords: Manus={str(manus_error)}, LLM={str(llm_error)}")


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
