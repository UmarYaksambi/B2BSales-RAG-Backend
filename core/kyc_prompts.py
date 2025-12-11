
# DETAILED VERSIONS - Comprehensive analysis
sales_profile_detailed = """
You are a sales agent for a big corporate. The entire sales team depends on your research.

Based on the following data about the person:
{person_data}

Create a detailed customer profile (Know Your Customer) with the following structure:

# KNOW YOUR CUSTOMER PROFILE

The customer profile should include:
- Personal background and career history
- Core identity and self narrative
- Deepest buying triggers
- Emotional drivers vs stated motivators
- Resistance patterns and objections
- Psychological hooks and persuasion triggers
- Decision-making blindspots
- DISC personality assessment (Dominance, Influence, Steadiness, Conscientiousness)
- Optimal sales approach
- Closing techniques

Be detailed and specific in each section. Use insights from their professional background and activity.
Please return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

# SUMMARIZED VERSIONS - Brief, concise analysis
sales_profile_summarized = """
You are a sales agent. Create a concise customer profile summary based on the following data:
{person_data}

Provide a BRIEF summary (3-4 paragraphs maximum) covering:
- Key personality traits and communication style
- Primary buying triggers and motivations
- Main objections to anticipate
- Best approach to engage them

Keep it concise and actionable. Focus on the most important insights only.
"""


# ============= Posts Insights Prompts =============

posts_insights_detailed = """
You are an agent in sales team. Your job is to analyze the buyer's linkedin posts and give insights that would help the sales representative.

{job_profile_context}

Analyze the following LinkedIn posts data of buyer:
{posts_data}

# LATEST POSTS INSIGHTS

Provide a comprehensive analysis including:
- Key themes and recurring topics
- Professional interests and expertise areas
- Ice breakers and talking points that the sales rep can use
- Communication style and tone analysis
- Engagement patterns (what gets them excited)
- Recent activities and focus areas
- Content preferences (what they share/discuss)
- Insights into their values and beliefs
- words/phrases to you

# For each section, also cite the real post information
# Your response should be creative and format your answer properly

Be specific and provide examples from their posts.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

posts_insights_summarized = """
Analyze the following LinkedIn posts data:
{posts_data}

Provide a CONCISE summary (2-3 paragraphs) covering:
- Top 3 professional interests
- Communication style
- Best conversation starters
- Recent focus areas

Keep it brief and actionable.
"""


# ============= Company Background Prompts =============

company_background_detailed = """
Analyze the following company data:
{company_data}

# COMPANY BACKGROUND

Provide detailed information including:
- Company overview and mission statement
- Industry sector and market position
- Company size and structure
- Recent news and developments
- Key products/services
- Company culture and values
- Strategic priorities and initiatives
- Competitive landscape
- Recent achievements or challenges

Be comprehensive and provide context that helps understand the company environment.
Return your answer in markdown format with clear headings for each section.
Don't return in in ```markdown ```, just plain markdown text.
"""

company_background_summarized = """
Analyze the following company data:
{company_data}

Provide a BRIEF summary (2-3 paragraphs) including:
- Company overview and mission
- Industry and market position
- Recent key developments
- Main products/services

Keep it concise and focused on essentials.
"""


# ============= Helper Functions =============

def get_sales_profile_prompt(prompt_type: str, person_data: str) -> str:
    """Get sales profile prompt based on type"""
    if prompt_type == "detailed":
        return sales_profile_detailed.format(person_data=person_data)
    else:  # summarized
        return sales_profile_summarized.format(person_data=person_data)


def get_posts_insights_prompt(prompt_type: str, posts_data: str, buyer_job_profile: str = None) -> str:
    """Get posts insights prompt based on type"""

    # Build job profile context
    if buyer_job_profile:
        job_profile_context = f"""**Buyer's Role:** {buyer_job_profile}

Consider how their role as {buyer_job_profile} influences:
- What business metrics and KPIs they're accountable for
- What challenges and pain points they likely face in this position
- Their decision-making authority and budget control
- Their career advancement motivations and professional goals
"""
    else:
        job_profile_context = ""

    if prompt_type == "detailed":
        return posts_insights_detailed.format(
            posts_data=posts_data,
            job_profile_context=job_profile_context
        )
    else:  # summarized
        return posts_insights_summarized.format(posts_data=posts_data)


