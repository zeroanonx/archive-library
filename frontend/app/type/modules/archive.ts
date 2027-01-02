export type Library = {
  searches?: { name: string; filters: Record<string, string> }[];
  clients: string[];
  chooseClients: boolean;
  name: string;
  chineseNames?: Record<string, string>;
  names?: Record<string, string>;
  projectGroups: {
    path: string;
    n: number;
    paths: { path: string; clients: { source: string; n: number }[] }[];
  }[];
  projects: { path: string; n: number; personal: number }[];
};
export type Session = {
  personal?: boolean;
  aiTitle?: string;
  alias: string | null;
  pinned: number;
  starred: number;
  snippet: string | null;
  id: string;
  signature: string;
  title: string | null;
  project: string | null;
  branch: string | null;
  archived: string | null;
};
export type Message = {
  line: number;
  time: string | null;
  role: string;
  body: string;
  images?: number;
  parts?: string[];
  hidden?: number[];
  plan?: string;
};

export type Finding = Pick<
  Session,
  "id" | "title" | "alias" | "project" | "archived" | "signature"
>;
export type Candidate = Pick<
  Session,
  "id" | "title" | "project" | "signature"
> & { dismissed: boolean };
export type Overview = {
  git_install: boolean;
  directory: string;
  automatic: string[];
  sessions: number;
  messages: number;
  characters: number;
  size: number;
  trash: number;
  excluded: string[];
  backups: string[];
  logs: {
    at: string;
    refreshed: number;
    added: number;
    pending: number;
    detail: string;
  }[];
  schedule: { enabled: boolean; loaded: boolean; time: string };
};
type SourceChildren = Record<string, [string, string, number | null][]>;
export type Operation = {
  delivery?: "copy" | "queue";
  uploadBatch?: string;
  retryCancelled?: boolean;
  delegate?: boolean;
  transfer?: boolean;
  children?: SourceChildren;
  snapshot?: string;
  area?: "personal" | "public";
  skip?: number;
  q?: string;
  password?: string;
  draft?: boolean;
  accept?: boolean;
  ticket?: string;
  filters?: Record<string, string>;
  documents?: Pick<Session, "id" | "signature">[];
  content?: string;
  previous?: { id: string; signature: string };
  question?: string;
  questionScope?: { ids: string[] } | { filters: Record<string, string> };
  scope?: {
    decision?: "复核";
    project?: string;
    start?: string;
    end?: string;
    id?: string;
    signature?: string;
  };
  card?: import("./responses").Card;
  category?: string;
  tags?: string[];
  unlock?: boolean;
  expires?: number;
  full?: boolean;
  kind?: string;
  images?: { id: string; signature: string; token: string }[];
  projects?: string[];
  clients?: string[];
  source?: string;
  ids?: string[];
  id?: string;
  signature?: string;
  field?: string;
  value?: string | boolean;
  action: string;
  plan?: string;
  request?: string;
  keep?: number;
  folder?: string;
  parent?: string;
  candidate?: boolean;
  redact?: boolean;
  mode?: string;
  accent?: string;
  rows?: Pick<Session, "id" | "signature">[];
  confirm?: string;
  trash?: boolean;
  name?: string;
  chineseName?: string;
  enabled?: boolean;
  time?: string;
  project?: string;
};
export type Outcome = {
  taskIds?: string[];
  children?: SourceChildren;
  text?: string;
  messages?: [number, string][];
  next?: number | null;
  prompt?: string;
  snapshot?: string;
  id?: string;
  signature?: string;
  path?: string;
  blocked?: { id: string; reason: string }[];
  ready?: string[];
  message: string;
  failed?: { id: string; reason: string }[];
};
