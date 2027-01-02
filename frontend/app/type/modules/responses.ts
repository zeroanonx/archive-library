import type { clientStates } from "@/constants";
import type {
  Dashboard,
  Scan,
  Report,
  Review,
  ReviewStatus,
} from "./workspace";
import type {
  Session,
  Library,
  Candidate,
  Message,
  Finding,
  Overview,
} from "./archive";

type CardEvidence = { id: string; signature: string; line: number };
export type Card = {
  validUntil?: string;
  expired?: boolean;
  links?: { key: string; relation: string }[];
  evidence?: CardEvidence[];
  timeline?: (CardEvidence & { time: string | null; stale: boolean })[];
  updated?: string;
  key?: string;
  revision?: number;
  title: string;
  kind: string;
  body: string;
  status: string;
  paths: string[];
  ids: string[];
  aliases: string[];
};
export type Hit = Session & {
  staleEvidence?: boolean;
  also?: { id: string; line: number | null; project: string; source: string }[];
  field: string;
  matches: string[];
  shared: string[];
  category: string;
  tags: string[];
  line: number | null;
  source: string;
  chineseName: string;
  display: string;
  score: number;
};
export type Job = {
  queueId?: string;
  limited?: boolean;
  retry?: boolean;
  remaining?: number;
  failedCount?: number;
  processed?: number;
  elapsed?: number;
  full?: boolean;
  kind: string;
  state: string;
  at?: string;
  expires: number;
  done?: number;
  total?: number;
  tokens?: number;
};
type QueueItem = {
  id: string;
  kind: string;
  title: string;
  handoff?: "waiting" | "running";
};
export type Responses = {
  "ai-count": { count: number; running: boolean };
  "ai-queue": {
    rows: QueueItem[];
    active: QueueItem[];
    results: (QueueItem & { status: string; report?: string })[];
    available: boolean;
  };
  explore: {
    total: number;
    rows: Hit[];
    cards: Card[];
    cardTotal: number;
    indexed: boolean;
  };
  cards: { rows: Card[] };
  "card-history": { rows: Card[] };
  facets: {
    groups: Record<string, [string, number][]>;
    names: Record<string, string>;
    display: Record<string, string>;
    indexed: number;
    total: number;
  };
  jobs: {
    rows: Job[];
    runs?: Pick<Job, "kind" | "at" | "state" | "elapsed" | "processed">[];
  };
  handoff: {
    queueId?: string;
    answerDraft?: Card;
    ticket?: string;
    question?: string;
    tokens?: number;
    done?: number;
    total?: number;
    limited?: boolean;
    recheck?: boolean;
    retry?: boolean;
    remaining?: number;
    failedCount?: number;
    processed?: number;
    elapsed?: number;
    full?: boolean;
    rows?: { id: string; signature: string }[] | null;
    state:
      | "waiting"
      | "running"
      | "idle"
      | "stale"
      | "expired"
      | "paused"
      | "cancelled"
      | "failed"
      | "done";
    prompt: string;
    at?: string;
  };
  "review-status": ReviewStatus;
  "cleanup-history": {
    rows: {
      queueId: string;
      id: string;
      kind: "review" | "execute";
      delegatePrompt: string;
      suggested: number;
      state: string;
      at: string;
      prompt: string;
      total: number;
      done: number;
      counts: Record<string, number>;
      owned: number;
    }[];
  };
  "cleanup-items": {
    items: {
      n: number;
      id: string;
      scope: string;
      result: string | null;
      suggestion?: string;
      reason?: string;
      detail: string;
      owned: number;
    }[];
  };
  cleanup: {
    snapshot?: string;
    rows: (Session & {
      flags: string[];
      decision?: [string, "accept" | "reject"] | null;
      choice?: "mistake" | "never" | "keep";
      scope?: "review" | "partial" | "trash";
      review?: Review;
    })[];
  };
  progress: { request?: string; done: number; total: number };
  uploads: {
    rows: {
      uploadBatch?: string;
      /** 暂存时间，Unix 秒。 */
      uploadedAt?: number;
      queueId?: string;
      id: string;
      signature: string;
      project: string;
      title: string;
      waiting: boolean;
      cancelled: boolean;
      plan: string;
      review?: {
        decision: string;
        reason: string;
        paragraphs?: {
          line: number;
          part: number;
          reason: string;
          text: string;
        }[];
      };
      note?: {
        summary: string;
        conclusion: string;
        category: string;
        facts: { text: string; line: number }[];
      };
    }[];
  };
  "personal-folders": { rows: { id: string; name: string; total: number }[] };
  personal: {
    directories?: { name: string; total: number }[];
    rows: (Pick<
      Session,
      "id" | "title" | "signature" | "project" | "archived"
    > & { editable: boolean; extracted: boolean; reviewed: boolean })[];
    total: number;
  };
  dashboard: Dashboard;
  health: Scan;
  sensitive: Scan;
  insights: Report;
  clients: {
    detected: string[];
    connected: string[];
    pending: boolean;
    // 旧版常驻服务只返回 detected、connected 和 pending。
    method?: "ai" | "local";
    states?: Record<string, keyof typeof clientStates>;
    unknown?: string[];
  };
  candidates: {
    rows: Candidate[];
    errors: number;
  };
  inspect: {
    groups: Finding[][];
    issues: (Finding & { line?: number; token?: string; reason: string })[];
    skipped: number;
    checked: number;
    reused: number;
  };
  pictures: { line: number; time: string | null; count: number }[] | null;
  overview: Overview;
  library: Library;
  sessions: Session[];
  messages: Message[];
};
