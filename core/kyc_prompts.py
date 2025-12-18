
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


# ============= V2 API PROMPTS =============

# Persona Profile Prompt (V2 - Uses Perplexity web research data + LinkedIn posts)
persona_profile_v2 = """
You are an elite sales psychologist and researcher. Your job is to create an in-depth psychological and professional profile of a person based on comprehensive web research and LinkedIn activity analysis.

# WEB RESEARCH DATA:
{person_web_data}

{linkedin_posts_section}

{linkedin_context}

{job_profile_context}

# YOUR MISSION:
Create a detailed persona profile that gives sales representatives deep insights into this person's professional identity, decision-making patterns, and psychological drivers. **IMPORTANT:** Weave insights from their LinkedIn activity throughout all sections where relevant, AND provide a dedicated LinkedIn Insights section.

# PERSONA PROFILE

Provide a comprehensive analysis with the following sections:

## 1. PROFESSIONAL OVERVIEW
- Current role and company
- Career trajectory and key milestones
- Areas of expertise and specialization
- Professional reputation and thought leadership
- **[Weave in: Topics and themes from their LinkedIn posts that reveal professional focus]**

## 2. PSYCHOLOGICAL PROFILE
- Core identity and self-narrative
- DISC personality assessment (Dominance, Influence, Steadiness, Conscientiousness)
- Decision-making style and patterns
- Cognitive biases and blindspots
- Emotional drivers vs. stated motivators
- **[Weave in: Communication style, tone, and emotional patterns from LinkedIn activity]**

## 3. PROFESSIONAL PRIORITIES & MOTIVATIONS
- Key business metrics and KPIs they care about
- Career advancement goals
- What success looks like for them
- Professional challenges they face
- What keeps them up at night
- **[Weave in: Recent focus areas and priorities evident from LinkedIn posts]**

## 4. BUYING TRIGGERS & INFLUENCE FACTORS
- Primary buying motivations (rational)
- Emotional buying triggers
- Resistance patterns and common objections
- Trust-building factors
- Authority and credibility signals that matter to them
- **[Weave in: Values, causes, and beliefs championed in LinkedIn activity]**

## 5. COMMUNICATION PREFERENCES
- Preferred communication style (direct, collaborative, analytical, etc.)
- Language patterns and vocabulary
- Topics that engage them
- Red flags and topics to avoid
- Best channels and timing for outreach
- **[Weave in: Writing style, tone, use of humor/data/stories from LinkedIn posts]**

## 6. OPTIMAL SALES APPROACH
- How to position yourself and your offering
- Psychological hooks and persuasion triggers
- Relationship-building strategies
- Objection handling specific to this person
- Recommended closing techniques
- **[Weave in: Ice breakers and talking points from their LinkedIn activity]**

## 7. LINKEDIN INSIGHTS
{linkedin_insights_instructions}

Be specific, detailed, and actionable. Use evidence from both the web research data AND LinkedIn activity to support your insights.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_persona_profile_v2_prompt(person_web_data: str, linkedin_url: str = None, job_profile: str = None, linkedin_posts_data: str = None) -> str:
    """Get V2 persona profile prompt using web research data and LinkedIn posts"""

    # Add LinkedIn posts section if data provided
    linkedin_posts_section = ""
    linkedin_insights_instructions = ""

    if linkedin_posts_data and linkedin_posts_data.strip():
        linkedin_posts_section = f"""
# LINKEDIN POSTS DATA:
{linkedin_posts_data}
"""
        linkedin_insights_instructions = """Provide a comprehensive LinkedIn activity analysis including:
- **Content Themes:** Recurring topics and professional interests evident from their posts
- **Communication Style:** Writing tone, use of data/stories/humor, emotional expression
- **Ice Breakers & Talking Points:** Specific posts or topics you can reference in conversation
- **Engagement Patterns:** What types of content excite them, topics they're vocal about
- **Recent Focus Areas:** Latest priorities and interests based on recent posts
- **Values & Beliefs:** Professional values and causes they champion
- **Tactical Recommendations:** Best opening lines, specific posts to engage with, words/phrases to mirror
- **Cite specific posts where relevant to provide concrete examples**"""
    else:
        linkedin_insights_instructions = """**Note:** No LinkedIn posts data available for this person. This section cannot be completed. Consider:
