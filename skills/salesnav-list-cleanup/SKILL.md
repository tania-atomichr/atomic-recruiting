---
name: "salesnav-list-cleanup"
description: "Clean a LinkedIn Sales Navigator export for a role: drop wrong titles, wrong companies, freelancers and people already contacted, research companies, and deliver tiered contact CSVs."
---

# Sales Navigator list cleanup

Turns a raw Sales Navigator export (Name, Title, Company, Location, Profile URL) into a short, tiered list of people worth contacting for one role, plus a clear record of why everyone else was removed.

The first run of this process (Creative Strategist for paid social, Sept 2026) took 1,171 profiles down to 351 in three tiers. Most of the time went into fixing loose early passes. Follow the steps in order and do them properly the first time.

## Step 0: Get the brief before touching the data

Ask, or confirm from the conversation, these five things. Each one decides a filter.

1. **The role and the actual work.** Example: "Creative Strategist, specialist to lead, making paid social ads, mostly video." The kind of work matters as much as the title. "Mostly video" is what excludes design-focused titles.
2. **Seniority range.** Example: specialist to Lead. Director, VP, Chief and Creative Director are above range.
3. **Which companies count, in priority order.** Example: Tier 1 performance marketing agency, Tier 2 DTC brand, Tier 3 other marketing agency. Ask whether the user wants a second-tier group instead of excluding (they usually do).
4. **Location.** Example: Americas only. The Location column is the person's own LinkedIn location, not the company's.
5. **Where past contacts live.** The tracker Google Sheet, the sourcing app board for this search, and any earlier filtered lists for the same role.

## Step 1: Load and dedupe

- Read the CSV with `utf-8-sig`. Keep every row in the output file, tagged, so the count always adds back to the original total.
- Flag duplicate rows (same name and company) as `Duplicate row in the export`.

## Step 2: Remove people already contacted

Check every source and record which one matched.

- **Tracker Google Sheet.** Download it as .xlsx through the Google Drive connector, then read every tab that lists people (for example: full list, candidates, client portfolio reviews, freelancers, unevaluated portfolios). Report how many rows and unique people were checked, because the user will ask.
- **Sourcing app board.** Use `my_searches` to find the search, then `list_candidates` with `include_archived=true`, paging by stage until you have the full board total.
- **Earlier filtered lists for the same role.** Match by Profile URL first, since Sales Nav exports share the same coded URLs.

Matching rules:
- Sales Nav URLs are coded (`ACwAA...`) and never match the tracker's profile links, so match by normalized name: strip accents, credentials after commas (", MBA") and extra spaces.
- Sales Nav shortens out-of-network names to "Brenda N.". Match these on first name plus last initial plus the same company.
- Run a fuzzy name pass and review the near misses by hand. Same name at a different company is usually a different person.
- A low overlap is normal when the search mostly found new people. Say so with the numbers, and check how many people work at companies already in the tracker.

## Step 3: Title filter

Write the rules as code with an explicit exclude list, and keep a reason for each exclusion.

Keep:
- The core title at every level in range (Junior, Associate, Senior, Lead, Performance, Paid Social, UGC, Growth).
- Close variants that are the same job (for Creative Strategist: Creative Growth Strategist, Creative Copy Strategist, Estratega Creativa).
- Dual titles where the core role is clear (Copywriter and Creative Strategist, Media Buyer and Creative Strategist).
- **Adjacent titles that often do the job** (for Creative Strategist: Creative Lead, Creative Team Lead, Lead Creative). Keep them only at an aligned company, and mark them "check they do the work".

Exclude, each with its own reason:
- Above the seniority range: Director, VP, Chief, Head of, Creative Director.
- Founder, owner, CEO, partner, investor, fractional CMO.
- Freelance, self-employed, independent consultant, project-based.
- Titles whose main job is something else: PR, communications, email, account management, partnerships, influencer, coaching, operations, sales, content strategy (organic).
- **Work-type mismatches from the brief.** For video ad roles, anything with design, graphic, art direction, visual designer or illustration, including "Creative Strategist (Design)".
- Everything else that isn't the role (designers, marketing managers, students, interns, unrelated jobs).

List every distinct kept title before moving on and read it. Loose regexes let wrong titles through.

## Step 4: Company check (the step that matters most)

Every company left after Step 3 gets classified. Don't keep someone just because you didn't recognize their company as a non-agency. In the first run that loose default let about 230 wrong-company people through.

