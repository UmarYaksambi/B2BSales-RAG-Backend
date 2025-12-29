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
    get_seller_use_cases_v2_prompt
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


# V2: Generate Seller Knowledge Base (merges brochure + Perplexity)
async def generate_seller_knowledge_base_v2(seller_company_info: str, model_type: str, seller_brochure: str = None) -> str:
    """Generate V2 seller knowledge base merging brochure and research"""
    print("Generating V2 seller knowledge base...")

    prompt = get_seller_knowledge_base_v2_prompt(seller_company_info, seller_brochure)

    def _generate():
        model = get_llm_model(model_type, max_tokens=4000)
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 seller knowledge base generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 seller knowledge base: {str(e)}")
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


# V2: Generate Seller Help - Company Level
async def generate_seller_help_company_v2(buyer_company_info: str, seller_knowledge_base: str, model_type: str) -> str:
    """Generate V2 seller help - company level section"""
    print("Generating V2 seller help (company level)...")

    prompt = get_seller_help_company_v2_prompt(buyer_company_info, seller_knowledge_base)

    def _generate():
        model = get_llm_model(model_type, max_tokens=3500)
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 seller help (company level) generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 seller help (company level): {str(e)}")
        raise


# V2: Generate Seller Help - Solution Level
async def generate_seller_help_solution_v2(buyer_challenges: str, buyer_persona: str, seller_knowledge_base: str, model_type: str, target_solution: str = None) -> str:
    """Generate V2 seller help - solution level section"""
    print("Generating V2 seller help (solution level)...")

    prompt = get_seller_help_solution_v2_prompt(buyer_challenges, buyer_persona, seller_knowledge_base, target_solution)

    def _generate():
        model = get_llm_model(model_type, max_tokens=4000)
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 seller help (solution level) generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 seller help (solution level): {str(e)}")
        raise


# V2: Generate Seller Use Cases
async def generate_seller_use_cases_v2(buyer_company_info: str, buyer_persona: str, seller_knowledge_base: str, model_type: str) -> str:
    """Generate V2 seller use cases section"""
    print("Generating V2 seller use cases...")

    prompt = get_seller_use_cases_v2_prompt(buyer_company_info, buyer_persona, seller_knowledge_base)

    def _generate():
        model = get_llm_model(model_type, max_tokens=4000)
        response = model.invoke(prompt)
        return response.content

    try:
        content = await asyncio.to_thread(_generate)
        print("V2 seller use cases generated successfully")
        return content
    except Exception as e:
        print(f"Error generating V2 seller use cases: {str(e)}")
        raise


