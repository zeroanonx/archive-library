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

export type Card = {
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
  full?: boolean;
  kind: string;
  state: string;
  report?: string;
  at?: string;
  expires: number;
  done?: number;
  total?: number;
  tokens?: number;
  history?: { state: string; at: string; report: string }[];
};
export type Responses = {
  explore: { total: number; rows: Hit[]; indexed: boolean };
  cards: { rows: Card[] };
  facets: {
    groups: Record<string, [string, number][]>;
    names: Record<string, string>;
    display: Record<string, string>;
    indexed: number;
    total: number;
  };
  jobs: { rows: Job[] };
  handoff: {
    done?: number;
    total?: number;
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
    report?: string;
    at?: string;
  };
  "review-status": ReviewStatus;
  cleanup: { rows: (Session & { flags: string[]; review?: Review })[] };
  progress: { request?: string; done: number; total: number };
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
