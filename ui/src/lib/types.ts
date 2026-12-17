export interface GhUser {
  login: string;
  avatar_url?: string | null;
  html_url?: string | null;
  name?: string | null;
  public_repos?: number;
}

export interface RepoOwner {
  login: string;
  avatar_url?: string | null;
}

export interface RepoSummary {
  id?: number;
  name: string;
  full_name: string;
  owner: RepoOwner;
  description: string | null;
  private: boolean;
  fork?: boolean;
  archived?: boolean;
  html_url?: string;
  default_branch: string;
  stargazers_count: number;
  forks_count: number;
  open_issues_count?: number;
  pushed_at?: string | null;
  language?: string | null;
  allow_merge_commit?: boolean;
  allow_squash_merge?: boolean;
  allow_rebase_merge?: boolean;
}

export interface RecentRepo {
  owner: string;
  name: string;
  full_name: string;
  description?: string | null;
  private?: boolean;
  default_branch?: string;
  pushed_at?: string | null;
  avatar_url?: string | null;
}

export interface LocalRepo {
  path: string;
  name: string;
  full_name: string | null;
  owner: string | null;
  repo: string | null;
  remote: string | null;
}

export interface WorkItem {
  number: number;
  title: string;
  state: string;
  draft: boolean;
  is_pull: boolean;
  user: GhUser | null;
  labels: Label[];
  comments: number;
  updated_at: string;
  created_at: string;
  html_url?: string;
  repo: { owner: string; name: string; full_name: string };
}

export interface Label {
  name: string;
  color: string;
}

export interface HomeData {
  login: string;
  review_requested: WorkItem[];
  your_pulls: WorkItem[];
  assigned_issues: WorkItem[];
  recent_repos: RepoSummary[];
  bootstrap?: Bootstrap;
}

export interface ReadmeData {
  name: string;
  path: string;
  html_url?: string;
  content: string;
}

export interface DirEntry {
  name: string;
  path: string;
  type: 'dir' | 'file';
  size: number;
  sha?: string;
}

export interface FilePayload {
  name: string;
  path: string;
  sha?: string;
  size: number;
  html_url?: string;
  download_url?: string;
  too_large: boolean;
  binary: boolean;
  is_image: boolean;
  content: string | null;
  data_url: string | null;
}

export type ContentsData = { kind: 'dir'; entries: DirEntry[] } | { kind: 'file'; file: FilePayload };

export interface RepoViewData {
  repo: RepoSummary;
  branches: string[];
  readme: ReadmeData | null;
}

export interface IssueSummary {
  number: number;
  title: string;
  state: 'open' | 'closed';
  state_reason?: string | null;
  draft: boolean;
  body: string;
  user: GhUser | null;
  labels: Label[];
  assignees: GhUser[];
  comments: number;
  created_at: string;
  updated_at: string;
  closed_at?: string | null;
  html_url?: string;
  is_pull: boolean;
}

export interface Comment {
  id: number;
  user: GhUser | null;
  body: string;
  created_at: string;
  html_url?: string;
  kind?: 'comment' | 'review';
  state?: string;
  submitted_at?: string;
}

export interface IssueDetail extends IssueSummary {
  comments_list: Comment[];
}

export interface PullSummary {
  number: number;
  title: string;
  state: 'open' | 'closed';
  draft: boolean;
  merged: boolean;
  merged_at?: string | null;
  mergeable?: boolean | null;
  mergeable_state?: string | null;
  body: string;
  user: GhUser | null;
  labels: Label[];
  created_at: string;
  updated_at: string;
  closed_at?: string | null;
  html_url?: string;
  comments: number;
  commits: number;
  additions: number;
  deletions: number;
  changed_files: number;
  head: {
    ref: string;
    sha: string;
    label: string;
    repo_full_name?: string | null;
    repo_owner?: string | null;
    repo_default_branch?: string | null;
  };
  base: {
    ref: string;
    sha: string;
    label: string;
    repo_full_name?: string | null;
  };
  requested_reviewers?: GhUser[];
}

export interface DiffLine {
  kind: 'ctx' | 'add' | 'del';
  old_no: number | null;
  new_no: number | null;
  text: string;
  no_newline?: boolean;
}

export interface DiffLineSelection {
  hunk: number;
  lines: number[];
}

export interface Hunk {
  header: string;
  old_start: number;
  old_lines: number;
  new_start: number;
  new_lines: number;
  lines: DiffLine[];
}

export interface FileDiff {
  old_path: string | null;
  new_path: string | null;
  binary: boolean;
  hunks: Hunk[];
  additions: number;
  deletions: number;
  empty?: boolean;
  truncated?: boolean;
  path?: string;
  staged?: boolean;
  untracked?: boolean;
}

export interface PRFile {
  filename: string;
  previous_filename?: string | null;
  status: string;
  additions: number;
  deletions: number;
  changes: number;
  hunks: Hunk[];
  binary: boolean;
  patch_missing?: boolean;
}

export interface CheckRun {
  name: string;
  status: string;
  conclusion: string | null;
  html_url?: string;
}

export interface ChecksSummary {
  total: number;
  passed: number;
  failed: number;
  pending: number;
  runs: CheckRun[];
}

export interface PRCommit {
  sha: string;
  short_sha: string;
  subject: string;
  author_name: string;
  author: GhUser | null;
  date?: string | null;
  html_url?: string | null;
}

export interface PullDetailData {
  pull: PullSummary;
  files: PRFile[];
  comments: Comment[];
  reviews: Comment[];
  commits?: PRCommit[];
  checks: ChecksSummary | null;
}

export interface LocalCommit {
  sha: string;
  short_sha: string;
  author: string;
  email: string;
  date: string;
  refs: string[];
  subject: string;
  body: string;
}

export interface CommitLogData {
  commits: LocalCommit[];
  has_more: boolean;
}

export interface CommitFile {
  filename: string;
  previous_filename?: string | null;
  status: string;
  additions: number;
  deletions: number;
  hunks: Hunk[];
  binary: boolean;
}

export interface CommitDetailData {
  commit: LocalCommit;
  files: CommitFile[];
  truncated: boolean;
}

export interface StashEntry {
  ref: string;
  date: string;
  message: string;
}

export interface StatusFile {
  path: string;
  orig_path: string | null;
  index_status: string;
  work_status: string;
  staged: boolean;
  unstaged: boolean;
  status: string;
  unmerged: boolean;
  untracked: boolean;
}

export interface GitStatus {
  path: string;
  branch: string;
  detached: boolean;
  has_head: boolean;
  upstream: string;
  ahead: number;
  behind: number;
  files: StatusFile[];
  dirty: boolean;
}

export interface BranchList {
  branches: { name: string; current: boolean; upstream: string }[];
  current: string;
}

export interface LocalInfo extends LocalRepo {
  status?: GitStatus;
}

export interface Bootstrap {
  version: string;
  user: GhUser | null;
  hasToken: boolean;
  tokenSource: 'environment' | 'keychain' | 'gh' | 'none' | string;
  authError?: string | null;
  recent: RecentRepo[];
  locals: LocalRepo[];
}