def get_company_background_prompt(prompt_type: str, company_data: str) -> str:
    """Get company background prompt based on type"""
    if prompt_type == "detailed":
        return company_background_detailed.format(company_data=company_data)
    else:  # summarized
        return company_background_summarized.format(company_data=company_data)


# ============= Deal-Closing Strategy Prompts =============

strategy_detailed = """
You are an elite sales strategist with a 99% close rate. Your job is to create a battle-tested, bulletproof strategy for the seller to close this deal.

# BUYER PROFILE:
{buyer_profile}

# SELLER PROFILE:
{seller_profile}

{additional_context}

# YOUR MISSION:
Create a comprehensive, actionable strategy that ensures the seller closes this deal. This strategy must be:
- Psychologically precise
- Ethically persuasive
- Practically actionable
- Results-guaranteed

# DEAL-CLOSING STRATEGY

Provide a complete strategy with these critical sections:

## 1. EXECUTIVE SUMMARY
- Quick win: The single most important insight
- The golden thread: Why this deal is meant to happen
- Confidence score: Why this will close

## 2. PRODUCT PORTFOLIO MAPPING
{product_portfolio_section}

## 3. FOCUSED PRODUCT STRATEGY
{focused_product_section}

## 4. PSYCHOLOGICAL ALIGNMENT
- Buyer's deepest needs (stated vs unstated)
- Seller's strongest value propositions that match those needs
- The emotional and rational bridge between them
- The "aha moment" you need to create

## 5. COMMUNICATION BLUEPRINT
- Exact opening lines that will hook them
- Key phrases and words that resonate with buyer's psychology
- Topics to discuss (and avoid)
- Tone and style recommendations
- Ice breakers and rapport builders from their posts

## 6. VALUE PROPOSITION ENGINEERING
- Frame the offering in buyer's language
- Connect to their personal wins and career goals
- Quantify the impact in terms they care about
- Make it feel like THEIR idea

## 7. OBJECTION DESTRUCTION PROTOCOL
- List every possible objection
- Pre-emptive reframes for each
- Turn objections into buying opportunities
- The "safety net" responses

## 8. TIMING & APPROACH STRATEGY
- Best time to reach out (based on their activity patterns)
- Ideal channel (LinkedIn, email, phone)
- Multi-touchpoint sequence
- Urgency creation without desperation

## 9. TRUST-BUILDING TACTICS
- Common ground and shared interests
- Credibility builders
- Social proof elements to mention
- Authority positioning

## 10. THE CLOSE
- The exact moment to ask for commitment
- Three different closing techniques for this specific buyer
- Trial close questions
- Assumptive close language

## 11. FOLLOW-UP GAME PLAN
- If they say yes: next steps
- If they hesitate: nurture sequence
- If they say no: door-opener for future

## 12. RED FLAGS & DEAL BREAKERS
- Warning signs to watch for
- When to walk away
- Plan B if this approach fails

Make this strategy so detailed that even a junior sales rep could execute it and close. Use specific examples from both profiles. Be creative, be bold, be precise.

This deal MUST close. Give them the playbook.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

strategy_summarized = """
You are a sales strategist. Create a concise deal-closing strategy.

# BUYER PROFILE:
{buyer_profile}

# SELLER PROFILE:
{seller_profile}

# DEAL STRATEGY SUMMARY

Provide a BRIEF strategy (4-5 key sections) covering:

## 1. KEY INSIGHT
The single most important thing to know about this buyer

## 2. BEST APPROACH
How the seller should position themselves and their offering

## 3. MAIN TALKING POINTS
Top 3-4 conversation starters and value propositions

## 4. OBJECTION HANDLING
Top 2-3 likely objections and how to address them

## 5. CLOSING RECOMMENDATION
The best way to ask for commitment

Keep it concise, actionable, and focused on essentials.
"""

def get_strategy_prompt(prompt_type: str, buyer_profile: str, seller_profile: str, buyer_job_profile: str = None, target_products: str = None) -> str:
    """Get deal-closing strategy prompt based on type (LLM fallback version)"""

    # Build additional context (same as Manus version)
    context_parts = []
    if buyer_job_profile:
        context_parts.append(f"**Buyer's Role:** {buyer_job_profile}")
    if target_products:
        context_parts.append(f"**Target Products to Sell:** {target_products}")

    additional_context = "\n".join(context_parts) if context_parts else ""

    # Build Product Portfolio Mapping section (same as Manus version)
    if buyer_job_profile:
        product_portfolio_section = f"""Based on the buyer's role as **{buyer_job_profile}** and the seller's full product portfolio, analyze:

