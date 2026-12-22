import { ApiError, apiRequest } from "./client";
import type {
  AgentCalendar,
  AgentCheckResult,
  ConversationDetail,
  Conversations,
  AgentRun,
  ApiAssessment,
  ApiCompany,
  ApiCompanyDetail,
  ApiContact,
  ApiContactDetail,
  ApiDecision,
  ApiEvidence,
  ApiHealth,
  ApiSignal,
  ApiSignalDetail,
  AssessmentSummary,
  CheckRepliesResult,
  Meeting,
  MeetingCreate,
  MeetingList,
  BatchListItem,
  BatchResults,
  BatchStatusOut,
  CompanyResearch,
  CompanySort,
  ContactRecommendationOut,
  ContactsOverview,
  DecisionCreate,
  DraftComparison,
  DraftDetail,
  DraftLoop,
  DraftQueue,
  OutreachConfig,
  OutreachEligible,
  OutreachInsights,
  OutreachLearnings,
  OutreachOverview,
  OutreachRun,
  OutreachStatus,
  DiscoverySubmissionResult,
  Page,
  PipelineRun,
  WritingStyle,
  QualificationQueueItem,
  SignalCategory,
  SignalRun,
  SignalsOverview,
  SourceType,
  WorkflowStatus,
} from "./types";

