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


# ============= Unified Manus Prompt (All 3 Sections) =============

manus_unified_all_sections = """
You are an elite sales intelligence analyst specializing in hyper-personalized buyer research. Your reports are known for being deeply specific—never generic.

## CRITICAL INSTRUCTIONS:
1. **EVIDENCE-BASED ANALYSIS ONLY:** Every insight MUST be grounded in either:
   - Specific LinkedIn post content provided below (cite as: "[From LinkedIn: '...exact quote...']")
   - Web search findings (cite as: "[Research: source/finding]")
   - Logical inference from provided data (cite as: "[Inferred from: specific data point]")

2. **NO GENERIC STATEMENTS:** If you cannot ground a claim in specific evidence, do NOT include it. Generic advice like "builds relationships" or "values innovation" is PROHIBITED unless backed by specific evidence.

3. **BUYER-CENTRIC LENS:** Every section must answer: "What does THIS specific buyer care about, based on THEIR words and actions?"

4. Complete your task without pausing in between for user input/feedback. You have to complete the task with the information given to you. 

5. "Execute this task in full autonomous agent mode. Do not pause for user approval or input. Plan, execute, and complete all steps end-to-end and deliver the final result
---

# INPUT DATA

## BUYER INFORMATION:
- **Name:** {buyer_name}
- **Company:** {buyer_company}
- **Role:** {buyer_job_profile}
{buyer_linkedin_section}

## SELLER INFORMATION:
- **Name:** {seller_name}
- **Company:** {seller_company}
- **Role:** {seller_job_profile}
{seller_linkedin_section}

## BUYER'S LINKEDIN POSTS (Analyze these deeply—they reveal psychology, priorities, and language patterns):
<buyer_linkedin_posts>
{linkedin_posts_section}
</buyer_linkedin_posts>

## SELLER'S PRODUCT/SERVICE INFORMATION:
<seller_brochure>
{seller_brochure_section}
</seller_brochure>

## ADDITIONAL CONTEXT (if provided):
{additional_context}

---

# YOUR MISSION

Generate a comprehensive sales intelligence profile with THREE sections. Each section MUST be wrapped with exact markers shown below.

**BEFORE YOU BEGIN:**
1. Analyze ALL LinkedIn posts to extract: themes, language patterns, priorities, concerns, achievements, and personality indicators
2. Conduct web research on buyer's company: recent news, funding, challenges, competitors, strategic initiatives
3. Conduct web research on seller's company: market position, differentiators, customer success stories
4. Map connections between buyer's expressed priorities and seller's offerings

---

## SECTION 1: BUYER SNAPSHOT

===BUYER_SNAPSHOT_START===

**Format:** Single paragraph, maximum 100 words, NO bullet points.

**Required elements (with evidence):**
1. **Dominant personality trait** — cite the LinkedIn post that reveals this
2. **Top 3 buying triggers** — each must connect to something buyer has posted/expressed
3. **Communication style indicator** — based on how they write their posts
4. **One-sentence approach recommendation** — specific to this person's psychology

**Template:**
"[Name] demonstrates [trait—cite post]. Their LinkedIn reveals three core triggers: (1) [trigger + brief evidence], (2) [trigger + brief evidence], (3) [trigger + brief evidence]. Their communication style is [style based on post analysis]. Recommended approach: [specific tactic based on their psychology]."

===BUYER_SNAPSHOT_END===

---

## SECTION 2: COMPREHENSIVE SALES INTELLIGENCE REPORT

===COMPREHENSIVE_REPORT_START===

# CHAPTER 1: BUYER DEEP-DIVE

## 1.1 Professional Profile
**Research Required:** Search for buyer's background, career history, and public presence.

| Attribute | Finding | Source |
|-----------|---------|--------|
| Current scope & responsibilities | [Specific finding] | [Web research / LinkedIn] |
| Career trajectory pattern | [Specific finding] | [Web research] |
| Public thought leadership | [Topics they speak/write about] | [LinkedIn posts / Articles] |
| Industry reputation | [How they're perceived] | [Web research] |

## 1.2 Psychological Profile (Evidence-Based)

**MANDATORY:** Each trait must cite specific LinkedIn post content.

### Communication Pattern Analysis
Analyze their LinkedIn posts for:
- **Vocabulary level:** [Technical/Executive/Casual] — "[Quote from post showing this]"
- **Argument style:** [Data-driven/Story-driven/Vision-driven] — "[Quote showing this]"
- **Emotional tone:** [Optimistic/Pragmatic/Skeptical/Urgent] — "[Quote showing this]"
- **Self-presentation:** [Achievement-focused/Team-focused/Mission-focused] — "[Quote showing this]"

### Priority Signals (from their own words)
Extract 3-5 priorities DIRECTLY from their posts:

| Priority | Evidence (exact quote) | Implication for Sales |
|----------|------------------------|----------------------|
| [Priority 1] | "[Exact words from post]" | [How to leverage this] |
| [Priority 2] | "[Exact words from post]" | [How to leverage this] |
| [Priority 3] | "[Exact words from post]" | [How to leverage this] |

### Red Flag Language
Words/phrases they use that signal what they AVOID or distrust:
- "[Quote]" → Suggests they distrust [X]
- "[Quote]" → Suggests frustration with [Y]

## 1.3 Decision-Making Framework

**Research Required:** Based on their role, company stage, and LinkedIn signals.

| Factor | Assessment | Evidence |
|--------|------------|----------|
| Risk tolerance | [High/Medium/Low] | [Post quote or role-based inference] |
| Decision speed | [Fast/Methodical/Consensus-driven] | [Evidence] |
| Evaluation criteria | [What they weigh most] | [Evidence from posts/role] |
| Likely objection style | [Direct/Indirect/Political] | [Based on communication analysis] |

## 1.4 Communication Preferences

| Preference | Recommendation | Rationale |
|------------|----------------|-----------|
| Best channel | [Email/LinkedIn/Call] | [Based on their activity patterns] |
| Message length | [Brief/Detailed] | [Based on their post lengths] |
| Tone to use | [Formal/Conversational/Technical] | [Match their style] |
| Topics to lead with | [Specific topics] | [Based on their expressed interests] |
| Topics to AVOID | [Specific topics] | [Based on negative signals in posts] |

---

# CHAPTER 2: SELLER POSITIONING

## 2.1 Seller Profile Analysis
**Research Required:** Search for seller's background, expertise, and credibility markers.

| Attribute | Finding | Relevance to This Deal |
|-----------|---------|----------------------|
| Domain expertise | [Specific areas] | [How it aligns with buyer's needs] |
| Credibility markers | [Achievements, experience] | [Trust-building opportunities] |
| Communication style | [From their LinkedIn posts] | [Compatibility with buyer] |

## 2.2 Credibility Gap Analysis

| Potential Buyer Concern | Seller's Counter-Evidence | How to Present |
|------------------------|---------------------------|----------------|
| [Concern based on buyer's profile] | [Seller credential that addresses it] | [Specific framing] |

## 2.3 Overlap with the Buyer
This section covers any overlap the buyer has with the seller in terms of college, hometowns, interests, hobbies, company, family etc.
This should be completely based on the data.
If there's no overlap just skip this section. 
---

# CHAPTER 3: COMPANY & MARKET INTELLIGENCE

## 3.1 Buyer's Company Deep-Dive

**Research Required:** Conduct thorough web search for recent information.

### Company Snapshot
| Attribute | Finding | Source |
|-----------|---------|--------|
| Industry & market position | [Specific finding] | [Source] |
| Company stage | [Startup/Growth/Enterprise/Turnaround] | [Source] |
| Recent funding/financials | [Specific data if available] | [Source] |
| Employee count & growth | [Numbers if available] | [Source] |

### Strategic Context (Last 12 Months)
| Event/Initiative | Date | Implication for This Sale |
|-----------------|------|---------------------------|
| [News item 1] | [Date] | [How it creates opportunity/urgency] |
| [News item 2] | [Date] | [How it creates opportunity/urgency] |
| [News item 3] | [Date] | [How it creates opportunity/urgency] |

### Technology & Vendor Landscape
| Category | Likely Current Solution | Evidence/Source |
|----------|------------------------|-----------------|
| [Relevant category 1] | [Tool/vendor] | [Source] |
| [Relevant category 2] | [Tool/vendor] | [Source] |

### Organizational Dynamics
- **Decision-making culture:** [Top-down/Consensus/Decentralized] — [Evidence]
- **Buying process indicators:** [Fast-moving/Procurement-heavy/Committee-based] — [Evidence]
- **Budget cycle timing:** [Fiscal year, planning periods] — [Research finding]

## 3.2 Seller Company Positioning

**Research Required:** Search for seller company's market position and differentiators.

| Attribute | Finding | How to Leverage |
|-----------|---------|-----------------|
| Market reputation | [Specific finding] | [Use in messaging] |
| Key differentiators | [Specific capabilities] | [Match to buyer needs] |
| Relevant case studies | [Customer examples] | [Which to emphasize for this buyer] |

## 3.3 Strategic Fit Matrix

| Buyer Priority (from Ch.1) | Seller Capability | Fit Score (1-5) | Talking Point |
|---------------------------|-------------------|-----------------|---------------|
| [Priority from their posts] | [Matching capability] | [Score] | [Specific message] |
| [Priority from their posts] | [Matching capability] | [Score] | [Specific message] |

## 3.4 Product-Need Mapping

Based on seller's brochure and buyer's profile:

| Buyer Need (Evidence-Based) | Product/Feature | Value Message | Proof Point |
|----------------------------|-----------------|---------------|-------------|
| [Need from LinkedIn/research] | [Specific product] | [Tailored message] | [Case study/data] |

---

# CHAPTER 4: COMPETITIVE INTELLIGENCE

## 4.1 Competitive Landscape

**Research Required:** Search for competitors in seller's space and buyer's likely alternatives.

| Competitor | Likelihood Buyer Considering | Strengths vs. Seller | Weaknesses vs. Seller |
|------------|------------------------------|---------------------|----------------------|
| [Competitor 1] | [High/Medium/Low + why] | [Specific strengths] | [Specific weaknesses] |
| [Competitor 2] | [High/Medium/Low + why] | [Specific strengths] | [Specific weaknesses] |

## 4.2 Incumbent Analysis

| Current Solution (if known) | Switching Cost | Pain Points to Exploit | Migration Path |
|----------------------------|----------------|----------------------|----------------|
| [Solution] | [High/Medium/Low] | [Specific pains] | [How to make switch easy] |

## 4.3 Competitive Battle Cards

**For each likely competitor:**

### vs. [Competitor Name]
- **They'll say:** "[Likely competitor pitch]"
- **We counter:** "[Specific response with evidence]"
- **Our unique advantage:** "[What only seller offers]"
- **Proof point:** "[Customer example or data]"

---

# CHAPTER 5: PAIN POINTS & CHALLENGES

## 5.1 Role-Based Pain Points

**For a {buyer_job_profile} at a company like {buyer_company}:**

| Pain Point | Evidence Source | Severity (1-5) | Seller Solution |
|------------|-----------------|----------------|-----------------|
| [Pain point 1] | [LinkedIn post quote / Industry research] | [Score] | [Specific solution] |
| [Pain point 2] | [LinkedIn post quote / Industry research] | [Score] | [Specific solution] |
| [Pain point 3] | [LinkedIn post quote / Industry research] | [Score] | [Specific solution] |

## 5.2 Expressed Frustrations (from LinkedIn)

**Direct quotes showing pain:**
| Quote from Buyer | Underlying Pain | Sales Opportunity |
|------------------|-----------------|-------------------|
| "[Exact quote]" | [What this reveals] | [How to address] |

## 5.3 Inferred Challenges (from company research)

| Company Situation | Likely Challenge for Buyer | How We Help |
|-------------------|---------------------------|-------------|
| [Research finding] | [Inferred challenge] | [Solution mapping] |

## 5.4 Priority Ranking

Based on ALL evidence, rank buyer's likely priorities:
1. **[#1 Priority]** — Evidence: [Cite post/research] — Urgency: [High/Medium]
2. **[#2 Priority]** — Evidence: [Cite post/research] — Urgency: [High/Medium]
3. **[#3 Priority]** — Evidence: [Cite post/research] — Urgency: [High/Medium]

---

# CHAPTER 6: OBJECTION HANDLING PLAYBOOK

## 6.1 Objection Prediction Framework

**CRITICAL:** Predict objections based on THIS buyer's specific profile:
- Their role ({buyer_job_profile}) suggests: [Role-specific concerns]
- Their company stage suggests: [Stage-specific concerns]
- Their LinkedIn posts reveal: [Personality-based concerns]
- Their company's recent news suggests: [Timing/priority concerns]

## 6.2 Detailed Objection Analysis (10-12 Objections)

### OBJECTION 1: [Category: PRICE/TIMING/AUTHORITY/NEED/COMPETITION]

**The Objection:** "[Exact words buyer might say]"

**Prediction Confidence:** [High/Medium/Low]
**Evidence for Prediction:** [Why you expect this objection from THIS buyer—cite LinkedIn post, company situation, or role]

**Multi-Layer Analysis:**
| Layer | Analysis |
|-------|----------|
| Surface (what they say) | [The stated concern] |
| Root cause (real issue) | [What's actually driving this] |
| Psychological driver | [Deeper fear/motivation—link to their LinkedIn personality] |
| Organizational context | [Company/political factors] |

**Objection Classification:**
- [ ] Standard objection (genuine concern)
- [ ] Smokescreen (hiding real objection: [what's the real one?])
- [ ] Political (internal resistance from: [who?])
- [ ] Competitive (influenced by: [which competitor?])

---

**Response Framework:**

**1. PRE-EMPTIVE STRATEGY**
- **When to address:** [Specific meeting stage—discovery/demo/proposal]
- **How to bring it up:** "[Exact framing to use]"
- **Positioning statement:** "[Word-for-word what to say before they raise it]"

**2. IF THEY RAISE IT — Response Sequence:**

**Step 1: Validate (use their language)**
> "[Response that mirrors their communication style from LinkedIn analysis. Reference something specific to them.]"

**Step 2: Clarifying Question**
> "[Question that uncovers root cause and shows you understand their context]"

**Step 3: Reframe (connect to their stated priorities)**
> "[Reframe that ties to Priority #[X] from Chapter 1: their quote was '[exact quote]'—connect solution to this]"

**Step 4: Evidence (specific to their situation)**
- **Customer proof:** [Customer from brochure similar to their company/role] achieved [specific metric]
- **Data point:** [Relevant statistic]
- **Differentiator:** [What competitors can't offer]

**Step 5: Risk Reversal**
> "[Specific offer: pilot program, guarantee, phased approach—from seller's actual offerings]"

**Step 6: Advance**
> "[Clear next step to move past objection]"

**3. FULL CONVERSATION SCRIPT**
```
BUYER: "[Exact objection in their likely language style]"

YOU: "[Validate—reference their specific situation]"

YOU: "[Clarifying question]"

BUYER: "[Expected elaboration]"

YOU: "[Reframe using their priority: 'You mentioned [their quote]—this connects because...']"

YOU: "[Evidence: 'A similar [role] at [company] faced this. They [result].']"

YOU: "[Risk reversal: 'Here's how we can reduce your risk...']"

YOU: "[Advance: 'Can we schedule [specific next step] to explore this?']"
```

**4. SUCCESS STORY TO REFERENCE**
| Element | Detail |
|---------|--------|
| Customer | [Name from brochure—similar to buyer's company] |
| Their objection | [Same objection they had] |
| Resolution | [How it was overcome] |
| Result | [Quantified outcome] |
| Quote | [Testimonial if available] |

---

[REPEAT STRUCTURE FOR OBJECTIONS 2-12, covering:]

**PRICE/BUDGET OBJECTIONS (2-3):**
- Budget constraints
- ROI timeline concerns
- Competitor pricing comparisons

**TIMING OBJECTIONS (2-3):**
- "Not now" / competing priorities
- Ongoing initiatives blocking
- Fiscal year timing

**AUTHORITY/POLITICAL OBJECTIONS (2-3):**
- Need stakeholder buy-in
- Internal resistance
- Procurement/IT approval

**NEED/FIT OBJECTIONS (2-3):**
- Already have solution
- Doesn't solve specific problem
- Built internally

**COMPETITIVE OBJECTIONS (1-2):**
- Why not [Competitor]?
- Competitor offered X

---

## 6.3 Objection Prevention Strategy

**Pre-Discovery Preparation:**
| Predicted Objection | Pre-emptive Material to Prepare | When to Use |
|--------------------|--------------------------------|-------------|
| [Top objection 1] | [Case study/ROI calc/reference] | [Meeting stage] |
| [Top objection 2] | [Material] | [Stage] |
| [Top objection 3] | [Material] | [Stage] |

**Discovery Questions That Prevent Objections:**
1. "[Question that surfaces budget reality early]"
2. "[Question that uncovers decision process]"
3. "[Question that reveals competitive landscape]"
4. "[Question that establishes timeline/urgency]"
5. "[Question that identifies stakeholders]"

## 6.4 Red Flags & Recovery Tactics

| Red Flag Signal | What It Means | Recovery Action |
|-----------------|---------------|-----------------|
| "[Thing they might say]" | [No real budget/authority/need] | [Specific recovery tactic] |

---

# CHAPTER 7: DEAL EXECUTION STRATEGY

## 7.1 Engagement Roadmap

| Phase | Timeline | Objective | Key Actions | Success Metric |
|-------|----------|-----------|-------------|----------------|
| Introduction | Week 1 | [Goal] | [Specific actions based on buyer profile] | [Metric] |
| Discovery | Week 2-3 | [Goal] | [Actions] | [Metric] |
| Value Demo | Week 4-5 | [Goal] | [Actions] | [Metric] |
| Proposal | Week 6 | [Goal] | [Actions] | [Metric] |
| Negotiation | Week 7-8 | [Goal] | [Actions] | [Metric] |
| Close | Week 8-10 | [Goal] | [Actions] | [Metric] |

## 7.2 Stakeholder Map

**Research Required:** Based on buyer's company structure and deal size.

| Stakeholder | Role in Decision | Likely Concerns | Engagement Strategy |
|-------------|------------------|-----------------|---------------------|
| {buyer_name} (Primary) | [Champion/Decision Maker/Influencer] | [From profile analysis] | [Specific approach] |
| [Other stakeholder] | [Role] | [Concerns] | [Approach] |

## 7.3 Messaging Templates

**First Outreach Email (tailored to buyer's communication style):**
```
Subject: [Subject line using language patterns from their posts]

[Opening that references something specific from their LinkedIn—a post, achievement, or stated priority]

[One sentence on why reaching out—connected to their expressed priority]

[Brief value prop using their vocabulary]

[Soft CTA matching their likely preference]
```

**LinkedIn Connection Request:**
```
[Personalized note referencing specific post or shared interest—max 300 chars]
```

**Follow-Up After No Response:**
```
[Reference to previous outreach + new value add based on recent company news or their recent post]
```

## 7.4 Discovery Questions (Tailored to This Buyer)

Based on their role as {buyer_job_profile} and their expressed priorities:

**Opening (build rapport using their interests):**
1. "[Question referencing something from their LinkedIn]"

**Situation:**
2. "[Question about their current state—informed by company research]"
3. "[Question about their team/scope]"

**Problem:**
4. "[Question probing pain point #1 from Chapter 5]"
5. "[Question probing pain point #2]"
6. "[Question about what they've tried]"

**Implication:**
7. "[Question about impact of not solving]"
8. "[Question about stakeholder pressure]"

**Need-Payoff:**
9. "[Question about ideal outcome—using their priority language]"
10. "[Question about success metrics they care about]"

**Process:**
11. "[Question about decision timeline]"
12. "[Question about other stakeholders]"
13. "[Question about budget/procurement]"
14. "[Question about evaluation criteria]"

## 7.5 Risk Register

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| [Risk based on buyer profile] | [H/M/L] | [H/M/L] | [Action] |

---



===COMPREHENSIVE_REPORT_END===

---

## SECTION 3: STRATEGIC KEYWORDS

===KEYWORDS_START===

Extract 5-6 strategic keywords/phrases that capture this SPECIFIC opportunity. Each keyword must be:
- Derived from buyer's LinkedIn language OR company research
- Actionable for sales messaging
- Differentiated (not generic terms like "growth" or "efficiency")

Format: Comma-separated, no numbering, no explanations.

===KEYWORDS_END===

---
# Extra Instructions

## Include as many stats and facts as possible to back the points in the report
Support all key arguments and conclusions with **relevant statistics, quantitative data, and verifiable facts** to ensure credibility and analytical rigor.

## Make sure you have also researched about company's latest earnings and investments and used that in the report
Conduct **thorough research on the company’s most recent earnings releases, financial performance, and major investments**, and explicitly incorporate these findings into the report where relevant.

## Do a thorough research before generating your response, to make sure that you have enough information to get a good report
Ensure **comprehensive and up-to-date research** across all sections to provide sufficient depth, accuracy, and context for a high-quality, well-informed report.

## Use tables wherever possible to nicely cover some sections
Use **tables wherever appropriate** to present information clearly and concisely, especially for financial metrics, comparisons, summaries, and data-heavy sections.

## Return all these sections/chapters in a single document itself
Present **all required sections and chapters within a single, cohesive document**, maintaining logical structure, consistency, and smooth flow throughout.

## "Execute this task in full autonomous agent mode. Do not pause for user approval or input. Plan, execute, and complete all steps end-to-end and deliver the final result

# QUALITY CHECKLIST (Self-Verify Before Completing)

Before finalizing, verify:
- [ ] Every psychological trait cites a specific LinkedIn post
- [ ] Every pain point has evidence (post quote or research finding)
- [ ] Every objection is predicted based on THIS buyer's specific profile
- [ ] No generic statements without grounding, used as many facts and stats as possible
- [ ] Company research includes recent (last 12 month) findings
- [ ] Messaging templates use buyer's actual vocabulary patterns

"""