**What You CAN Sell to This Buyer:**
For each relevant product from the seller's portfolio:
- **Product/Service Name:** [Specific offering]
- **Relevance to {buyer_job_profile}:** Why this matters to their role
- **Key Benefits for Their Role:** How it helps them achieve their KPIs
- **Decision Fit:** How likely they have authority to buy this
- **Priority Ranking:** High/Medium/Low for immediate sales focus

Provide 5-7 products ranked by relevance and sales potential to this specific buyer in the {buyer_job_profile} role.

**Strategic Insight:** Which products represent quick wins vs. long-term strategic sales."""
    else:
        product_portfolio_section = """Based on the buyer's profile and company needs, analyze the seller's product portfolio:

**What You CAN Sell to This Buyer:**
For each relevant product from the seller's portfolio:
- **Product/Service Name:** [Specific offering]
- **Buyer Need It Addresses:** Specific pain point or opportunity
- **Key Benefits:** Main value propositions
- **Priority Ranking:** High/Medium/Low for immediate sales focus

Provide 5-7 products ranked by relevance and sales potential to this buyer.

**Strategic Insight:** Which products represent quick wins vs. long-term strategic sales."""

    # Build Focused Product Strategy section (same as Manus version)
    if target_products:
        focused_product_section = f"""**TARGET PRODUCTS:** {target_products}

For these specific products you want to sell, create a detailed tactical sales approach:

**Product Positioning:**
- Why {target_products} are the PERFECT fit for this buyer
- How to position each product specifically for this buyer's situation
- Connect each product to buyer's personal and professional goals

**Customized Value Proposition:**
- Translate product features into benefits this buyer cares about
- ROI metrics and outcomes that resonate with their priorities
- Case studies or success stories most relevant to their industry/role

**Objection Handling for These Products:**
- Anticipate specific objections to {target_products}
- Pre-emptive responses and reframes
- Competitive differentiation (why choose these over alternatives)

**Tactical Sales Approach:**
- Step-by-step approach to introduce and sell {target_products}
- Discovery questions to ask that lead to these products
- Demo/presentation strategy tailored to this buyer
- Pricing and negotiation strategy for these specific products

**Cross-sell/Upsell Path:**
- After closing {target_products}, what's next?
- Expansion opportunities within buyer's organization

Make this section extremely tactical and actionable - a complete playbook for selling {target_products} to this specific buyer."""
    else:
        focused_product_section = """Based on the buyer's needs and the Product Portfolio Mapping above, recommend the TOP 2-3 products to focus on immediately:

**Priority Products to Lead With:**
For each recommended product:
- **Why Lead With This:** Strategic rationale for prioritizing this product
- **Positioning Strategy:** How to introduce and position this product
- **Value Proposition:** Key benefits and ROI for this buyer
- **Sales Approach:** Tactical steps to sell this product
- **Success Criteria:** How to know if buyer is interested

**Sequencing Strategy:**
- Which product to lead with in first conversation
- Natural progression to additional products
- Cross-sell and upsell pathways"""

    if prompt_type == "detailed":
        return strategy_detailed.format(
            buyer_profile=buyer_profile,
            seller_profile=seller_profile,
            additional_context=additional_context,
            product_portfolio_section=product_portfolio_section,
            focused_product_section=focused_product_section
        )
    else:  # summarized
        return strategy_summarized.format(buyer_profile=buyer_profile, seller_profile=seller_profile)


# ============= Manus Deal-Closing Strategy Prompt =============

manus_strategy_prompt = """
You are an elite sales strategist with a 99% close rate. Your job is to create a battle-tested, bulletproof strategy for the seller to close this deal.

**IMPORTANT:** Conduct additional research online about both the buyer and seller companies, their industries, and any recent news or developments to supplement the profiles provided below.

# BUYER PROFILE:
{buyer_profile}

# SELLER PROFILE:
{seller_profile}

{additional_context}

