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

export type Responses = {
  handoff: {
    full?: boolean;
    rows?: { id: string; signature: string }[] | null;
    state: "waiting" | "running" | "idle" | "failed" | "done";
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