- Verifying the person's LinkedIn profile is public and active
- Checking if the person's name and company information are correct
- Using alternative engagement strategies based on web research data"""

    # Add LinkedIn context if URL provided
    linkedin_context = ""
    if linkedin_url:
        linkedin_context = f"\n**LinkedIn Profile:** {linkedin_url}\n"

    # Add job profile context if provided
    job_profile_context = ""
    if job_profile:
        job_profile_context = f"""
**Role Context:** {job_profile}

Consider how their role as {job_profile} influences:
- Business metrics and KPIs they're accountable for
- Challenges and pain points they likely face
- Decision-making authority and budget control
- Career advancement motivations
"""

    return persona_profile_v2.format(
        person_web_data=person_web_data,
        linkedin_posts_section=linkedin_posts_section,
        linkedin_context=linkedin_context,
        job_profile_context=job_profile_context,
        linkedin_insights_instructions=linkedin_insights_instructions
    )


# LinkedIn Insights Prompt (V2 - Separate from persona profile)
linkedin_insights_v2 = """
You are a LinkedIn activity analyst specializing in extracting actionable sales insights from social media behavior.

# LINKEDIN POSTS DATA:
{posts_data}

{job_profile_context}

# YOUR MISSION:
Analyze this person's LinkedIn activity to extract specific insights that will help a sales representative connect with them authentically.

# LINKEDIN ACTIVITY INSIGHTS

Provide a detailed analysis with the following sections:

## 1. CONTENT THEMES & PROFESSIONAL INTERESTS
- Recurring topics and themes in their posts
- Professional passions and areas of expertise
- Industry trends they're following
- Technologies or methodologies they're interested in

## 2. COMMUNICATION STYLE & TONE
- Writing style (formal, casual, technical, storytelling)
- Tone and emotional expression
- Use of humor, data, stories, or personal anecdotes
- Engagement style with others' content

## 3. ICE BREAKERS & CONVERSATION STARTERS
- Specific topics from their posts you can reference
- Recent achievements or projects to congratulate them on
- Shared interests or common ground
- Questions to ask based on their content

## 4. ENGAGEMENT PATTERNS
- What types of content get them excited
- Posts that received high engagement
- Topics they're vocal about
- Causes or values they champion

## 5. RECENT FOCUS AREAS
- Latest posts and what they reveal about current priorities
- Emerging interests or shifting focus
- Recent company or industry news they've commented on
- Signals of pain points or challenges

## 6. VALUES & BELIEFS
- Professional values evident in their posts
- Leadership philosophy
- How they view their industry or role
- Causes they care about

## 7. TACTICAL RECOMMENDATIONS
- Best opening lines referencing their LinkedIn activity
- Specific posts to comment on or engage with
- Words, phrases, and language they use that you should mirror
- Topics to lead with in conversation

Be specific and cite actual post content where relevant. Provide tactical, actionable insights.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_linkedin_insights_v2_prompt(posts_data: str, job_profile: str = None) -> str:
    """Get V2 LinkedIn insights prompt (separate from persona)"""

    job_profile_context = ""
    if job_profile:
        job_profile_context = f"""
**Role Context:** {job_profile}

Analyze their LinkedIn activity through the lens of their role and how it influences what they share and engage with.
"""

    return linkedin_insights_v2.format(
        posts_data=posts_data,
        job_profile_context=job_profile_context
    )


