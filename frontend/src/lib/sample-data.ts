/**
 * SAMPLE DATA — DEMO MODE ONLY
 *
 * Every company, person, URL, signal and event in this file is fictional and
 * illustrative. Domains use the reserved `.example` TLD so they cannot be
 * mistaken for real businesses. Nothing here was produced by an AI agent.
 *
 * This is the only place sample data lives. When the backend exists, replace
 * the exports below with API calls (see `data-source.ts`) and delete this file.
 */

import type { ActivityEvent, Company, WorkflowStage } from "./types";

export const SAMPLE_COMPANIES: Company[] = [
  {
    id: "ledgerline",
    name: "Ledgerline",
    domain: "ledgerline.example",
    website: "https://ledgerline.example",
    industry: "Fintech",
    businessModel: "B2B SaaS — accounts-payable automation for mid-market finance teams",
    fundingStage: "Series B",
    headquarters: "Bengaluru, India",
    discoveredVia: "TechCrunch RSS",
    discoveredAt: "2026-12-14T08:02:00+05:30",
    icp: {
      score: 88,
      status: "qualified",
      reasons: [
        {
          criterion: "Series A–C",
          met: true,
          note: "Series B round announced in November.",
        },
        {
          criterion: "B2B software / SaaS",
          met: true,
          note: "Subscription pricing page with per-seat tiers.",
        },
        {
          criterion: "Compliance signals",
          met: true,
          note: "Trust page states SOC 2 Type II audit is in progress.",
        },
        {
          criterion: "Enterprise signals",
          met: true,
          note: "Enterprise plan lists SSO, SAML and a security review pack.",
        },
      ],
    },
    intent: "high",
    researchStatus: "complete",
    recommendedAction: "contact",
    actionRationale:
      "Audit already in progress and an enterprise tier that promises a security review pack — certification is likely blocking larger deals.",
    signals: [
      {
        category: "Compliance readiness",
        description: "SOC 2 Type II audit described as 'in progress, expected Q1'.",
        source: "Trust page",
        sourceUrl: "https://ledgerline.example/trust",
      },
      {
        category: "Security hiring",
        description: "Open role: GRC Analyst (SOC 2, ISO 27001 experience preferred).",
        source: "Careers page",
        sourceUrl: "https://ledgerline.example/careers/grc-analyst",
      },
      {
        category: "Enterprise pressure",
        description: "Enterprise plan advertises 'vendor security questionnaire support'.",
        source: "Pricing page",
        sourceUrl: "https://ledgerline.example/pricing",
      },
    ],
    evidence: [
      {
        id: "ev-ll-1",
        sourceUrl: "https://ledgerline.example/trust",
        pageTitle: "Ledgerline Trust Center",
        excerpt:
          "Our SOC 2 Type II audit is in progress and we expect our report in Q1. Request our current security overview below.",
        collectedAt: "2026-12-14T08:06:00+05:30",
        supports: "Compliance signals",
      },
      {
        id: "ev-ll-2",
        sourceUrl: "https://ledgerline.example/careers/grc-analyst",
        pageTitle: "GRC Analyst — Careers at Ledgerline",
        excerpt:
          "You will own evidence collection for our SOC 2 programme and help us prepare for ISO 27001.",
        collectedAt: "2026-12-14T08:07:00+05:30",
        supports: "Compliance signals",
      },
      {
        id: "ev-ll-3",
        sourceUrl: "https://ledgerline.example/pricing",
        pageTitle: "Pricing — Ledgerline",
        excerpt: "Enterprise: SSO/SAML, dedicated CSM, vendor security questionnaire support.",
        collectedAt: "2026-12-14T08:08:00+05:30",
        supports: "Enterprise signals",
      },
    ],
    contact: {
      name: "Priya Raman",
      title: "Head of Security",
      pocLevel: "Compliance / Security",
      email: "priya.raman@ledgerline.example",
    },
    hasDraftAwaitingApproval: true,
  },
  {
    id: "brightwire",
    name: "Brightwire",
    domain: "brightwire.example",
    website: "https://brightwire.example",
    industry: "HR Tech",
    businessModel: "B2B SaaS — employee onboarding and HR workflows",
    fundingStage: "Series C",
    headquarters: "London, UK",
    discoveredVia: "Google News RSS",
    discoveredAt: "2026-12-14T08:03:00+05:30",
    icp: {
      score: 84,
      status: "qualified",
      reasons: [
        {
          criterion: "Series A–C",
          met: true,
          note: "Series C announced in October.",
        },
        {
          criterion: "B2B software / SaaS",
          met: true,
          note: "Sells to HR teams; annual contracts.",
        },
        {
          criterion: "Compliance signals",
          met: true,
          note: "Hiring a Compliance Manager; GDPR page references 'upcoming ISO 27001'.",
        },
        {
          criterion: "Enterprise signals",
          met: true,
          note: "Customer page shows several 5,000+ employee customers.",
        },
      ],
    },
    intent: "high",
    researchStatus: "complete",
    recommendedAction: "contact",
    actionRationale:
      "Handles employee personal data for large customers and is publicly working towards ISO 27001.",
    signals: [
      {
        category: "Security hiring",
        description: "Open role: Compliance Manager, reporting to the CTO.",
        source: "Careers page",
        sourceUrl: "https://brightwire.example/careers",
      },
      {
        category: "Compliance readiness",
        description: "GDPR page mentions an ISO 27001 programme 'starting this year'.",
        source: "Legal / GDPR page",
        sourceUrl: "https://brightwire.example/legal/gdpr",
      },
      {
        category: "Funding",
        description: "Series C round to 'expand into enterprise accounts'.",
        source: "Google News",
        sourceUrl: "https://news.example/brightwire-series-c",
      },
    ],
    evidence: [
      {
        id: "ev-bw-1",
        sourceUrl: "https://brightwire.example/careers",
        pageTitle: "Careers — Brightwire",
        excerpt:
          "Compliance Manager: lead our ISO 27001 certification and own customer security questionnaires.",
        collectedAt: "2026-12-14T08:10:00+05:30",
        supports: "Compliance signals",
      },
      {
        id: "ev-bw-2",
        sourceUrl: "https://brightwire.example/customers",
        pageTitle: "Customers — Brightwire",
        excerpt: "Trusted by HR teams at organisations with more than 5,000 employees.",
        collectedAt: "2026-12-14T08:11:00+05:30",
        supports: "Enterprise signals",
      },
    ],
    contact: {
      name: "Daniel Okafor",
      title: "CTO",
      pocLevel: "CTO",
      email: "daniel@brightwire.example",
    },
    hasDraftAwaitingApproval: true,
  },
  {
    id: "northpass-data",
    name: "Northpass Data",
    domain: "northpassdata.example",
    website: "https://northpassdata.example",
    industry: "Data Infrastructure",
    businessModel: "B2B SaaS — managed data pipelines",
    fundingStage: "Series B",
    headquarters: "Pune, India",
    discoveredVia: "TechCrunch RSS",
    discoveredAt: "2026-12-15T08:01:00+05:30",
    icp: {
      score: 79,
      status: "qualified",
      reasons: [
        { criterion: "Series A–C", met: true, note: "Series B." },
        {
          criterion: "B2B software / SaaS",
          met: true,
          note: "Usage-based SaaS pricing.",
        },
        {
          criterion: "Compliance signals",
          met: true,
          note: "Already SOC 2; hiring for ISO 27001 ahead of EU expansion.",
        },
        {
          criterion: "Enterprise signals",
          met: true,
          note: "Trust page offers DPA and sub-processor list.",
        },
      ],
    },
    intent: "medium",
    researchStatus: "complete",
    recommendedAction: "contact",
    actionRationale:
      "Already SOC 2 certified, so the angle is adding ISO 27001 and GDPR for the EU push rather than a first certification.",
    signals: [
      {
        category: "Compliance readiness",
        description: "Existing SOC 2 Type II report available on request.",
        source: "Trust page",
        sourceUrl: "https://northpassdata.example/security",
      },
      {
        category: "Security hiring",
        description: "Open role: ISO 27001 Lead Implementer (EU expansion).",
        source: "Careers page",
        sourceUrl: "https://northpassdata.example/careers",
      },
    ],
    evidence: [
      {
        id: "ev-np-1",
        sourceUrl: "https://northpassdata.example/security",
        pageTitle: "Security — Northpass Data",
        excerpt: "SOC 2 Type II report available under NDA. EU data residency launching next year.",
        collectedAt: "2026-12-15T08:05:00+05:30",
        supports: "Compliance signals",
      },
    ],
    contact: {
      name: "Meera Iyer",
      title: "Head of Compliance",
      pocLevel: "Compliance / Security",
      email: "meera.iyer@northpassdata.example",
    },
    hasDraftAwaitingApproval: true,
  },
  {
    id: "cartograph-health",
    name: "Cartograph Health",
    domain: "cartographhealth.example",
    website: "https://cartographhealth.example",
    industry: "HealthTech",
    businessModel: "B2B SaaS — care-coordination platform for clinics",
    fundingStage: "Series A",
    headquarters: "Austin, USA",
    discoveredVia: "Google News RSS",
    discoveredAt: "2026-12-15T08:02:00+05:30",
    icp: {
      score: 72,
      status: "qualified",
      reasons: [
        { criterion: "Series A–C", met: true, note: "Series A." },
        {
          criterion: "B2B software / SaaS",
          met: true,
          note: "Sold to clinic networks.",
        },
        {
          criterion: "Compliance signals",
          met: true,
          note: "HIPAA page; no SOC 2 or ISO mention.",
        },
        {
          criterion: "Enterprise signals",
          met: null,
          note: "No enterprise tier visible yet.",
        },
      ],
    },
    intent: "medium",
    researchStatus: "complete",
    recommendedAction: "contact",
    actionRationale:
      "Regulated data and hospital-network buyers, but enterprise pressure is not yet visible on public pages.",
    signals: [
      {
        category: "Compliance readiness",
        description: "HIPAA statement published; no SOC 2 mentioned.",
        source: "Compliance page",
        sourceUrl: "https://cartographhealth.example/hipaa",
      },
    ],
    evidence: [
      {
        id: "ev-ch-1",
        sourceUrl: "https://cartographhealth.example/hipaa",
        pageTitle: "HIPAA — Cartograph Health",
        excerpt: "We sign BAAs with all customers and encrypt PHI at rest and in transit.",
        collectedAt: "2026-12-15T08:09:00+05:30",
        supports: "Compliance signals",
      },
    ],
    contact: {
      name: "Sam Whitaker",
      title: "CTO & Co-founder",
      pocLevel: "CTO",
      email: null,
    },
    hasDraftAwaitingApproval: false,
  },
  {
    id: "kestrel-legal",
    name: "Kestrel Legal",
    domain: "kestrellegal.example",
    website: "https://kestrellegal.example",
    industry: "LegalTech",
    businessModel: "B2B SaaS — contract review for in-house legal teams",
    fundingStage: "Series C",
    headquarters: "Singapore",
    discoveredVia: "TechCrunch RSS",
    discoveredAt: "2026-12-16T08:01:00+05:30",
    icp: {
      score: 66,
      status: "needs_review",
      reasons: [
        { criterion: "Series A–C", met: true, note: "Series C." },
        { criterion: "B2B software / SaaS", met: true, note: "Per-seat SaaS." },
        {
          criterion: "Compliance signals",
          met: true,
          note: "Trust page names a compliance automation vendor already in use.",
        },
        {
          criterion: "Enterprise signals",
          met: true,
          note: "Fortune 500 logos on homepage.",
        },
      ],
    },
    intent: "high",
    researchStatus: "complete",
    recommendedAction: "human_review",
    actionRationale:
      "Strong fit, but the trust page suggests they already use a compliance automation tool. A human should decide whether this is a displacement opportunity.",
    signals: [
      {
        category: "Enterprise pressure",
        description: "Homepage shows Fortune 500 customer logos.",
        source: "Homepage",
        sourceUrl: "https://kestrellegal.example",
      },
      {
        category: "Trust page",
        description: "Trust page powered by a third-party compliance platform.",
        source: "Trust page",
        sourceUrl: "https://kestrellegal.example/trust",
      },
    ],
    evidence: [
      {
        id: "ev-kl-1",
        sourceUrl: "https://kestrellegal.example/trust",
        pageTitle: "Trust — Kestrel Legal",
        excerpt: "Continuous compliance monitoring provided by our compliance platform partner.",
        collectedAt: "2026-12-16T08:06:00+05:30",
        supports: "Compliance signals",
      },
    ],
    contact: {
      name: "Aisha Rahman",
      title: "Chief Information Security Officer",
      pocLevel: "Compliance / Security",
      email: "aisha.rahman@kestrellegal.example",
    },
    hasDraftAwaitingApproval: false,
  },
  {
    id: "quaystack",
    name: "Quaystack",
    domain: "quaystack.example",
    website: "https://quaystack.example",
    industry: "Developer Tools",
    businessModel: "B2B SaaS — API testing platform",
    fundingStage: "Series A",
    headquarters: "Berlin, Germany",
    discoveredVia: "Google News RSS",
    discoveredAt: "2026-12-16T08:02:00+05:30",
    icp: {
      score: 54,
      status: "needs_review",
      reasons: [
        { criterion: "Series A–C", met: true, note: "Series A." },
        {
          criterion: "B2B software / SaaS",
          met: true,
          note: "Team and business plans.",
        },
        {
          criterion: "Compliance signals",
          met: null,
          note: "No trust, security or compliance page found within the page limit.",
        },
        {
          criterion: "Enterprise signals",
          met: null,
          note: "'Contact sales' tier exists but lists no security features.",
        },
      ],
    },
    intent: "unknown",
    researchStatus: "needs_evidence",
    recommendedAction: "human_review",
    actionRationale:
      "Page limit reached (4 extra pages) without enough compliance evidence — flagged for human decision as per the Components Map.",
    signals: [],
    evidence: [
      {
        id: "ev-qs-1",
        sourceUrl: "https://quaystack.example/pricing",
        pageTitle: "Pricing — Quaystack",
        excerpt: "Business: unlimited projects. Enterprise: contact sales.",
        collectedAt: "2026-12-16T08:07:00+05:30",
        supports: "Enterprise signals",
      },
    ],
    contact: null,
    hasDraftAwaitingApproval: false,
  },
  {
    id: "fernwork",
    name: "Fernwork",
    domain: "fernwork.example",
    website: "https://fernwork.example",
    industry: "Logistics",
    businessModel: "B2B SaaS — freight visibility for shippers",
    fundingStage: "Series A",
    headquarters: "Mumbai, India",
    discoveredVia: "Manual list",
    discoveredAt: "2026-12-17T08:01:00+05:30",
    icp: {
      score: null,
      status: "research_incomplete",
      reasons: [
        {
          criterion: "Series A–C",
          met: true,
          note: "Series A (from source article).",
        },
        {
          criterion: "B2B software / SaaS",
          met: null,
          note: "Homepage fetched; pricing page not yet fetched.",
        },
        {
          criterion: "Compliance signals",
          met: null,
          note: "Not yet assessed.",
        },
        {
          criterion: "Enterprise signals",
          met: null,
          note: "Not yet assessed.",
        },
      ],
    },
    intent: "unknown",
    researchStatus: "in_progress",
    recommendedAction: "research_further",
    actionRationale:
      "Only the homepage has been reviewed. Careers and trust pages are next in the research order.",
    signals: [],
    evidence: [],
    contact: null,
    hasDraftAwaitingApproval: false,
  },
  {
    id: "tallyhaus",
    name: "Tallyhaus",
    domain: "tallyhaus.example",
    website: "https://tallyhaus.example",
    industry: "Retail",
    businessModel: "Point-of-sale hardware with a consumer loyalty app",
    fundingStage: "Series B",
    headquarters: "Delhi, India",
    discoveredVia: "TechCrunch RSS",
    discoveredAt: "2026-12-17T08:02:00+05:30",
    icp: {
      score: 28,
      status: "not_qualified",
      reasons: [
        { criterion: "Series A–C", met: true, note: "Series B." },
        {
          criterion: "B2B software / SaaS",
          met: false,
          note: "Revenue is mostly hardware sales; consumer-facing app.",
        },
        {
          criterion: "Compliance signals",
          met: false,
          note: "Only a consumer privacy policy.",
        },
        {
          criterion: "Enterprise signals",
          met: false,
          note: "Sells to small retailers.",
        },
      ],
    },
    intent: "low",
    researchStatus: "complete",
    recommendedAction: "reject",
    actionRationale: "Not a B2B software company; fails the Stage 1 rubric.",
    signals: [],
    evidence: [
      {
        id: "ev-th-1",
        sourceUrl: "https://tallyhaus.example",
        pageTitle: "Tallyhaus — Smart POS for your store",
        excerpt: "Buy the Tallyhaus terminal and give your shoppers rewards in our app.",
        collectedAt: "2026-12-17T08:05:00+05:30",
        supports: "B2B software / SaaS",
      },
    ],
    contact: null,
    hasDraftAwaitingApproval: false,
  },
  {
    id: "orbitly",
    name: "Orbitly",
    domain: "orbitly.example",
    website: "https://orbitly.example",
    industry: "Marketing Analytics",
    businessModel: "B2B SaaS — attribution analytics for D2C brands",
    fundingStage: "Seed",
    headquarters: "Hyderabad, India",
    discoveredVia: "Google News RSS",
    discoveredAt: "2026-12-17T08:03:00+05:30",
    icp: {
      score: 35,
      status: "not_qualified",
      reasons: [
        { criterion: "Series A–C", met: false, note: "Seed round." },
        {
          criterion: "B2B software / SaaS",
          met: true,
          note: "Self-serve SaaS.",
        },
        { criterion: "Compliance signals", met: false, note: "None found." },
        {
          criterion: "Enterprise signals",
          met: false,
          note: "Self-serve plans only.",
        },
      ],
    },
    intent: "low",
    researchStatus: "complete",
    recommendedAction: "reject",
    actionRationale: "Pre-Series A and no enterprise motion yet. Revisit after a priced round.",
    signals: [
      {
        category: "Funding",
        description: "Seed round announced.",
        source: "Google News",
        sourceUrl: "https://news.example/orbitly-seed",
      },
    ],
    evidence: [],
    contact: null,
    hasDraftAwaitingApproval: false,
  },
];

