import type { Finding } from "./archive";
export type Issue = { line?: number; id: string; reason: string; kind: string };
export type Scan = {
  total: number;
  rows: Issue[];
  counts: Record<string, number>;
  skipped: number;
  checked: number;
  reused: number;
};
export type Dashboard = {
  sessions: number;
  messages: number;
  characters: number;
  size: number;
  indexed: number;
  ai: { enabled: boolean; pending: number };
  issues: Issue[];
  logs: {
    at: string;
    title: string;
    id: string;
    action: string;
    result: string;
  }[];
  migrations?: string[];
  documentFolder?: boolean;
  reviewSchedule?: boolean;
  policy: { keep: number; folder: string };
};
export type Insight = Finding & {
  source: string;
  ai: boolean;
  summary: string;
  category: string;
  tags: string[];
  keywords: string[];
  conclusion: string;
  files: string[];
  aiTitle?: string;
  factsTitle?: string;
  facts: { group?: string; kind: string; text: string; line: number }[];
};
export type Report = {
  total: number;
  rows: Insight[];
  stats: Record<string, [string, number][]>;
};

export type Review = {
  retain?: string;
  analyzedAt?: string;
  duplicateOf?: string;
  originalDecision?: string;
  plan?: string;
  paragraphs?: { line: number; part: number; reason: string }[];
  decision: "保留" | "复核" | "建议清理";
  reason: string;
  confidence: number;
  flags: string[];
  engine: string;
};
export type ReviewStatus = {
  total: number;
  pending: number;
  tokens: number;
  libraryTotal?: number;
  recheckCount?: number;
};