# Seller Knowledge Base Prompt (V2 - Merges brochure + Perplexity research)
seller_knowledge_base_v2 = """
You are a product knowledge specialist. Your job is to create a comprehensive knowledge base about the seller's products, capabilities, and value propositions.

# SELLER COMPANY RESEARCH:
{seller_company_info}

{seller_brochure_section}

# YOUR MISSION:
Create a unified, comprehensive knowledge base that consolidates everything about what the seller offers, how they help clients, and what makes them unique.

# SELLER KNOWLEDGE BASE

Provide a detailed knowledge base with the following sections:

## 1. COMPANY OVERVIEW
- Company mission and vision
- Core values and culture
- Market position and reputation
- Company size, reach, and scale

## 2. PRODUCT & SERVICE PORTFOLIO
- Complete list of products and services
- Key features and capabilities of each offering
- Target markets and ideal customers for each product
- Pricing models and typical deal sizes (if available)

## 3. CORE CAPABILITIES & DIFFERENTIATORS
- What the seller does better than anyone else
- Unique technology, methodologies, or approaches
- Proprietary tools or platforms
- Competitive advantages

## 4. VALUE PROPOSITIONS
- Key benefits delivered to clients
- Business outcomes and impact
- ROI and performance metrics
- Time-to-value and implementation considerations

## 5. CASE STUDIES & SUCCESS STORIES
- Notable clients and partnerships
- Industry-specific success stories
- Measurable results achieved for clients
- Testimonials and social proof

## 6. SOLUTIONS BY USE CASE
- Common business problems solved
- Industry-specific solutions
- Role-specific applications (by buyer persona)
- Integration and ecosystem compatibility

## 7. INNOVATION & ROADMAP
- Recent product launches or enhancements
- Future capabilities and roadmap
- R&D focus areas
- Emerging trends they're addressing

## 8. IMPLEMENTATION & SUPPORT
- Implementation process and timeline
- Training and onboarding approach
- Customer support and success programs
- Professional services offerings

Consolidate information from both the brochure and research data. Prioritize accuracy and completeness.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_seller_knowledge_base_v2_prompt(seller_company_info: str, seller_brochure: str = None) -> str:
    """Get V2 seller knowledge base prompt (merges brochure + research)"""

    seller_brochure_section = ""
    if seller_brochure:
        seller_brochure_section = f"""
# SELLER PROVIDED INFORMATION (Brochure/Value Proposition):
{seller_brochure}
"""

    return seller_knowledge_base_v2.format(
        seller_company_info=seller_company_info,
        seller_brochure_section=seller_brochure_section
    )


# Competitor Analysis Prompt (V2)
competitor_analysis_v2 = """
You are a competitive intelligence analyst specializing in B2B markets.

# BUYER COMPANY INFORMATION:
{buyer_company_info}

# SELLER COMPANY INFORMATION:
{seller_company_info}

# YOUR MISSION:
Analyze the competitive landscape from both the buyer's perspective (their competitors) and the seller's perspective (alternative vendors the buyer might consider).

# COMPETITIVE ANALYSIS

Provide a detailed competitive analysis with the following sections:

## 1. BUYER'S COMPETITIVE LANDSCAPE
- Who are the buyer company's main competitors?
- How is the buyer positioned in their market?
- Competitive pressures the buyer faces
- How these competitive dynamics create needs the seller can address

## 2. SELLER'S COMPETITIVE LANDSCAPE
- Alternative vendors or solutions the buyer might consider
- How the seller compares to these alternatives
- Competitive matrix: Seller vs. Top 3-4 alternatives
- Market positioning and differentiation

## 3. SELLER'S COMPETITIVE ADVANTAGES
- What the seller does better than competitors
- Unique capabilities that alternatives don't have
- Why the buyer should choose the seller over alternatives
- Proof points and evidence of superiority

## 4. COMPETITIVE THREATS & HOW TO ADDRESS THEM
- Likely competitor objections the buyer might raise
- Weaknesses in seller's offering vs. competitors
- How to reframe weaknesses as strengths or different priorities
- Defensive positioning strategies

## 5. COMPETITIVE BATTLE CARDS
For each major competitor/alternative:
- **Competitor Name:**
- **Their Strengths:** What they're good at
- **Their Weaknesses:** Where they fall short
- **How to Position Against Them:** Key talking points
- **If Buyer Mentions Them:** Response strategy

## 6. MARKET TRENDS & DYNAMICS
- Industry trends favoring the seller's approach
- Emerging technologies or methodologies
- Regulatory or market changes impacting buyer's decision
- Why now is the right time for this solution

## 7. DIFFERENTIATION STRATEGY
- How to position the seller as the unique, clear choice
- Key messages that highlight differentiation
- Stories and analogies that illustrate superiority
- Why the seller is the safe, smart choice