export const SAMPLE_ACTIVITY: ActivityEvent[] = [
  {
    id: "a1",
    type: "discovered",
    title: "Company discovered",
    description: "Fernwork added from a manually submitted list.",
    companyId: "fernwork",
    timestamp: "2026-12-17T08:01:00+05:30",
  },
  {
    id: "a2",
    type: "needs_evidence",
    title: "Research requires additional evidence",
    description:
      "Quaystack reached the 4-page limit without compliance evidence — flagged for review.",
    companyId: "quaystack",
    timestamp: "2026-12-16T08:12:00+05:30",
  },
  {
    id: "a3",
    type: "signal_found",
    title: "Buying signal identified",
    description: "Kestrel Legal shows Fortune 500 customers on its homepage.",
    companyId: "kestrel-legal",
    timestamp: "2026-12-16T08:06:00+05:30",
  },
  {
    id: "a4",
    type: "contact_found",
    title: "Contact discovery completed",
    description: "Head of Compliance identified at Northpass Data.",
    companyId: "northpass-data",
    timestamp: "2026-12-15T08:14:00+05:30",
  },
  {
    id: "a5",
    type: "icp_assessed",
    title: "ICP assessment completed",
    description: "Ledgerline qualified: Series B, SOC 2 audit in progress.",
    companyId: "ledgerline",
    timestamp: "2026-12-14T08:09:00+05:30",
  },
];

