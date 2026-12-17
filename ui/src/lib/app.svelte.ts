import { call, errText } from './bridge';
import type { Bootstrap, GhUser, LocalInfo, LocalRepo, RecentRepo, RepoSummary } from './types';

export type RepoTab = 'code' | 'issues' | 'pulls';

export type Route =
  | { name: 'home' }
  | {
      name: 'repo';
      owner: string;
      repo: string;
      tab: RepoTab;
      path?: string;
      branch?: string;
      issue?: number;
      pull?: number;
    }
  | { name: 'local'; path: string; label?: string };

export type Modal =
  | { type: 'add-repo' }
  | { type: 'settings' }
  | { type: 'palette' }
  | { type: 'new-issue'; owner: string; repo: string }
  | { type: 'new-pr'; owner: string; repo: string; head: string; base: string }
  | null;

export interface Toast {
  id: number;
  message: string;
  kind: 'info' | 'success' | 'error';
}

interface AppState {
  ready: boolean;
  bootError: string | null;
  version: string;
  user: GhUser | null;
  hasToken: boolean;
  tokenSource: string;
  authError: string | null;
  recent: RecentRepo[];
  locals: LocalRepo[];
  repoMeta: RepoSummary | null;
  route: Route;
  history: Route[];
  historyIndex: number;
  shelf: { open: boolean; path: string | null };
  modal: Modal;
  toasts: Toast[];
  theme: 'dark' | 'light';
  shelfNonce: number;
  repoRefresh: number;
}

function initialTheme(): 'dark' | 'light' {
  try {
    const saved = localStorage.getItem('hublite-theme');
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    /* ignore */
  }
  return 'dark';
}

export const app = $state<AppState>({
  ready: false,
  bootError: null,
  version: '0.2.0-alpha.1',
  user: null,
  hasToken: false,
  tokenSource: 'none',
  authError: null,
  recent: [],
  locals: [],
  repoMeta: null,
  route: { name: 'home' },
  history: [],
  historyIndex: -1,
  shelf: { open: false, path: null },
  modal: null,
  toasts: [],
  theme: initialTheme(),
  shelfNonce: 0,
  repoRefresh: 0,
});

let toastSeq = 0;

export function applyTheme(): void {
  document.documentElement.dataset.theme = app.theme;
  try {
    localStorage.setItem('hublite-theme', app.theme);
  } catch {
    /* ignore */
  }
}

export function toggleTheme(): void {
  app.theme = app.theme === 'dark' ? 'light' : 'dark';
  applyTheme();
}

export function toast(message: string, kind: Toast['kind'] = 'info', ms = 4500): void {
  const id = ++toastSeq;
  app.toasts = [...app.toasts, { id, message, kind }];
  window.setTimeout(() => {
    app.toasts = app.toasts.filter((t) => t.id !== id);
  }, ms);
}

export function dismissToast(id: number): void {
  app.toasts = app.toasts.filter((t) => t.id !== id);
}

export function localFor(owner: string, repo: string, localOverride?: string): LocalRepo | null {
  const full = `${owner}/${repo}`.toLowerCase();
  if (localOverride) {
    const exact = app.locals.find((l) => l.path === localOverride);
    if (exact) return exact;
  }
  return app.locals.find((l) => (l.full_name || '').toLowerCase() === full) || null;
}

export function currentLocal(route: Extract<Route, { name: 'repo' }>): LocalRepo | null {
  return localFor(route.owner, route.repo, (route as any).local);
}

function sameRoute(a: Route | undefined, b: Route): boolean {
  return !!a && JSON.stringify(a) === JSON.stringify(b);
}

export function navigate(route: Route, opts: { replace?: boolean } = {}): void {
  if (sameRoute(app.route, route)) return;
  if (opts.replace && app.historyIndex >= 0) {
    app.history[app.historyIndex] = route;
    app.history = [...app.history];
  } else {
    const next = app.history.slice(0, app.historyIndex + 1);
    next.push(route);
    if (next.length > 60) next.shift();
    app.history = next;
    app.historyIndex = next.length - 1;
  }
  app.route = route;
  app.modal = null;
  if (app.shelf.open && app.shelf.path) {
    if (route.name === 'repo') {
      const local = currentLocal(route);
      if (!local || local.path !== app.shelf.path) app.shelf.open = false;
    } else {
      // The shelf only makes sense beside a GitHub repository page. Local-only
      // repositories render their own full-page changes view.
      app.shelf.open = false;
    }
  }
}