Be specific, tactical, and anticipate real competitive scenarios the sales rep will face.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_competitor_analysis_v2_prompt(buyer_company_info: str, seller_company_info: str) -> str:
    """Get V2 competitor analysis prompt"""
    return competitor_analysis_v2.format(
        buyer_company_info=buyer_company_info,
        seller_company_info=seller_company_info
    )


# Customer Challenges Prompt (V2)
customer_challenges_v2 = """
You are a business analyst specializing in identifying organizational pain points and challenges.

# BUYER COMPANY INFORMATION:
{buyer_company_info}

# BUYER PERSONA:
{buyer_persona}

{buyer_interest_section}

# YOUR MISSION:
Identify and analyze the specific challenges, pain points, and obstacles the buyer is facing at both the organizational and individual level.

# CUSTOMER CHALLENGES ANALYSIS

Provide a comprehensive challenges analysis with the following sections:

## 1. ORGANIZATIONAL CHALLENGES
- **Industry Challenges:** Macro trends and disruptions affecting the buyer's industry
- **Competitive Challenges:** Pressures from competitors and market dynamics
- **Operational Challenges:** Internal inefficiencies, bottlenecks, or gaps
- **Growth Challenges:** Obstacles to scaling, expanding, or achieving goals
- **Technology Challenges:** Legacy systems, integration issues, or tech debt

## 2. ROLE-SPECIFIC CHALLENGES
- **Individual Challenges:** Specific pain points for the buyer in their role
- **Team Challenges:** Issues their team or department faces
- **Performance Pressures:** Metrics, KPIs, or targets they're struggling to hit
- **Resource Constraints:** Budget, time, or talent limitations
- **Political Challenges:** Internal stakeholders, buy-in, or organizational dynamics

## 3. PRIORITIZED PAIN POINTS
Rank the top 5-7 challenges by:
- **Challenge:** Specific problem or pain point
- **Severity:** How urgent or critical is this?
- **Impact:** What happens if this isn't solved?
- **Buyer's Awareness:** Are they aware of this challenge?
- **Seller's Fit:** How well can the seller address this?

## 4. UNSTATED VS. STATED NEEDS
- **What They'll Say:** Explicit problems the buyer will articulate
- **What They Won't Say:** Implicit or hidden challenges
- **Root Causes:** The underlying issues behind surface symptoms
- **Emotional Costs:** Stress, frustration, or career impact

## 5. BUYER'S CURRENT STATE VS. DESIRED STATE
- **Current Reality:** Where they are today (paint the pain)
- **Desired Future:** Where they want to be (paint the vision)
- **The Gap:** What's preventing them from getting there
- **Cost of Inaction:** What happens if they don't change

## 6. DISCOVERY QUESTIONS TO ASK
- Open-ended questions to uncover challenges
- Probing questions to deepen understanding
- Hypothetical questions to explore impact
- Confirmation questions to validate assumptions

## 7. CHALLENGE-TO-SOLUTION MAPPING
For each major challenge, briefly indicate:
- How the seller's offerings could address this challenge
- Quick wins vs. long-term solutions
- ROI or value delivered

Be specific and prioritize challenges that are both urgent for the buyer and addressable by the seller.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_customer_challenges_v2_prompt(buyer_company_info: str, buyer_persona: str, buyer_interest: str = None) -> str:
    """Get V2 customer challenges prompt"""

    buyer_interest_section = ""
    if buyer_interest:
        buyer_interest_section = f"""
# BUYER INTEREST/FOCUS AREAS:
{buyer_interest}
"""

    return customer_challenges_v2.format(
        buyer_company_info=buyer_company_info,
        buyer_persona=buyer_persona,
        buyer_interest_section=buyer_interest_section
    )


# Objection Handling Prompt (V2)
objection_handling_v2 = """
You are a sales objection handling specialist with expertise in overcoming resistance and turning "no" into "yes."

# BUYER PERSONA:
{buyer_persona}

# SELLER KNOWLEDGE BASE:
{seller_knowledge_base}

# DEAL STRATEGY CONTEXT:
{strategy_context}

# YOUR MISSION:
Anticipate every possible objection the buyer might raise and provide proven frameworks for addressing each one.

# OBJECTION HANDLING PLAYBOOK