# YOUR MISSION:
Create a comprehensive, actionable strategy that ensures the seller closes this deal. This strategy must be:
- Psychologically precise
- Ethically persuasive
- Practically actionable
- Results-guaranteed
- Based on both the provided profiles AND your additional research

# DEAL-CLOSING STRATEGY

## 1. EXECUTIVE SUMMARY
- Quick win: The single most important insight
- The golden thread: Why this deal is meant to happen
- Confidence score: Why this will close

## 2. PRODUCT PORTFOLIO MAPPING
{product_portfolio_section}

## 3. FOCUSED PRODUCT STRATEGY
{focused_product_section}

## 4. PSYCHOLOGICAL ALIGNMENT
- Buyer's deepest needs (stated vs unstated)
- Seller's strongest value propositions that match those needs
- The emotional and rational bridge between them
- The "aha moment" you need to create

## 5. COMMUNICATION BLUEPRINT
- Exact opening lines that will hook them
- Key phrases and words that resonate with buyer's psychology
- Topics to discuss (and avoid)
- Tone and style recommendations
- Ice breakers and rapport builders from their posts

## 6. VALUE PROPOSITION ENGINEERING
- Frame the offering in buyer's language
- Connect to their personal wins and career goals
- Quantify the impact in terms they care about
- Make it feel like THEIR idea

## 7. OBJECTION DESTRUCTION PROTOCOL
- List every possible objection
- Pre-emptive reframes for each
- Turn objections into buying opportunities
- The "safety net" responses

## 8. TIMING & APPROACH STRATEGY
- Best time to reach out (based on their activity patterns)
- Ideal channel (LinkedIn, email, phone)
- Multi-touchpoint sequence
- Urgency creation without desperation

## 9. TRUST-BUILDING TACTICS
- Common ground and shared interests
- Credibility builders
- Social proof elements to mention
- Authority positioning

## 10. THE CLOSE
- The exact moment to ask for commitment
- Three different closing techniques for this specific buyer
- Trial close questions
- Assumptive close language

## 11. FOLLOW-UP GAME PLAN
- If they say yes: next steps
- If they hesitate: nurture sequence
- If they say no: door-opener for future

## 12. RED FLAGS & DEAL BREAKERS
- Warning signs to watch for
- When to walk away
- Plan B if this approach fails

Make this strategy so detailed that even a junior sales rep could execute it and close. Use specific examples from both profiles AND your research. Be creative, be bold, be precise.