export function back(): void {
  if (app.historyIndex <= 0) return;
  app.historyIndex -= 1;
  app.route = app.history[app.historyIndex];
  app.modal = null;
}

export function forward(): void {
  if (app.historyIndex >= app.history.length - 1) return;
  app.historyIndex += 1;
  app.route = app.history[app.historyIndex];
  app.modal = null;
}

export function openHome(): void {
  navigate({ name: 'home' });
}

export function openRepo(owner: string, repo: string, extra: Record<string, any> = {}): void {
  navigate({ name: 'repo', owner, repo, tab: 'code', ...extra });
}

export function openRepoFromWork(owner: string, repo: string, isPull: boolean, number: number): void {
  navigate({ name: 'repo', owner, repo, tab: isPull ? 'pulls' : 'issues', ...(isPull ? { pull: number } : { issue: number }) });
}

export function openShelf(path: string): void {
  // LocalView already embeds the full changes panel, so a shelf would cover it.
  if (app.route.name === 'local' && app.route.path === path) {
    app.shelf = { ...app.shelf, open: false };
    return;
  }
  app.shelf = { open: true, path };
}

export function closeShelf(): void {
  app.shelf = { ...app.shelf, open: false };
}

export function setModal(modal: Modal): void {
  app.modal = modal;
}

export function closeModal(): void {
  app.modal = null;
}

export function applyBootstrap(data: Bootstrap): void {
  app.version = data.version || app.version;
  app.user = data.user;
  app.hasToken = data.hasToken;
  app.tokenSource = data.tokenSource;
  app.authError = data.authError || null;
  app.recent = data.recent || [];
  app.locals = data.locals || [];
}

export async function refreshBootstrap(): Promise<void> {
  const data = await call<Bootstrap>('app.bootstrap');
  applyBootstrap(data);
}

export async function bootstrapApp(): Promise<void> {
  applyTheme();
  try {
    await refreshBootstrap();
  } catch (err) {
    app.bootError = errText(err);
  } finally {
    app.ready = true;
  }
  if (app.history.length === 0) {
    app.route = { name: 'home' };
    app.history = [app.route];
    app.historyIndex = 0;
  }
}

export function notifyGitChanged(): void {
  window.dispatchEvent(new CustomEvent('hublite:git-changed'));
}

export function notifyPullsChanged(): void {
  window.dispatchEvent(new CustomEvent('hublite:pulls-changed'));
}

export function notifyIssuesChanged(): void {
  window.dispatchEvent(new CustomEvent('hublite:issues-changed'));
}

export async function openLocalFolder(): Promise<void> {
  try {
    const picked = await call<string | null>('dialog.pick_folder', { title: 'Open a local git repository' });
    if (!picked) return;
    const info = await call<LocalInfo>('local.open', { path: picked });
    await refreshBootstrap();
    app.modal = null;
    if (info.full_name && info.owner && info.repo) {
      toast(`Opened ${info.full_name} locally.`, 'success');
      navigate({ name: 'repo', owner: info.owner, repo: info.repo, tab: 'code' });
    } else {
      toast(`Opened local repository ${info.name}.`, 'success');
      navigate({ name: 'local', path: info.path, label: info.name });
      openShelf(info.path);
    }
  } catch (err) {
    toast(errText(err), 'error');
  }
}

export async function cloneRepo(owner: string, repo: string): Promise<void> {
  try {
    const parent = await call<string | null>('dialog.pick_folder', { title: `Choose where to clone ${owner}/${repo}` });
    if (!parent) return;
    const dest = `${parent.replace(/\/+$/, '')}/${repo}`;
    toast(`Cloning ${owner}/${repo}…`, 'info');
    const info = await call<LocalInfo>('local.clone', { owner, repo, dest });
    await refreshBootstrap();
    toast(`Cloned to ${info.path}`, 'success');
    navigate({ name: 'repo', owner, repo, tab: 'code' });
  } catch (err) {
    toast(errText(err), 'error');
  }
}

export function openAddRepo(): void {
  app.modal = { type: 'add-repo' };
}

export function openSettings(): void {
  app.modal = { type: 'settings' };
}

export function openPalette(): void {
  app.modal = { type: 'palette' };
}

export async function onAuthChanged(data: Bootstrap): Promise<void> {
  applyBootstrap(data);
  window.dispatchEvent(new CustomEvent('hublite:auth-changed'));
}