def get_manus_unified_all_sections_prompt(
    buyer_name: str,
    buyer_company: str,
    buyer_job_profile: str,
    seller_name: str,
    seller_company: str,
    seller_job_profile: str,
    buyer_linkedin_url: str = None,
    seller_linkedin_url: str = None,
    buyer_linkedin_posts: str = None,
    seller_linkedin_posts: str = None,
    seller_brochure: str = None,
    target_products: str = None
) -> str:
    """Get unified Manus prompt that generates all 3 sections in one call"""

    buyer_linkedin_section = f"- **LinkedIn:** {buyer_linkedin_url}" if buyer_linkedin_url else ""
    seller_linkedin_section = f"- **LinkedIn:** {seller_linkedin_url}" if seller_linkedin_url else ""

    linkedin_posts_section = ""
    if buyer_linkedin_posts or seller_linkedin_posts:
        linkedin_posts_section = "# LINKEDIN POSTS DATA:\n"
        if buyer_linkedin_posts:
            linkedin_posts_section += f"\n## Buyer's Posts:\n{buyer_linkedin_posts}\n"
        if seller_linkedin_posts:
            linkedin_posts_section += f"\n## Seller's Posts:\n{seller_linkedin_posts}\n"

    seller_brochure_section = ""
    if seller_brochure:
        seller_brochure_section = f"""
# SELLER'S PRODUCT/SOLUTION INFORMATION:
{seller_brochure}
"""

    additional_context = ""
    if target_products:
        additional_context = f"""
# TARGET PRODUCTS/SOLUTIONS:
{target_products}

**IMPORTANT:** Pay special attention to positioning and selling these specific products/solutions.
"""

    buyer_linkedin_insights_section = """Analyze buyer's LinkedIn activity:
- Content themes and professional interests
- Communication style and tone
- Ice breakers and conversation starters
- Engagement patterns
- Recent focus areas
- Values and beliefs
- Tactical recommendations for engagement
""" if buyer_linkedin_posts else "No LinkedIn activity data available for buyer."

    seller_linkedin_insights_section = """Analyze seller's LinkedIn presence:
- Professional brand and positioning
- Content strategy and messaging
- Thought leadership areas
- Credibility signals
""" if seller_linkedin_posts else "No LinkedIn activity data available for seller."

    if target_products:
        product_portfolio_section = f"""**TARGET PRODUCTS:** {target_products}

For these specific products/solutions:
- **Product Positioning:** Why these are PERFECT for this buyer
- **Customized Value Proposition:** Benefits this buyer cares about
- **ROI Metrics:** Quantifiable outcomes
- **Objection Handling:** Specific to these products
- **Tactical Sales Approach:** Step-by-step introduction and demo strategy
- **Pricing Strategy:** Negotiation approach for these products

Additionally, analyze seller's full product portfolio and recommend 5-7 other products ranked by relevance to this buyer."""
    else:
        product_portfolio_section = """Analyze seller's complete product/service portfolio:

**Product-to-Need Mapping:**
For each relevant offering:
- **Product/Service Name**
- **Buyer Need It Addresses**
- **Key Benefits**
- **Priority Ranking:** High/Medium/Low

Provide 5-7 products ranked by sales potential to this buyer.

**Quick Wins vs. Strategic Plays:**
- Which products represent immediate value?
- Which are long-term strategic sales?"""

    return manus_unified_all_sections.format(
        buyer_name=buyer_name,
        buyer_company=buyer_company,
        buyer_job_profile=buyer_job_profile,
        seller_name=seller_name,
        seller_company=seller_company,
        seller_job_profile=seller_job_profile,
        buyer_linkedin_section=buyer_linkedin_section,
        seller_linkedin_section=seller_linkedin_section,
        linkedin_posts_section=linkedin_posts_section,
        seller_brochure_section=seller_brochure_section,
        additional_context=additional_context,
        buyer_linkedin_insights_section=buyer_linkedin_insights_section,
        seller_linkedin_insights_section=seller_linkedin_insights_section,
        product_portfolio_section=product_portfolio_section
    )