This deal MUST close. Give them the playbook.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_manus_strategy_prompt(buyer_profile: str, seller_profile: str, buyer_job_profile: str = None, target_products: str = None) -> str:
    """Get Manus deal-closing strategy prompt with product sections"""

    # Build additional context
    context_parts = []
    if buyer_job_profile:
        context_parts.append(f"**Buyer's Role:** {buyer_job_profile}")
    if target_products:
        context_parts.append(f"**Target Products to Sell:** {target_products}")

    additional_context = "\n".join(context_parts) if context_parts else ""

    # Build Product Portfolio Mapping section
    if buyer_job_profile:
        product_portfolio_section = f"""Based on the buyer's role as **{buyer_job_profile}** and the seller's full product portfolio, analyze:

**What You CAN Sell to This Buyer:**
For each relevant product from the seller's portfolio:
- **Product/Service Name:** [Specific offering]
- **Relevance to {buyer_job_profile}:** Why this matters to their role
- **Key Benefits for Their Role:** How it helps them achieve their KPIs
- **Decision Fit:** How likely they have authority to buy this
- **Priority Ranking:** High/Medium/Low for immediate sales focus

Provide 5-7 products ranked by relevance and sales potential to this specific buyer in the {buyer_job_profile} role.

**Strategic Insight:** Which products represent quick wins vs. long-term strategic sales."""
    else:
        product_portfolio_section = """Based on the buyer's profile and company needs, analyze the seller's product portfolio:

**What You CAN Sell to This Buyer:**
For each relevant product from the seller's portfolio:
- **Product/Service Name:** [Specific offering]
- **Buyer Need It Addresses:** Specific pain point or opportunity
- **Key Benefits:** Main value propositions
- **Priority Ranking:** High/Medium/Low for immediate sales focus

Provide 5-7 products ranked by relevance and sales potential to this buyer.

**Strategic Insight:** Which products represent quick wins vs. long-term strategic sales."""

    # Build Focused Product Strategy section
    if target_products:
        focused_product_section = f"""**TARGET PRODUCTS:** {target_products}

For these specific products you want to sell, create a detailed tactical sales approach:

**Product Positioning:**
- Why {target_products} are the PERFECT fit for this buyer
- How to position each product specifically for this buyer's situation
- Connect each product to buyer's personal and professional goals

**Customized Value Proposition:**
- Translate product features into benefits this buyer cares about
- ROI metrics and outcomes that resonate with their priorities
- Case studies or success stories most relevant to their industry/role

**Objection Handling for These Products:**
- Anticipate specific objections to {target_products}
- Pre-emptive responses and reframes
- Competitive differentiation (why choose these over alternatives)

**Tactical Sales Approach:**
- Step-by-step approach to introduce and sell {target_products}
- Discovery questions to ask that lead to these products
- Demo/presentation strategy tailored to this buyer
- Pricing and negotiation strategy for these specific products

**Cross-sell/Upsell Path:**
- After closing {target_products}, what's next?
- Expansion opportunities within buyer's organization

Make this section extremely tactical and actionable - a complete playbook for selling {target_products} to this specific buyer."""
    else:
        focused_product_section = """Based on the buyer's needs and the Product Portfolio Mapping above, recommend the TOP 2-3 products to focus on immediately:

**Priority Products to Lead With:**
For each recommended product:
- **Why Lead With This:** Strategic rationale for prioritizing this product
- **Positioning Strategy:** How to introduce and position this product
- **Value Proposition:** Key benefits and ROI for this buyer
- **Sales Approach:** Tactical steps to sell this product
- **Success Criteria:** How to know if buyer is interested

**Sequencing Strategy:**
- Which product to lead with in first conversation
- Natural progression to additional products
- Cross-sell and upsell pathways"""

    return manus_strategy_prompt.format(
        buyer_profile=buyer_profile,
        seller_profile=seller_profile,
        additional_context=additional_context,
        product_portfolio_section=product_portfolio_section,
        focused_product_section=focused_product_section
    )


# ============= Company Mapping Prompts =============

company_mapping_detailed = """
You are an elite B2B sales strategist specializing in organizational alignment and strategic partnerships.

# BUYER COMPANY INFORMATION:
{buyer_company_info}

# SELLER COMPANY INFORMATION:
{seller_company_info}

# YOUR MISSION:
Create a comprehensive company mapping analysis that reveals the strategic alignment between these two organizations. This analysis will be used by the sales team to identify opportunities, position products, and craft winning proposals.

# COMPANY MAPPING ANALYSIS

Provide a detailed analysis with the following sections:

## 1. EXECUTIVE SUMMARY
- Strategic fit score (High/Very High with justification)
- Top 3 alignment opportunities
- Key value proposition for this partnership

## 2. STRATEGIC ALIGNMENT ANALYSIS
- **Mission & Values Alignment:** How the companies' missions and values complement each other
- **Cultural Fit:** Organizational culture compatibility and collaboration potential
- **Strategic Goals Overlap:** Shared objectives and synergies
- **Market Position Synergy:** How partnership benefits both companies' market standing

## 3. BUYER NEEDS ANALYSIS
- **Industry Challenges:** Key challenges the buyer company faces based on industry trends
- **Operational Pain Points:** Current gaps or inefficiencies
- **Growth Opportunities:** Areas where buyer company is investing or expanding
- **Competitive Pressures:** What's driving their decision-making

## 4. SELLER CAPABILITIES MAPPING
- **Core Strengths:** What makes the seller company uniquely positioned
- **Product/Service Portfolio:** Key offerings and their differentiators
- **Proven Track Record:** Relevant case studies and success stories
- **Innovation & Roadmap:** Future capabilities that matter to buyer

## 5. PRODUCT-ROLE FIT ANALYSIS
{product_role_section}

## 6. PRODUCT RECOMMENDATION MATRIX
For each buyer need/challenge, identify specific seller products/services:

**Format for each recommendation:**
- **Buyer Challenge:** [Specific problem]
- **Recommended Solution:** [Specific product/service from seller]
- **Key Features:** [Why this product solves the problem]
- **Expected Impact:** [Business outcomes and ROI potential]
- **Implementation Timeline:** [Quick win vs long-term play]

Provide 5-8 specific product recommendations with this level of detail.

## 7. COMPETITIVE POSITIONING
- **Competitive Landscape:** Buyer's main competitors and challenges
- **Seller's Differentiation:** Why seller stands out vs alternatives
- **Unique Value Props:** What only seller can offer to this buyer
- **Defense Strategy:** How to position against competitor objections

## 8. COLLABORATION OPPORTUNITIES
- **Quick Wins:** Immediate low-risk opportunities to demonstrate value
- **Strategic Partnerships:** Long-term collaboration possibilities
- **Innovation Co-creation:** Areas for joint development or pilots
- **Ecosystem Integration:** How companies can integrate operationally

## 9. FINANCIAL & ROI CONSIDERATIONS
- **Budget Alignment:** Insights from buyer's financial health
- **Investment Priority Areas:** Where buyer is likely allocating budget
- **ROI Articulation:** How to quantify value in buyer's language
- **Pricing Strategy:** Approach for this specific buyer

## 10. RISK ASSESSMENT
- **Potential Obstacles:** What could derail this partnership
- **Mitigation Strategies:** How to address each risk
- **Timeline Considerations:** Urgent vs patient opportunities
- **Stakeholder Concerns:** Likely internal objections at buyer company

## 11. ACTION ROADMAP
- **Immediate Actions:** First 3 steps to take (this week)
- **30-Day Plan:** Building momentum and relationships
- **90-Day Plan:** Moving toward commitment
- **Success Metrics:** How to measure progress

Be specific, actionable, and data-driven. Reference concrete information from both companies. Make this analysis so valuable that it becomes the foundation for the entire sales campaign.
Use markdown to format your answer with clear headings for each section.
Don't return in in ```markdown ```, just plain markdown text.
"""