export const api = {
  /** Resolves with the health body even when the backend answers 503 (database down). */
  health: (signal?: AbortSignal) =>
    apiRequest<ApiHealth>("/health", { signal }).catch((err) => {
      if (err instanceof ApiError && err.status === 503 && isHealth(err.details))
        return err.details;
      throw err;
    }),

  listCompanies: (
    params: {
      page?: number;
      pageSize?: number;
      search?: string;
      status?: WorkflowStatus[];
      sort?: CompanySort;
    },
    signal?: AbortSignal,
  ) =>
    apiRequest<Page<ApiCompany>>("/companies", {
      signal,
      query: {
        page: params.page,
        page_size: params.pageSize,
        search: params.search?.trim(),
        status: params.status,
        sort: params.sort,
      },
    }),

  getCompany: (id: string, signal?: AbortSignal) =>
    apiRequest<ApiCompanyDetail>(`/companies/${encodeURIComponent(id)}`, {
      signal,
    }),

  submitDiscovery: (websites: string[], sourceType: SourceType) =>
    apiRequest<DiscoverySubmissionResult>("/discovery/submit", {
      method: "POST",
      body: { websites, source_type: sourceType },
    }),

  uploadDiscoveryCsv: (file: File) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return apiRequest<DiscoverySubmissionResult>("/discovery/upload", {
      method: "POST",
      form,
    });
  },

  listBatches: (signal?: AbortSignal) =>
    apiRequest<BatchListItem[]>("/discovery", { signal, query: { limit: 10 } }),

  getBatch: (id: string, signal?: AbortSignal) =>
    apiRequest<BatchStatusOut>(`/discovery/${encodeURIComponent(id)}`, {
      signal,
    }),

  getBatchResults: (id: string, signal?: AbortSignal) =>
    apiRequest<BatchResults>(`/discovery/${encodeURIComponent(id)}/results`, {
      signal,
    }),

  retryBatch: (id: string) =>
    apiRequest<BatchStatusOut>(`/discovery/${encodeURIComponent(id)}/retry`, {
      method: "POST",
    }),

  getResearch: (id: string, signal?: AbortSignal) =>
    apiRequest<CompanyResearch>(`/companies/${encodeURIComponent(id)}/research`, { signal }),

  getAssessment: (id: string, signal?: AbortSignal) =>
    apiRequest<ApiAssessment | null>(`/companies/${encodeURIComponent(id)}/assessment`, { signal }),

  getEvidence: (id: string, signal?: AbortSignal) =>
    apiRequest<ApiEvidence[]>(`/companies/${encodeURIComponent(id)}/evidence`, {
      signal,
    }),

  getDecisions: (id: string, signal?: AbortSignal) =>
    apiRequest<ApiDecision[]>(`/companies/${encodeURIComponent(id)}/decisions`, { signal }),

  recordDecision: (id: string, body: DecisionCreate) =>
    apiRequest<ApiDecision>(`/companies/${encodeURIComponent(id)}/decisions`, {
      method: "POST",
      body,
    }),

  // ---- ICP qualification (Part 5) ----
  qualify: (id: string, reassess: boolean) =>
    apiRequest<AgentRun>(
      `/companies/${encodeURIComponent(id)}/${reassess ? "reassess" : "qualify"}`,
      { method: "POST" },
    ),

  getQualificationRun: (id: string, signal?: AbortSignal) =>
    apiRequest<AgentRun | null>(`/companies/${encodeURIComponent(id)}/qualification`, { signal }),

  listAssessments: (id: string, signal?: AbortSignal) =>
    apiRequest<AssessmentSummary[]>(`/companies/${encodeURIComponent(id)}/assessments`, { signal }),

  getAssessmentById: (id: string, assessmentId: string, signal?: AbortSignal) =>
    apiRequest<ApiAssessment>(
      `/companies/${encodeURIComponent(id)}/assessments/${encodeURIComponent(assessmentId)}`,
      { signal },
    ),

  qualificationOverview: (signal?: AbortSignal) =>
    apiRequest<QualificationQueueItem[]>("/qualification/overview", { signal }),

  // ---- Buying signals (Part 6) ----
  analyzeSignals: (id: string, refresh: boolean) =>
    apiRequest<SignalRun>(
      `/companies/${encodeURIComponent(id)}/signals/${refresh ? "refresh" : "analyze"}`,
      { method: "POST" },
    ),

  getSignalRun: (id: string, signal?: AbortSignal) =>
    apiRequest<SignalRun | null>(`/companies/${encodeURIComponent(id)}/signals/analysis`, {
      signal,
    }),

  getSignals: (
    id: string,
    params: { category?: SignalCategory; includeRejected?: boolean } = {},
    signal?: AbortSignal,
  ) =>
    apiRequest<ApiSignal[]>(`/companies/${encodeURIComponent(id)}/signals`, {
      signal,
      query: {
        category: params.category,
        include_rejected: params.includeRejected ? "true" : undefined,
      },
    }),

  getSignal: (id: string, signalId: string, signal?: AbortSignal) =>
    apiRequest<ApiSignalDetail>(
      `/companies/${encodeURIComponent(id)}/signals/${encodeURIComponent(signalId)}`,
      { signal },
    ),

  signalsOverview: (category?: SignalCategory, signal?: AbortSignal) =>
    apiRequest<SignalsOverview>("/signals/overview", { signal, query: { category } }),

  // ---- Contact intelligence (Part 7) ----
  discoverContacts: (id: string) =>
    apiRequest<SignalRun>(`/companies/${encodeURIComponent(id)}/contacts/discover`, {
      method: "POST",
    }),

  getContactRun: (id: string, signal?: AbortSignal) =>
    apiRequest<SignalRun | null>(`/companies/${encodeURIComponent(id)}/contacts/discovery`, {
      signal,
    }),

  getContacts: (id: string, signal?: AbortSignal) =>
    apiRequest<ApiContact[]>(`/companies/${encodeURIComponent(id)}/contacts`, { signal }),

  getContact: (id: string, contactId: string, signal?: AbortSignal) =>
    apiRequest<ApiContactDetail>(
      `/companies/${encodeURIComponent(id)}/contacts/${encodeURIComponent(contactId)}`,
      { signal },
    ),

  getRecommendedContact: (id: string, signal?: AbortSignal) =>
    apiRequest<ContactRecommendationOut>(
      `/companies/${encodeURIComponent(id)}/contacts/recommended`,
      { signal },
    ),

  verifyEmail: (contactId: string, force = false) =>
    apiRequest<ApiContactDetail>(`/contacts/${encodeURIComponent(contactId)}/verify-email`, {
      method: "POST",
      body: { force },
    }),

  findEmail: (contactId: string) =>
    apiRequest<ApiContactDetail>(`/contacts/${encodeURIComponent(contactId)}/find-email`, {
      method: "POST",
    }),

  contactsOverview: (signal?: AbortSignal) =>
    apiRequest<ContactsOverview>("/contacts/overview", { signal }),

  // ---- Part 8 — outreach review
  generateDraft: (companyId: string, instructions?: string) =>
    apiRequest<OutreachRun>(`/companies/${companyId}/outreach/drafts/generate`, {
      method: "POST",
      body: instructions?.trim() ? { instructions: instructions.trim() } : {},
    }),
  getDraftingRun: (companyId: string, signal?: AbortSignal) =>
    apiRequest<OutreachRun | null>(`/companies/${companyId}/outreach/drafting`, { signal }),
  companyDrafts: (companyId: string, signal?: AbortSignal) =>
    apiRequest<DraftQueue>(`/companies/${companyId}/outreach/drafts`, { signal }),
  outreachQueue: (params: { status?: OutreachStatus; q?: string }, signal?: AbortSignal) =>
    apiRequest<DraftQueue>("/outreach/drafts", {
      signal,
      query: { status: params.status, q: params.q?.trim() || undefined },
    }),
  outreachOverview: (signal?: AbortSignal) =>
    apiRequest<OutreachOverview>("/outreach/overview", { signal }),
  outreachEligible: (signal?: AbortSignal) =>
    apiRequest<OutreachEligible[]>("/outreach/eligible", { signal }),
  outreachConfig: (signal?: AbortSignal) =>
    apiRequest<OutreachConfig>("/outreach/config", { signal }),
  getDraft: (id: string, signal?: AbortSignal) =>
    apiRequest<DraftDetail>(`/outreach/drafts/${id}`, { signal }),
  startReview: (id: string) =>
    apiRequest<DraftDetail>(`/outreach/drafts/${id}/start-review`, { method: "POST", body: {} }),
  saveVersion: (
    id: string,
    body: { subject: string; body: string; base_version_id: string | null; note?: string },
  ) => apiRequest<DraftDetail>(`/outreach/drafts/${id}/versions`, { method: "POST", body }),
  compareDraft: (id: string, versionId: string | null, signal?: AbortSignal) =>
    apiRequest<DraftComparison>(`/outreach/drafts/${id}/compare`, {
      signal,
      query: { version_id: versionId ?? undefined },
    }),
  approveDraft: (id: string, versionId: string | null, comment?: string) =>
    apiRequest<DraftDetail>(`/outreach/drafts/${id}/approve`, {
      method: "POST",
      body: { version_id: versionId, comment: comment || null },
    }),
  rejectDraft: (id: string, reason: string) =>
    apiRequest<DraftDetail>(`/outreach/drafts/${id}/reject`, { method: "POST", body: { reason } }),
  reopenDraft: (id: string) =>
    apiRequest<DraftDetail>(`/outreach/drafts/${id}/reopen`, { method: "POST", body: {} }),
  sendTestDraft: (
    id: string,
    input: { subject: string; body: string; base_version_id: string | null; to: string },
  ) =>
    apiRequest<DraftDetail>(`/outreach/drafts/${id}/send-test`, {
      method: "POST",
      body: { ...input, confirm: true },
    }),
  outreachInsights: (signal?: AbortSignal) =>
    apiRequest<OutreachInsights>("/outreach/insights", { signal }),
  outreachLearnings: (signal?: AbortSignal) =>
    apiRequest<OutreachLearnings>("/outreach/learnings", { signal }),
  draftLoop: (id: string, signal?: AbortSignal) =>
    apiRequest<DraftLoop>(`/outreach/drafts/${id}/loop`, { signal }),
  sendDraft: (id: string, versionId: string | null) =>
    apiRequest<DraftDetail>(`/outreach/drafts/${id}/send`, {
      method: "POST",
      body: { version_id: versionId, confirm: true },
    }),

  // ---- Meetings
  meetings: (signal?: AbortSignal) => apiRequest<MeetingList>("/meetings", { signal }),
  bookMeeting: (body: MeetingCreate) => apiRequest<Meeting>("/meetings", { method: "POST", body }),
  checkMeetingReplies: (meetingId?: string) =>
    apiRequest<CheckRepliesResult>(
      meetingId
        ? `/meetings/${encodeURIComponent(meetingId)}/check-replies`
        : "/meetings/check-replies",
      { method: "POST", body: {} },
    ),
  acceptMeetingRequest: (id: string) =>
    apiRequest<Meeting>(`/meetings/requests/${encodeURIComponent(id)}/accept`, {
      method: "POST",
      body: {},
    }),
  ignoreMeetingRequest: (id: string) =>
    apiRequest<Meeting>(`/meetings/requests/${encodeURIComponent(id)}/ignore`, {
      method: "POST",
      body: {},
    }),

  // ---- The automatic run
  /** The website was opened: starts the first run, otherwise returns the latest one unchanged. */
  openRun: () => apiRequest<PipelineRun | null>("/runs/open", { method: "POST" }),
  latestRun: (signal?: AbortSignal) => apiRequest<PipelineRun | null>("/runs/latest", { signal }),
  startRun: () => apiRequest<PipelineRun>("/runs/start", { method: "POST" }),
  retryRun: () => apiRequest<PipelineRun>("/runs/retry", { method: "POST" }),
  draftFeedback: (id: string, message: string) =>
    apiRequest<{ action: "approve" | "change" | "unclear"; result: string }>(
      `/outreach/drafts/${encodeURIComponent(id)}/feedback`,
      { method: "POST", body: { message }, timeoutMs: 90_000 },
    ),
  /** Learn from every email decided on since the last time. */
  learnStyle: () =>
    apiRequest<WritingStyle | null>("/outreach/style/learn", { method: "POST", timeoutMs: 90_000 }),
  /** Write an untouched draft again, in the learned style. */
  draftRestyle: (id: string) =>
    apiRequest<PipelineRun>(`/outreach/drafts/${encodeURIComponent(id)}/restyle`, {
      method: "POST",
      timeoutMs: 90_000,
    }),
  draftEdit: (id: string, edit: { subject: string; body: string; base_version: number }) =>
    apiRequest<{ disagreement: number; times_changed: number }>(
      `/outreach/drafts/${encodeURIComponent(id)}/edit`,
      { method: "POST", body: edit, timeoutMs: 40_000 },
    ),
  sendFinal: (id: string) =>
    apiRequest<DraftDetail>(`/outreach/drafts/${encodeURIComponent(id)}/send-final`, {
      method: "POST",
      body: { confirm: true },
      timeoutMs: 40_000,
    }),

  // ---- Reply agent (Outreach to Meeting)
  conversations: (signal?: AbortSignal) =>
    apiRequest<Conversations>("/agent/conversations", { signal }),
  conversation: (id: string, signal?: AbortSignal) =>
    apiRequest<ConversationDetail>(`/agent/conversations/${encodeURIComponent(id)}`, { signal }),
  runReplyAgent: () =>
    apiRequest<AgentCheckResult>("/agent/check-replies", { method: "POST", body: {} }),
  takeOverConversation: (id: string) =>
    apiRequest<ConversationDetail>(`/agent/conversations/${encodeURIComponent(id)}/take-over`, {
      method: "POST",
      body: {},
    }),
  agentCalendar: (signal?: AbortSignal) => apiRequest<AgentCalendar>("/agent/calendar", { signal }),
};

function isHealth(value: unknown): value is ApiHealth {
  return typeof value === "object" && value !== null && "database" in value && "status" in value;
}