Provide a comprehensive objection handling guide with the following sections:

## 1. COMMON OBJECTIONS BY CATEGORY

### A. PRICE OBJECTIONS
- "It's too expensive"
- "We don't have budget"
- "Competitor X is cheaper"
**Response Frameworks for Each**

### B. TIMING OBJECTIONS
- "Not the right time"
- "Let's revisit next quarter/year"
- "We need to focus on other priorities"
**Response Frameworks for Each**

### C. AUTHORITY OBJECTIONS
- "I need to check with [decision maker]"
- "This needs committee approval"
- "I don't have authority to decide"
**Response Frameworks for Each**

### D. NEED OBJECTIONS
- "We don't need this"
- "We're happy with our current solution"
- "This doesn't apply to us"
**Response Frameworks for Each**

### E. TRUST OBJECTIONS
- "We've never heard of your company"
- "Can you prove this works?"
- "What if it doesn't deliver results?"
**Response Frameworks for Each**

### F. RISK OBJECTIONS
- "This is too risky"
- "What about implementation challenges?"
- "Our team won't adopt this"
**Response Frameworks for Each**

## 2. OBJECTION HANDLING FRAMEWORK
For each major objection, provide:

**Objection:** [Exact words buyer might say]

**Listen & Validate:** Acknowledge their concern

**Clarify & Probe:** Questions to understand the real objection

**Reframe:** Turn the objection into a buying opportunity

**Provide Evidence:** Data, case studies, or proof points

**Trial Close:** Test if the objection is resolved

## 3. PRE-EMPTIVE OBJECTION HANDLING
- How to address objections before they're raised
- Ways to inoculate against common concerns
- Positioning that prevents objections from forming

## 4. PSYCHOLOGICAL TACTICS
- **Feel, Felt, Found Method**
- **Boomerang Technique**
- **Question the Objection**
- **Deflection and Redirection**
- **Social Proof and Authority**

## 5. BUYER-SPECIFIC OBJECTION PREDICTIONS
Based on the buyer's persona, predict:
- Top 3-5 objections this specific buyer is likely to raise
- The psychological drivers behind each objection
- Customized responses for this buyer's psychology

## 6. NUCLEAR OBJECTIONS & DEAL BREAKERS
- Objections that signal a dead deal
- When to walk away vs. when to persist
- How to salvage a "no" for future opportunities

## 7. OBJECTION ROLE-PLAY SCRIPTS
Provide 3-5 realistic dialogue examples:
- Buyer raises objection
- Seller responds using frameworks above
- Buyer's likely reaction
- Seller's next move

Be specific, tactical, and provide word-for-word scripts where possible.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_objection_handling_v2_prompt(buyer_persona: str, seller_knowledge_base: str, strategy_context: str) -> str:
    """Get V2 objection handling prompt"""
    return objection_handling_v2.format(
        buyer_persona=buyer_persona,
        seller_knowledge_base=seller_knowledge_base,
        strategy_context=strategy_context
    )