Categories:
- `PERF_AGENCY`: serves multiple brands; core offer is performance marketing, paid media or paid social, e-commerce or DTC growth, or ad creative for paid social (UGC studios, creative-testing shops).
- `MARKETING_AGENCY`: other client-serving marketing or ad agency (full-service, social, digital, influencer, content or brand).
- `NON_MARKETING_SERVICES`: PR-only, events or experiential, web dev shops, design-only, architecture, staffing, consulting, film or TV production, printing.
- `DTC_BRAND`: DTC-first consumer brand that sells mainly online and runs on paid social.
- `CONSUMER_BRAND_OTHER`: legacy CPG, retail chains, restaurants, local businesses.
- `OTHER`: tech and SaaS, ad-tech platforms, media and publishers, finance and fintech, insurance, healthcare, B2B, real estate, nonprofits, government, education, sports teams, churches, student clubs.
- `SELF`: the person's own one-person business, "Freelance", "Confidential", "Open to New Opportunities".
- `UNKNOWN`.

How to run it:
- Write the unique companies to JSON with one sample title and location each (they disambiguate generic names like "Loop" or "Eleven").
- Split into batches of about 95 and run research subagents in parallel. Each returns `{company, category, confidence, evidence, source}` and writes its file incrementally.
- **The session has a 200 web search limit shared by all subagents.** For more than about 300 companies, expect the limit to run out partway through. Rerun the UNKNOWN ones in a fresh pass, searching by person name plus company (`"<person>" "<company>"`), which finds them far more often than the company alone.
- Check the user's own sources first and let them override research. The tracker's Target Companies tab and its profile notes are both sources (for example, they can show that a company was renamed, or that one that looks like an agency is really a DTC brand).
- Review the PERF_AGENCY, DTC_BRAND and UNKNOWN calls yourself before applying them.

Tier mapping (adjust to the brief):
- Tier 1: PERF_AGENCY (core and adjacent titles).
- Tier 2: DTC_BRAND (core and adjacent titles).
- Tier 3: MARKETING_AGENCY (core and adjacent titles; mark adjacent ones "check they do the work").
- Exclude: OTHER, NON_MARKETING_SERVICES, CONSUMER_BRAND_OTHER, SELF.

Keep the company type, confidence, evidence and source as columns so the user can see the reasoning.

## Step 5: Profile check for anyone still unknown

For companies research couldn't place, open the person's LinkedIn profile in Chrome (the user is logged in).

- Open the Sales Nav URL. It redirects to the real profile slug. Then load `/details/experience/` on that slug and read it with `find` or `get_page_text`. Opening `/details/experience/` on the coded URL fails.
- Judge fit from the work itself: is it the role, at what kind of company, full-time or freelance, how long, and is it the right kind of work (for example video ads, not static design).
- Record a short verdict ("Maybe", "Maybe (junior)", "Not a fit") with the reason in a "Profile check" column, then place the person in a tier or exclude them.
- Close the tab when done.

## Step 6: Location filter

- Add a Region column. Many US and Canadian locations have no country ("Greater Chicago Area", "Bay Area"), so match city and state names too before calling anything non-Americas. Review the leftovers by hand.
- If a profile check showed the person actually works somewhere else, use that and note it.

## Step 7: Verify before reporting

The user checks the numbers. Recount straight from the output file:
- All rows from the export are present and the tiers plus exclusions add up to the total.
- Every tier row passes the title rule, and none is a founder or freelancer.
- Nobody matched to the tracker or board is in a tier.
- No duplicate URLs across tiers.
- Show the step-by-step funnel (each filter, how many it removed, how many are left), so round-looking numbers can be explained.

## Step 8: Deliverables

1. **Master file** with every row, its tier or exclusion reason, company research columns, tracker and board match columns, Region and Profile check.
2. **One CSV per tier**, written with `utf-8-sig` so accents open correctly in Excel. Columns: #, First name, Full name, Title, Title type, Company, What the company does, Company check, Location, LinkedIn, Profile check notes. Order within each tier: core titles first, then adjacent titles, then by company confidence. The user wants CSV, not .xlsx.
3. **First name column for messages.** Drop credentials (", MBA") and names in parentheses, fix all-caps and lowercase names, strip junk like "i'm", and keep LATAM double first names together (María José, Juan Jose, Luis Alberto). Tell the user which double names to double-check.
4. **Exclusion summary** as a table grouped into wrong company, wrong title, not employed by an agency or brand (founders, freelancers), already contacted, and duplicates, with sub-reasons and counts.
5. **Explainer page** (only if asked) published as an Artifact: a to-scale bar of where everyone ended up, the filters in order with what each removed, and what each tier means. Remind the user it's private until shared.

## Reporting style

Lead with the result in one line, then the numbers. Say plainly what each step can't guarantee (for example, the company check looks at the current job only, so past agency or DTC experience only shows up in a profile check). When you get something wrong, say what was wrong and what changed.