# V2: Main Processing Pipeline
async def process_profile_v2(job_id: str, request, jobs: dict):
    """V2 Main processing pipeline with all new sections (sequential execution)"""

    job = jobs[job_id]

    try:
        print(f"\n{'='*80}\nStarting V2 profile generation job: {job_id}\n{'='*80}\n")

        # Initialize all V2 sections in job structure (LinkedIn insights now integrated in persona)
        job["sections"] = {
            "buyer_persona": {"status": "pending", "content": "", "name": request.buyer_name},
            "seller_persona": {"status": "pending", "content": "", "name": request.seller_name},
            "seller_knowledge_base": {"status": "pending", "content": ""},
            "company_mapping": {"status": "pending", "content": "", "buyer_company": request.buyer_company, "seller_company": request.seller_company},
            "company_mapping_manus": {"status": "pending", "content": "", "buyer_company": request.buyer_company, "seller_company": request.seller_company},
            "competitor_analysis": {"status": "pending", "content": ""},
            "customer_challenges": {"status": "pending", "content": ""},
            "objection_handling": {"status": "pending", "content": ""},
            "seller_help_company_level": {"status": "pending", "content": ""},
            "seller_help_solution_level": {"status": "pending", "content": ""},
            "seller_use_cases": {"status": "pending", "content": ""},
            "strategy": {"status": "pending", "content": ""}
        }

        # Initialize V2 progress tracking (LinkedIn insights now integrated in persona generation)
        job["progress"] = {
            "buyer_person_research": "pending",
            "seller_person_research": "pending",
            "buyer_linkedin_search": "pending",
            "seller_linkedin_search": "pending",
            "buyer_linkedin_scraping": "pending",
            "seller_linkedin_scraping": "pending",
            "buyer_company_research": "pending",
            "seller_company_research": "pending",
            "buyer_persona_generation": "pending",
            "seller_persona_generation": "pending",
            "seller_knowledge_base_generation": "pending",
            "company_mapping_generation": "pending",
            "company_mapping_manus_generation": "pending",
            "competitor_analysis_generation": "pending",
            "customer_challenges_generation": "pending",
            "objection_handling_generation": "pending",
            "seller_help_company_generation": "pending",
            "seller_help_solution_generation": "pending",
            "seller_use_cases_generation": "pending",
            "strategy_generation": "pending"
        }

        job["data"] = {
            "buyer_web_data": "",
            "seller_web_data": "",
            "buyer_post_urls": [],
            "seller_post_urls": [],
            "buyer_scraped_posts": [],
            "seller_scraped_posts": [],
            "buyer_company_info": "",
            "seller_company_info": ""
        }

        # ===== PHASE 1: DATA COLLECTION =====
        print("\n--- PHASE 1: DATA COLLECTION ---\n")

        # 1.1: Buyer Person Research (Perplexity)
        print("Step 1.1: Researching buyer person information...")
        job["progress"]["buyer_person_research"] = "running"
        try:
            buyer_web_data = await query_person_information(
                request.buyer_name,
                request.buyer_company,
                request.buyer_linkedin_url,
                request.buyer_website
            )
            job["data"]["buyer_web_data"] = buyer_web_data
            job["progress"]["buyer_person_research"] = "completed"
            print("✓ Buyer person research completed")
        except Exception as e:
            print(f"✗ Buyer person research failed: {str(e)}")
            job["progress"]["buyer_person_research"] = "error"
            job["errors"].append(f"Buyer person research: {str(e)}")

        # 1.2: Seller Person Research (Perplexity)
        print("\nStep 1.2: Researching seller person information...")
        job["progress"]["seller_person_research"] = "running"
        try:
            seller_web_data = await query_person_information(
                request.seller_name,
                request.seller_company,
                request.seller_linkedin_url,
                request.seller_website
            )
            job["data"]["seller_web_data"] = seller_web_data
            job["progress"]["seller_person_research"] = "completed"
            print("✓ Seller person research completed")
        except Exception as e:
            print(f"✗ Seller person research failed: {str(e)}")
            job["progress"]["seller_person_research"] = "error"
            job["errors"].append(f"Seller person research: {str(e)}")

        # 1.3: Buyer LinkedIn Posts Search
        print("\nStep 1.3: Searching buyer LinkedIn posts...")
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

        # 1.4: Seller LinkedIn Posts Search
        print("\nStep 1.4: Searching seller LinkedIn posts...")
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

        # 1.5: Buyer LinkedIn Posts Scraping
        print("\nStep 1.5: Scraping buyer LinkedIn posts...")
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

        # 1.6: Seller LinkedIn Posts Scraping
        print("\nStep 1.6: Scraping seller LinkedIn posts...")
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

        # 1.7: Buyer Company Research (Perplexity)
        print("\nStep 1.7: Researching buyer company...")
        job["progress"]["buyer_company_research"] = "running"
        try:
            buyer_company_info = await query_company_information(
                request.buyer_company,
                "buyer",
                request.buyer_website,
                request.buyer_industry
            )
            job["data"]["buyer_company_info"] = buyer_company_info
            job["progress"]["buyer_company_research"] = "completed"
            print("✓ Buyer company research completed")
        except Exception as e:
            print(f"✗ Buyer company research failed: {str(e)}")
            job["progress"]["buyer_company_research"] = "error"
            job["errors"].append(f"Buyer company research: {str(e)}")

        # 1.8: Seller Company Research (Perplexity)
        print("\nStep 1.8: Researching seller company...")
        job["progress"]["seller_company_research"] = "running"
        try:
            seller_company_info = await query_company_information(
                request.seller_company,
                "seller",
                request.seller_website
            )
            job["data"]["seller_company_info"] = seller_company_info
            job["progress"]["seller_company_research"] = "completed"
            print("✓ Seller company research completed")
        except Exception as e:
            print(f"✗ Seller company research failed: {str(e)}")
            job["progress"]["seller_company_research"] = "error"
            job["errors"].append(f"Seller company research: {str(e)}")

        # ===== PHASE 2: GENERATE BASE SECTIONS =====
        print("\n--- PHASE 2: GENERATE BASE SECTIONS ---\n")

        # 2.1: Generate Buyer Persona (with LinkedIn insights integrated)
        print("Step 2.1: Generating buyer persona with integrated LinkedIn insights...")
        job["sections"]["buyer_persona"]["status"] = "running"
        job["progress"]["buyer_persona_generation"] = "running"
        try:
            # Convert scraped posts to string for the prompt
            buyer_linkedin_posts_str = str(job["data"]["buyer_scraped_posts"]) if job["data"]["buyer_scraped_posts"] else None

            buyer_persona = await generate_persona_profile_v2(
                job["data"]["buyer_web_data"],
                request.prompt_type,
                request.buyer_linkedin_url,
                request.buyer_job_profile,
                buyer_linkedin_posts_str
            )
            job["sections"]["buyer_persona"]["content"] = buyer_persona
            job["sections"]["buyer_persona"]["status"] = "completed"
            job["progress"]["buyer_persona_generation"] = "completed"
            print("✓ Buyer persona with integrated LinkedIn insights generated")
        except Exception as e:
            print(f"✗ Buyer persona generation failed: {str(e)}")
            job["sections"]["buyer_persona"]["status"] = "error"
            job["progress"]["buyer_persona_generation"] = "error"
            job["errors"].append(f"Buyer persona: {str(e)}")

        # 2.2: Generate Seller Persona (with LinkedIn insights integrated)
        print("\nStep 2.2: Generating seller persona with integrated LinkedIn insights...")
        job["sections"]["seller_persona"]["status"] = "running"
        job["progress"]["seller_persona_generation"] = "running"
        try:
            # Convert scraped posts to string for the prompt
            seller_linkedin_posts_str = str(job["data"]["seller_scraped_posts"]) if job["data"]["seller_scraped_posts"] else None

            seller_persona = await generate_persona_profile_v2(
                job["data"]["seller_web_data"],
                request.prompt_type,
                request.seller_linkedin_url,
                request.seller_job_profile,
                seller_linkedin_posts_str
            )
            job["sections"]["seller_persona"]["content"] = seller_persona
            job["sections"]["seller_persona"]["status"] = "completed"
            job["progress"]["seller_persona_generation"] = "completed"
            print("✓ Seller persona with integrated LinkedIn insights generated")
        except Exception as e:
            print(f"✗ Seller persona generation failed: {str(e)}")
            job["sections"]["seller_persona"]["status"] = "error"
            job["progress"]["seller_persona_generation"] = "error"
            job["errors"].append(f"Seller persona: {str(e)}")

        # 2.3: Generate Seller Knowledge Base
        print("\nStep 2.3: Generating seller knowledge base...")
        job["sections"]["seller_knowledge_base"]["status"] = "running"
        job["progress"]["seller_knowledge_base_generation"] = "running"
        try:
            seller_knowledge_base = await generate_seller_knowledge_base_v2(
                job["data"]["seller_company_info"],
                request.prompt_type,
                request.seller_brochure
            )
            job["sections"]["seller_knowledge_base"]["content"] = seller_knowledge_base
            job["sections"]["seller_knowledge_base"]["status"] = "completed"
            job["progress"]["seller_knowledge_base_generation"] = "completed"
            print("✓ Seller knowledge base generated")
        except Exception as e:
            print(f"✗ Seller knowledge base failed: {str(e)}")
            job["sections"]["seller_knowledge_base"]["status"] = "error"
            job["progress"]["seller_knowledge_base_generation"] = "error"
            job["errors"].append(f"Seller knowledge base: {str(e)}")

        # 2.4: Generate Company Mapping (LLM)
        print("\nStep 2.4: Generating company mapping...")
        job["sections"]["company_mapping"]["status"] = "running"
        job["progress"]["company_mapping_generation"] = "running"
        try:
            company_mapping = await generate_company_mapping(
                job["data"]["buyer_company_info"],
                job["data"]["seller_company_info"],
                request.prompt_type,
                request.buyer_job_profile
            )
            job["sections"]["company_mapping"]["content"] = company_mapping
            job["sections"]["company_mapping"]["status"] = "completed"
            job["progress"]["company_mapping_generation"] = "completed"
            print("✓ Company mapping generated")
        except Exception as e:
            print(f"✗ Company mapping failed: {str(e)}")
            job["sections"]["company_mapping"]["status"] = "error"
            job["progress"]["company_mapping_generation"] = "error"
            job["errors"].append(f"Company mapping: {str(e)}")

        # 2.5: Generate Company Mapping (Manus)
        print("\nStep 2.5: Generating company mapping (Manus)...")
        job["sections"]["company_mapping_manus"]["status"] = "running"
        job["progress"]["company_mapping_manus_generation"] = "running"
        try:
            company_mapping_manus = await generate_company_mapping_manus(
                request.buyer_company,
                request.seller_company,
                request.buyer_job_profile
            )
            job["sections"]["company_mapping_manus"]["content"] = company_mapping_manus
            job["sections"]["company_mapping_manus"]["status"] = "completed"
            job["progress"]["company_mapping_manus_generation"] = "completed"
            print("✓ Company mapping (Manus) generated")
        except Exception as e:
            print(f"✗ Company mapping (Manus) failed: {str(e)}")
            job["sections"]["company_mapping_manus"]["status"] = "error"
            job["progress"]["company_mapping_manus_generation"] = "error"
            job["errors"].append(f"Company mapping (Manus): {str(e)}")

        # ===== PHASE 3: GENERATE ADVANCED SECTIONS =====
        print("\n--- PHASE 3: GENERATE ADVANCED SECTIONS ---\n")

        # 3.1: Generate Competitor Analysis
        print("Step 3.1: Generating competitor analysis...")
        job["sections"]["competitor_analysis"]["status"] = "running"
        job["progress"]["competitor_analysis_generation"] = "running"
        try:
            competitor_analysis = await generate_competitor_analysis_v2(
                job["data"]["buyer_company_info"],
                job["data"]["seller_company_info"],
                request.prompt_type
            )
            job["sections"]["competitor_analysis"]["content"] = competitor_analysis
            job["sections"]["competitor_analysis"]["status"] = "completed"
            job["progress"]["competitor_analysis_generation"] = "completed"
            print("✓ Competitor analysis generated")
        except Exception as e:
            print(f"✗ Competitor analysis failed: {str(e)}")
            job["sections"]["competitor_analysis"]["status"] = "error"
            job["progress"]["competitor_analysis_generation"] = "error"
            job["errors"].append(f"Competitor analysis: {str(e)}")

        # 3.2: Generate Customer Challenges
        print("\nStep 3.2: Generating customer challenges...")
        job["sections"]["customer_challenges"]["status"] = "running"
        job["progress"]["customer_challenges_generation"] = "running"
        try:
            customer_challenges = await generate_customer_challenges_v2(
                job["data"]["buyer_company_info"],
                job["sections"]["buyer_persona"]["content"],
                request.prompt_type,
                request.buyer_interest
            )
            job["sections"]["customer_challenges"]["content"] = customer_challenges
            job["sections"]["customer_challenges"]["status"] = "completed"
            job["progress"]["customer_challenges_generation"] = "completed"
            print("✓ Customer challenges generated")
        except Exception as e:
            print(f"✗ Customer challenges failed: {str(e)}")
            job["sections"]["customer_challenges"]["status"] = "error"
            job["progress"]["customer_challenges_generation"] = "error"
            job["errors"].append(f"Customer challenges: {str(e)}")

        # 3.3: Generate Seller Help - Company Level
        print("\nStep 3.3: Generating seller help (company level)...")
        job["sections"]["seller_help_company_level"]["status"] = "running"
        job["progress"]["seller_help_company_generation"] = "running"
        try:
            seller_help_company = await generate_seller_help_company_v2(
                job["data"]["buyer_company_info"],
                job["sections"]["seller_knowledge_base"]["content"],
                request.prompt_type
            )
            job["sections"]["seller_help_company_level"]["content"] = seller_help_company
            job["sections"]["seller_help_company_level"]["status"] = "completed"
            job["progress"]["seller_help_company_generation"] = "completed"
            print("✓ Seller help (company level) generated")
        except Exception as e:
            print(f"✗ Seller help (company level) failed: {str(e)}")
            job["sections"]["seller_help_company_level"]["status"] = "error"
            job["progress"]["seller_help_company_generation"] = "error"
            job["errors"].append(f"Seller help (company level): {str(e)}")

        # 3.4: Generate Seller Help - Solution Level
        print("\nStep 3.4: Generating seller help (solution level)...")
        job["sections"]["seller_help_solution_level"]["status"] = "running"
        job["progress"]["seller_help_solution_generation"] = "running"
        try:
            seller_help_solution = await generate_seller_help_solution_v2(
                job["sections"]["customer_challenges"]["content"],
                job["sections"]["buyer_persona"]["content"],
                job["sections"]["seller_knowledge_base"]["content"],
                request.prompt_type,
                request.seller_target_solution
            )
            job["sections"]["seller_help_solution_level"]["content"] = seller_help_solution
            job["sections"]["seller_help_solution_level"]["status"] = "completed"
            job["progress"]["seller_help_solution_generation"] = "completed"
            print("✓ Seller help (solution level) generated")
        except Exception as e:
            print(f"✗ Seller help (solution level) failed: {str(e)}")
            job["sections"]["seller_help_solution_level"]["status"] = "error"
            job["progress"]["seller_help_solution_generation"] = "error"
            job["errors"].append(f"Seller help (solution level): {str(e)}")

        # 3.5: Generate Seller Use Cases
        print("\nStep 3.5: Generating seller use cases...")
        job["sections"]["seller_use_cases"]["status"] = "running"
        job["progress"]["seller_use_cases_generation"] = "running"
        try:
            seller_use_cases = await generate_seller_use_cases_v2(
                job["data"]["buyer_company_info"],
                job["sections"]["buyer_persona"]["content"],
                job["sections"]["seller_knowledge_base"]["content"],
                request.prompt_type
            )
            job["sections"]["seller_use_cases"]["content"] = seller_use_cases
            job["sections"]["seller_use_cases"]["status"] = "completed"
            job["progress"]["seller_use_cases_generation"] = "completed"
            print("✓ Seller use cases generated")
        except Exception as e:
            print(f"✗ Seller use cases failed: {str(e)}")
            job["sections"]["seller_use_cases"]["status"] = "error"
            job["progress"]["seller_use_cases_generation"] = "error"
            job["errors"].append(f"Seller use cases: {str(e)}")

        # 3.6: Generate Deal Strategy (Manus with LLM fallback)
        print("\nStep 3.6: Generating deal-closing strategy...")
        job["sections"]["strategy"]["status"] = "running"
        job["progress"]["strategy_generation"] = "running"
        try:
            # Try Manus first
            try:
                strategy = await generate_strategy_manus(
                    job["sections"]["buyer_persona"]["content"],
                    job["sections"]["seller_persona"]["content"],
                    request.buyer_job_profile,
                    request.seller_target_solution
                )
                print("✓ Strategy generated (Manus)")
            except Exception as manus_error:
                print(f"⊘ Manus strategy failed: {str(manus_error)}, falling back to LLM")
                # Fallback to LLM
                strategy = await generate_strategy(
                    job["sections"]["buyer_persona"]["content"],
                    job["sections"]["seller_persona"]["content"],
                    request.prompt_type
                )
                print("✓ Strategy generated (LLM fallback)")

            job["sections"]["strategy"]["content"] = strategy
            job["sections"]["strategy"]["status"] = "completed"
            job["progress"]["strategy_generation"] = "completed"
        except Exception as e:
            print(f"✗ Strategy generation failed: {str(e)}")
            job["sections"]["strategy"]["status"] = "error"
            job["progress"]["strategy_generation"] = "error"
            job["errors"].append(f"Strategy: {str(e)}")

        # 3.7: Generate Objection Handling (depends on strategy)
        print("\nStep 3.7: Generating objection handling...")
        job["sections"]["objection_handling"]["status"] = "running"
        job["progress"]["objection_handling_generation"] = "running"
        try:
            objection_handling = await generate_objection_handling_v2(
                job["sections"]["buyer_persona"]["content"],
                job["sections"]["seller_knowledge_base"]["content"],
                job["sections"]["strategy"]["content"][:2000],  # Truncate strategy for context
                request.prompt_type
            )
            job["sections"]["objection_handling"]["content"] = objection_handling
            job["sections"]["objection_handling"]["status"] = "completed"
            job["progress"]["objection_handling_generation"] = "completed"
            print("✓ Objection handling generated")
        except Exception as e:
            print(f"✗ Objection handling failed: {str(e)}")
            job["sections"]["objection_handling"]["status"] = "error"
            job["progress"]["objection_handling_generation"] = "error"
            job["errors"].append(f"Objection handling: {str(e)}")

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
        job["status"] = "error"
        job["errors"].append(f"Unexpected error: {str(e)}")        