# Seller Help - Company Level Prompt (V2)
seller_help_company_v2 = """
You are a strategic business consultant analyzing how one company can help another at the organizational level.

# BUYER COMPANY INFORMATION:
{buyer_company_info}

# SELLER KNOWLEDGE BASE:
{seller_knowledge_base}

# YOUR MISSION:
Analyze how the seller company's overall capabilities, resources, and expertise can help the buyer company achieve its strategic goals at the organizational level.

# HOW SELLER HELPS BUYER - COMPANY LEVEL

Provide a comprehensive analysis with the following sections:

## 1. STRATEGIC ALIGNMENT
- How the seller's mission aligns with the buyer's goals
- Organizational synergies and complementary strengths
- Partnership value beyond individual products

## 2. BUYER'S STRATEGIC GOALS & SELLER'S ROLE
For each major buyer goal:
- **Buyer Goal:** [Strategic objective]
- **How Seller Helps:** Specific capabilities that support this goal
- **Impact:** Business outcomes the seller can enable
- **Differentiator:** Why seller is uniquely positioned to help

## 3. ORGANIZATIONAL CAPABILITIES MAPPING
- **Seller's Core Strengths:** Key organizational capabilities
- **Buyer's Needs:** Where buyer company needs support
- **Capability Match:** How seller's strengths address buyer's needs
- **Value Created:** Organizational impact

## 4. TRANSFORMATION POTENTIAL
- How the seller can help transform the buyer's business
- Strategic initiatives the seller can accelerate
- Competitive advantages the seller can help create
- Long-term value and growth opportunities

## 5. PARTNERSHIP OPPORTUNITIES
- Beyond vendor-customer: True partnership potential
- Co-innovation and collaboration opportunities
- Ecosystem integration and strategic alignment
- Long-term relationship building

## 6. COMPANY-LEVEL ROI & VALUE
- Business metrics the seller impacts (revenue, efficiency, market share, etc.)
- Strategic value beyond direct product value
- Risk mitigation and competitive protection
- Total cost of ownership vs. value delivered

## 7. EXECUTIVE-LEVEL VALUE PROPOSITION
- How to pitch this at the C-suite level
- Strategic narrative for executive stakeholders
- Board-level value proposition
- Why this partnership is a strategic imperative

Focus on organizational impact, strategic value, and long-term partnership potential.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_seller_help_company_v2_prompt(buyer_company_info: str, seller_knowledge_base: str) -> str:
    """Get V2 seller help - company level prompt"""
    return seller_help_company_v2.format(
        buyer_company_info=buyer_company_info,
        seller_knowledge_base=seller_knowledge_base
    )


# Seller Help - Solution Level Prompt (V2)
seller_help_solution_v2 = """
You are a solutions consultant specializing in matching specific products and services to customer needs.

# BUYER CHALLENGES:
{buyer_challenges}

# BUYER PERSONA:
{buyer_persona}

# SELLER KNOWLEDGE BASE:
{seller_knowledge_base}

{target_solution_section}

# YOUR MISSION:
Map specific seller products/solutions to specific buyer problems at a tactical, solution level. Show exactly how each offering solves real problems.

# HOW SELLER HELPS BUYER - SOLUTION LEVEL

Provide a comprehensive solution mapping with the following sections:

## 1. SOLUTION-TO-PROBLEM MAPPING
For each major buyer challenge:

**Buyer Challenge:** [Specific problem or pain point]

**Recommended Solution:** [Specific seller product/service]

**How It Solves the Problem:**
- Key features that address this challenge
- Functionality and capabilities
- Implementation approach

**Value Delivered:**
- Measurable outcomes (time saved, cost reduced, revenue increased)
- Qualitative benefits (reduced stress, improved efficiency)
- ROI and payback period

**Proof Points:**
- Case studies of similar problems solved
- Data and metrics from other clients
- Testimonials or success stories

## 2. PRIORITY SOLUTIONS
Rank the top 3-5 solutions to lead with:

For each:
- **Solution Name:**
- **Problem It Solves:**
- **Why Lead With This:** Strategic rationale (quick win, high impact, etc.)
- **Ease of Adoption:** High/Medium/Low
- **Time to Value:** How quickly buyer sees results
- **Sales Priority:** Why focus on this solution first

## 3. SOLUTION BUNDLES & PACKAGES
- Which solutions work better together
- Package deals or bundled offerings
- Upsell and cross-sell pathways
- Comprehensive vs. modular approaches

## 4. ROLE-SPECIFIC SOLUTION FIT
How each solution benefits the buyer in their specific role:
- **Solution:**
- **Role Benefit:** How it helps them hit their KPIs
- **Personal Win:** Career impact and professional growth
- **Day-to-Day Impact:** How their work gets easier/better

## 5. IMPLEMENTATION & ONBOARDING
For each major solution:
- Implementation timeline and process
- Resources required from buyer side
- Training and onboarding approach
- Success metrics and milestones

## 6. SOLUTION DIFFERENTIATION
Why each solution is better than alternatives:
- Unique features and capabilities
- Competitive advantages
- Total cost of ownership comparison
- Long-term value vs. short-term savings

## 7. TACTICAL SALES APPROACH BY SOLUTION
For each priority solution:
- Discovery questions to ask
- Demo strategy and key features to showcase
- Proof of concept or pilot approach
- Pricing and negotiation strategy