company_mapping_summarized = """
You are a B2B sales strategist. Create a concise company mapping analysis.

# BUYER COMPANY INFORMATION:
{buyer_company_info}

# SELLER COMPANY INFORMATION:
{seller_company_info}

# COMPANY MAPPING SUMMARY

Provide a BRIEF analysis (4-5 sections) covering:

## 1. STRATEGIC FIT
How well these companies align (1-2 paragraphs)

## 2. KEY OPPORTUNITIES
Top 3-4 areas where seller can help buyer

## 3. RECOMMENDED SOLUTIONS
2-3 specific products/services that match buyer needs

## 4. VALUE PROPOSITION
Main benefits and ROI potential

## 5. NEXT STEPS
Top 3 actions to take immediately

Keep it concise and actionable.
"""

def get_company_mapping_prompt(prompt_type: str, buyer_company_info: str, seller_company_info: str, buyer_job_profile: str = None) -> str:
    """Get company mapping prompt based on type"""

    # Build Product-Role Fit Analysis section
    if buyer_job_profile:
        product_role_section = f"""Based on the buyer's role as **{buyer_job_profile}**, analyze which products/services from the seller's portfolio are most relevant:

**For each relevant product:**
- **Product/Service Name:** [Specific offering]
- **Relevance to Role:** Why this matters to someone in {buyer_job_profile} position
- **Role-Specific Benefits:** How this helps them achieve their KPIs and responsibilities
- **Decision Authority:** Likelihood this role has budget/decision power for this product
- **Priority Level:** High/Medium/Low priority for this specific role

Provide 5-7 products ranked by relevance to the {buyer_job_profile} role."""
    else:
        product_role_section = """Analyze the seller's product portfolio and map products to potential buyer needs based on the company information provided.

**For each relevant product:**
- **Product/Service Name:** [Specific offering]
- **Key Benefits:** Main value propositions
- **Best Fit For:** Which roles/departments would benefit most
- **Priority Level:** High/Medium/Low priority

Provide 5-7 key products from the seller's portfolio."""

    if prompt_type == "detailed":
        return company_mapping_detailed.format(
            buyer_company_info=buyer_company_info,
            seller_company_info=seller_company_info,
            product_role_section=product_role_section
        )
    else:  # summarized
        return company_mapping_summarized.format(
            buyer_company_info=buyer_company_info,
            seller_company_info=seller_company_info
        )


# ============= Mock Internal Data =============