/** Planned workflow stages — none of these run yet. */
export const WORKFLOW_STAGES: WorkflowStage[] = [
  {
    id: "discovery",
    name: "Company Discovery",
    description:
      "Read RSS sources or a submitted list, apply the Stage 1 rubric, de-duplicate and shortlist.",
    phase: 2,
    source: "Map + Case",
  },
  {
    id: "qualification",
    name: "ICP Qualification",
    description: "Decide fit against the Stage 2 ICP rubric and record the reasoning.",
    phase: 3,
    source: "Map",
  },
  {
    id: "research",
    name: "Research",
    description:
      "Fetch homepage, then careers, trust and pricing pages (max 4 extra) until there is enough evidence.",
    phase: 4,
    source: "Map",
  },
  {
    id: "signals",
    name: "Buying Signal Analysis",
    description:
      "Identify audit readiness, enterprise pressure and security hiring, each with a cited source.",
    phase: 5,
    source: "Map + Case",
  },
  {
    id: "contacts",
    name: "Contact Discovery",
    description:
      "Find the right person using the POC hierarchy: Compliance / Security → CTO → CEO.",
    phase: 6,
    source: "Map",
  },
  {
    id: "outreach",
    name: "Outreach Preparation",
    description:
      "Draft a first email from company-specific evidence for human review. Never sent automatically.",
    phase: 7,
    source: "Case",
  },
];