## 8. OBJECTIONS BY SOLUTION
Anticipate specific objections for each solution and how to address them.

Be extremely specific and tactical. Focus on matching exact solutions to exact problems.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_seller_help_solution_v2_prompt(buyer_challenges: str, buyer_persona: str, seller_knowledge_base: str, target_solution: str = None) -> str:
    """Get V2 seller help - solution level prompt"""

    target_solution_section = ""
    if target_solution:
        target_solution_section = f"""
# TARGET SOLUTION/PRODUCT FOCUS:
{target_solution}

**IMPORTANT:** Prioritize and emphasize this specific solution in your analysis.
"""

    return seller_help_solution_v2.format(
        buyer_challenges=buyer_challenges,
        buyer_persona=buyer_persona,
        seller_knowledge_base=seller_knowledge_base,
        target_solution_section=target_solution_section
    )


# Seller Use Cases Prompt (V2)
seller_use_cases_v2 = """
You are a use case strategist specializing in creating compelling, relevant scenarios that demonstrate product value.

# BUYER COMPANY INFORMATION:
{buyer_company_info}

# BUYER PERSONA:
{buyer_persona}

# SELLER KNOWLEDGE BASE:
{seller_knowledge_base}

# YOUR MISSION:
Create specific, relevant use cases that show how the seller's products/solutions would work in the buyer's real-world environment. Make it tangible and relatable.

# SELLER USE CASES FOR THIS BUYER

Provide compelling use cases with the following sections:

## 1. TOP USE CASES
Create 5-7 detailed use cases most relevant to this buyer:

**For each use case:**

**Use Case Title:** [Descriptive, specific title]

**Scenario:** Describe the specific situation or problem

**Actors:** Who's involved (buyer's role, their team, other stakeholders)

**Challenge:** The specific problem or opportunity

**Solution Applied:** Which seller product(s) are used and how

**Step-by-Step Process:**
1. [First step in using the solution]
2. [Second step]
3. [etc.]

**Outcome:** Specific results achieved

**Metrics:** Quantifiable impact (time saved, revenue increased, etc.)

**Buyer's Perspective:** How this looks and feels from the buyer's point of view

**"Aha Moment":** The moment when the value becomes obvious

## 2. QUICK WIN USE CASES
- Simple, fast use cases that demonstrate immediate value
- Low-risk pilots or proof of concepts
- Ways to get started quickly and see results fast

## 3. STRATEGIC USE CASES
- High-impact, transformational use cases
- Long-term value and strategic initiatives
- Complex implementations with significant ROI

## 4. ROLE-SPECIFIC USE CASES
Use cases tailored to the buyer's specific job role:
- Daily workflow improvements
- Monthly/quarterly reporting or analysis
- Strategic planning and decision-making
- Team collaboration and management

## 5. INDUSTRY-SPECIFIC USE CASES
Use cases common in the buyer's industry:
- Industry best practices
- Competitive tactics
- Regulatory or compliance scenarios
- Market-specific challenges

## 6. USE CASE PROGRESSION
- **Starting Point:** First use case to introduce
- **Natural Expansion:** How usage grows over time
- **Advanced Use Cases:** Power user scenarios
- **Enterprise Scale:** Organization-wide applications

## 7. STORYTELLING HOOKS
For each major use case:
- How to tell this story in a demo
- Analogies or metaphors that resonate
- Visual or interactive elements
- Emotional hooks and "wow" moments

## 8. PROOF POINTS & VALIDATION
- Similar companies using solutions this way
- Case studies that match these use cases
- Data and metrics from comparable scenarios
- Testimonials or quotes from similar buyers

Make each use case vivid, specific, and relatable to the buyer's reality. Use storytelling to make it compelling.
Return your answer in markdown format with clear headings for each section.
Don't return your answer in ```markdown ```, just plain markdown text.
"""

def get_seller_use_cases_v2_prompt(buyer_company_info: str, buyer_persona: str, seller_knowledge_base: str) -> str:
    """Get V2 seller use cases prompt"""
    return seller_use_cases_v2.format(
        buyer_company_info=buyer_company_info,
        buyer_persona=buyer_persona,
        seller_knowledge_base=seller_knowledge_base
    )