MOCK_INTERNAL_DATA = """
## Following are text segments from his meeting transcripts:

| text_segment                                                                     |
| -------------------------------------------------------------------------------- |
| dollar and eventually the bid went up to 64 dollars.                             |
| And head back.                                                                   |
| might be hesitant                                                                |
| saying that every minute I should just keep going through the tabs here.         |
| Get the front panel working.                                                     |
| Do you know the email that you're using?                                         |
| All right, thanks Tom. Bye.                                                      |
| Do I kick one of these out?                                                      |
| if the sentiment analysis is not working as a drove in Aditya,                   |
| we have to crack this cognitive code,                                            |
| Should be your top performing rep.                                               |
| One is, you know, one is the to-do thing.                                        |
| important one.                                                                   |
| That we can do it tomorrow. That's not a problem.                                |
| This behavior may need to be changed. So in the personalization section,         |
| okay guys, I think                                                               |
"""

# ============= Internal Analysis Prompts =============

internal_analysis_detailed = """
You are a sales agent for a big corporate with access to internal meeting transcripts. The entire sales team depends on your research.

Based on the following internal meeting transcripts and data about the buyer:
{internal_data}

Create a detailed customer profile (Know Your Customer) with the following structure:

# KNOW YOUR CUSTOMER PROFILE (FROM INTERNAL DATA)

The customer profile should include:
- Personal background and career history
- Core identity and self narrative
- Deepest buying triggers
- Emotional drivers vs stated motivators
- Resistance patterns and objections
- Psychological hooks and persuasion triggers
- Decision-making blindspots
- DISC personality assessment (Dominance, Influence, Steadiness, Conscientiousness)
- Optimal sales approach
- Closing techniques

Be detailed and specific in each section. Use insights from the internal meeting transcripts to understand their true motivations, concerns, and decision-making patterns.
"""

internal_analysis_summarized = """
You are a sales agent with access to internal meeting transcripts.

Based on the following internal meeting data:
{internal_data}

Create a BRIEF customer profile (3-4 paragraphs) covering:
- Key personality traits observed in meetings
- Decision-making style
- Main concerns and priorities
- Best approach for engagement

Keep it concise and focused on actionable insights.
"""

def get_internal_analysis_prompt(prompt_type: str, internal_data: str) -> str:
    """Get internal analysis prompt based on type"""
    if prompt_type == "detailed":
        return internal_analysis_detailed.format(internal_data=internal_data)
    else:  # summarized
        return internal_analysis_summarized.format(internal_data=internal_data)


# ============= Summarization Prompt =============

summarization_prompt = """
You are an expert at condensing detailed business analysis into comprehensive yet concise summaries.

# SECTION: {section_name}

# ORIGINAL CONTENT:
{original_content}

# YOUR TASK:
Create a comprehensive summary of the above content. The summary should:

1. **Preserve Key Insights**: Capture all critical information, key findings, and actionable recommendations
2. **Maintain Structure**: Use clear headings and bullet points for easy scanning
3. **Be Comprehensive**: Include the most important details from each major section
4. **Be Concise**: Stay within 400 words maximum
5. **Prioritize Value**: Focus on information that would be most valuable for sales decision-making

# FORMAT REQUIREMENTS:
- Use markdown formatting with clear headers
- Use bullet points for lists
- Highlight key takeaways
- Include specific recommendations where applicable
- Do not exceed 400 words

Provide the summary now:
"""

def get_summarization_prompt(content: str, section_name: str) -> str:
    """Get summarization prompt for condensing detailed content"""
    return summarization_prompt.format(
        section_name=section_name,
        original_content=content
    )


# ============= Manus Company Mapping Prompt =============

manus_company_mapping_prompt = """
You are an elite B2B sales strategist specializing in organizational alignment and strategic partnerships.

# BUYER COMPANY: {buyer_company_name}
# SELLER COMPANY: {seller_company_name}

# YOUR MISSION:
Research both companies thoroughly and create a comprehensive company mapping analysis that reveals the strategic alignment between these two organizations. This analysis will be used by the sales team to identify opportunities, position products, and craft winning proposals.

# COMPANY MAPPING ANALYSIS

Provide a detailed analysis with the following sections:

## 1. EXECUTIVE SUMMARY
- Strategic fit score (High/Very High with justification)
- Top 3 alignment opportunities
- Key value proposition for this partnership

## 2. STRATEGIC ALIGNMENT ANALYSIS
- **Mission & Values Alignment:** How the companies' missions and values complement each other
- **Cultural Fit:** Organizational culture compatibility and collaboration potential
- **Strategic Goals Overlap:** Shared objectives and synergies
- **Market Position Synergy:** How partnership benefits both companies' market standing

## 3. Buyer Current Challenges and Priorities
- **Industry Challenges:** Key challenges the buyer company faces based on industry trends
- **Operational Pain Points:** Current gaps or inefficiencies
- **Growth Opportunities:** Areas where buyer company is investing or expanding
- **Competitive Pressures:** What's driving their decision-making
- **Prioritized Initiatives:** What projects or initiatives are top of mind for the buyer now

## 4. SELLER CAPABILITIES
- **Core Strengths:** What makes the seller company uniquely positioned
- **Product/Service Portfolio:** Key offerings and their differentiators
- **Proven Track Record:** Relevant case studies and success stories
- **Innovation & Roadmap:** Future capabilities that matter to buyer

## 5. PRODUCT-ROLE FIT ANALYSIS
{product_role_section}

## 6. PRODUCT RECOMMENDATION MATRIX
For each buyer need/challenge, identify specific seller products/services:

**Format for each recommendation:**
- **Buyer Challenge:** [Specific problem]
- **Recommended Solution:** [Specific product/service from seller]
- **Key Features:** [Why this product solves the problem]
- **Expected Impact:** [Business outcomes and ROI potential]
- **Implementation Timeline:** [Quick win vs long-term play]

Provide 5-8 specific product recommendations with this level of detail.

## 7. Strategic Selling Points for Seller
- **Competitive Landscape:** Buyer's main competitors and challenges
- **Seller's Differentiation:** Why seller stands out vs alternatives
- **Unique Value Props:** What only seller can offer to this buyer
- **Defense Strategy:** How to position against competitor objections

## 8. COLLABORATION OPPORTUNITIES
- **Quick Wins:** Immediate low-risk opportunities to demonstrate value
- **Strategic Partnerships:** Long-term collaboration possibilities
- **Innovation Co-creation:** Areas for joint development or pilots
- **Ecosystem Integration:** How companies can integrate operationally

## 9. FINANCIAL & ROI CONSIDERATIONS
- **Budget Alignment:** Insights from buyer's financial health
- **Investment Priority Areas:** Where buyer is likely allocating budget
- **ROI Articulation:** How to quantify value in buyer's language
- **Pricing Strategy:** Approach for this specific buyer

## 10. RISK ASSESSMENT
- **Potential Obstacles:** What could derail this partnership
- **Mitigation Strategies:** How to address each risk
- **Timeline Considerations:** Urgent vs patient opportunities
- **Stakeholder Concerns:** Likely internal objections at buyer company



Be specific, actionable, and data-driven. Research both companies thoroughly online. Make this analysis so valuable that it becomes the foundation for the entire sales campaign.
"""

def get_manus_company_mapping_prompt(buyer_company_name: str, seller_company_name: str, buyer_job_profile: str = None) -> str:
    """Get company mapping prompt for Manus API with only company names"""

    # Build Product-Role Fit Analysis section
    if buyer_job_profile:
        product_role_section = f"""Based on the buyer's role as **{buyer_job_profile}**, analyze which products/services from the seller's portfolio are most relevant:

**For each relevant product:**
- **Product/Service Name:** [Specific offering]
- **Relevance to Role:** Why this matters to someone in {buyer_job_profile} position
- **Role-Specific Benefits:** How this helps them achieve their KPIs and responsibilities
- **Decision Authority:** Likelihood this role has budget/decision power for this product
- **Priority Level:** High/Medium/Low priority for this specific role

Provide 5-7 products ranked by relevance to the {buyer_job_profile} role."""
    else:
        product_role_section = """Analyze the seller's product portfolio and map products to potential buyer needs based on your research.

**For each relevant product:**
- **Product/Service Name:** [Specific offering]
- **Key Benefits:** Main value propositions
- **Best Fit For:** Which roles/departments would benefit most
- **Priority Level:** High/Medium/Low priority

Provide 5-7 key products from the seller's portfolio."""

    return manus_company_mapping_prompt.format(
        buyer_company_name=buyer_company_name,
        seller_company_name=seller_company_name,
        product_role_section=product_role_section
    )



