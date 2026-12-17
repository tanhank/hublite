<script lang="ts">
  import { onMount } from 'svelte';
  import {
    GitBranch, RefreshCw, Download, Upload, ArrowDownToLine, Plus, Minus, FileText, CheckCircle2, CircleAlert,
    ChevronDown, ChevronRight, GitCommitHorizontal, GitPullRequest, X, FileQuestion, FileDiff,
    ArrowUp, ArrowDown, ListPlus, ListMinus, RotateCcw, Clock,
  } from '@lucide/svelte';
  import { call, errText } from '../bridge';
  import { notifyGitChanged, setModal, toast } from '../app.svelte';
  import { fileDir, fileName, statusColor, statusLabel, timeAgo } from '../format';
  import type { BranchList, CommitDetailData, CommitLogData, DiffLineSelection, FileDiff as FileDiffData, GitStatus, LocalCommit, StashEntry, StatusFile } from '../types';
  import DiffView from './DiffView.svelte';

  let {
    path,
    repoFullName = null,
    owner = null,
    repo = null,
    defaultBranch = 'main',
    embedded = false,
    onclose = undefined,
  }: {
    path: string;
    repoFullName?: string | null;
    owner?: string | null;
    repo?: string | null;
    defaultBranch?: string;
    embedded?: boolean;
    onclose?: (() => void) | undefined;
  } = $props();

  type Selection = { path: string; staged: boolean; untracked: boolean; status: string; orig_path: string | null };

  let status = $state<GitStatus | null>(null);
  let branches = $state<BranchList | null>(null);
  let loading = $state(true);
  let error = $state<string | null>(null);
  let actionError = $state<string | null>(null);
  let busy = $state<string | null>(null);

  let selected = $state<Selection | null>(null);
  let diff = $state<FileDiffData | null>(null);
  let diffLoading = $state(false);
  let diffError = $state<string | null>(null);

  let commitMsg = $state('');
  let amend = $state(false);
  let newBranchOpen = $state(false);
  let newBranchName = $state('');
  let stagedCollapsed = $state(false);
  let changesCollapsed = $state(false);

  let loadedPath = '';
  let statusReq = 0;
  let diffReq = 0;
  let picked = $state<Record<string, boolean>>({});
  let discardTarget = $state<StatusFile | null>(null);
  let diffNonce = $state(0);

  let mode = $state<'changes' | 'history'>('changes');
  let commits = $state<LocalCommit[]>([]);
  let commitsHasMore = $state(false);
  let historyLoading = $state(false);
  let historyError = $state<string | null>(null);
  let selectedSha = $state<string | null>(null);
  let commitDetail = $state<CommitDetailData | null>(null);
  let commitLoading = $state(false);
  let commitError = $state<string | null>(null);
  let historyReq = 0;
  let commitReq = 0;
  let stashes = $state<StashEntry[]>([]);

  const stagedFiles = $derived(status ? status.files.filter((f) => f.staged) : []);
  const unstagedFiles = $derived(status ? status.files.filter((f) => f.unstaged) : []);
  const totalChanged = $derived(status ? status.files.length : 0);
  const canCreatePr = $derived(!!(owner && repo && status?.branch && !status.detached && status.branch !== defaultBranch));
  const selectedKey = $derived(selected ? `${selected.staged ? 's' : 'w'}:${selected.path}` : '');
  const selectedFile = $derived(selected && status ? status.files.find((f) => f.path === selected!.path) || null : null);
  const canPartial = $derived(!!(selected && diff && !diff.binary && !diff.truncated && !diff.untracked && !selectedFile?.unmerged && diff.hunks.length > 0));
  const pickedCount = $derived(Object.values(picked).filter(Boolean).length);

  function applyStatus(st: GitStatus): void {
    status = st;
    reconcileSelection(st);
  }

  function reconcileSelection(st: GitStatus): void {
    if (!selected) {
      if (st.files.length > 0 && !embedded) {
        // Leave deselected; user picks the file to view.
      }
      return;
    }
    const f = st.files.find((x) => x.path === selected!.path);
    if (!f) {
      selected = null;
      return;
    }
    if (selected.staged && f.staged) {
      selected = { ...selected, staged: true, untracked: false, status: f.index_status, orig_path: f.orig_path };
    } else if (!selected.staged && f.unstaged) {
      selected = { ...selected, staged: false, untracked: f.untracked, status: f.untracked ? '?' : f.work_status, orig_path: f.orig_path };
    } else if (f.staged) {
      selected = { ...selected, staged: true, untracked: false, status: f.index_status, orig_path: f.orig_path };
    } else {
      selected = { ...selected, staged: false, untracked: f.untracked, status: f.untracked ? '?' : f.work_status, orig_path: f.orig_path };
    }
  }

  async function loadAll(silent = false) {
    const id = ++statusReq;
    if (!silent) loading = true;
    error = null;
    try {
      const [st, br, sl] = await Promise.all([
        call<GitStatus>('git.status', { path }),
        call<BranchList>('git.branches', { path }),
        call<StashEntry[]>('git.stash_list', { path }).catch(() => [] as StashEntry[]),
      ]);
      if (id !== statusReq) return;
      applyStatus(st);
      branches = br;
      stashes = sl;
    } catch (err) {
      if (id !== statusReq) return;
      error = errText(err);
      if (!silent) status = null;
    } finally {
      if (id === statusReq) loading = false;
    }
  }

  async function reloadBranches() {
    try {
      branches = await call<BranchList>('git.branches', { path });
    } catch {
      /* ignore */
    }
  }

  $effect(() => {
    if (path !== loadedPath) {
      loadedPath = path;
      selected = null;
      diff = null;
      diffError = null;
      commitMsg = '';
      amend = false;
      newBranchOpen = false;
      newBranchName = '';
      actionError = null;
      discardTarget = null;
      picked = {};
      status = null;
      branches = null;
      mode = 'changes';
      commits = [];
      commitsHasMore = false;
      selectedSha = null;
      commitDetail = null;
      commitError = null;
      historyError = null;
      stashes = [];
      loadAll();
    }
  });

  $effect(() => {
    const sel = selected;
    diffNonce;
    if (!sel || !path) {
      diff = null;
      diffLoading = false;
      diffError = null;
      picked = {};
      return;
    }
    const id = ++diffReq;
    diffLoading = true;
    diffError = null;
    diff = null;
    picked = {};
    call<FileDiffData>('git.diff', { path, file: sel.path, staged: sel.staged, untracked: sel.untracked })
      .then((res) => {
        if (id === diffReq) diff = res;
      })
      .catch((err) => {
        if (id === diffReq) diffError = errText(err);
      })
      .finally(() => {
        if (id === diffReq) diffLoading = false;
      });
  });

  onMount(() => {
    const refresh = () => loadAll(true);
    window.addEventListener('hublite:git-changed', refresh);
    window.addEventListener('hublite:refresh', refresh);
    return () => {
      window.removeEventListener('hublite:git-changed', refresh);
      window.removeEventListener('hublite:refresh', refresh);
    };
  });

  function selectFile(f: StatusFile, staged: boolean) {
    const key = `${staged ? 's' : 'w'}:${f.path}`;
    if (selectedKey === key) return;
    selected = {
      path: f.path,
      staged,
      untracked: !staged && f.untracked,
      status: staged ? f.index_status : f.untracked ? '?' : f.work_status,
      orig_path: f.orig_path,
    };
  }

  async function act(label: string, fn: () => Promise<GitStatus>, okMsg?: string) {
    if (busy) return;
    busy = label;
    actionError = null;
    try {
      const st = await fn();
      applyStatus(st);
      notifyGitChanged();
      if (okMsg) toast(okMsg, 'success');
    } catch (err) {
      actionError = errText(err);
    } finally {
      busy = null;
    }
  }

  function stageFile(f: StatusFile) {
    act('stage', () => call<GitStatus>('git.stage', { path, files: [f.path] }));
  }

  function unstageFile(f: StatusFile) {
    act('unstage', () => call<GitStatus>('git.unstage', { path, files: [f.path] }));
  }

  function stageAll() {
    act('stage-all', () => call<GitStatus>('git.stage_all', { path }));
  }

  function unstageAll() {
    act('unstage-all', () => call<GitStatus>('git.unstage_all', { path }));
  }

  async function applySelection(selection: DiffLineSelection[]) {
    if (!selected || !selection.length || busy) return;
    const file = selected.path;
    const staged = selected.staged;
    const msg = staged ? 'Unstaged selected lines.' : 'Staged selected lines.';
    await act(staged ? 'unstage-lines' : 'stage-lines', () =>
      call<GitStatus>(staged ? 'git.unstage_lines' : 'git.stage_lines', { path, file, hunks: selection }), msg);
    picked = {};
    diffNonce += 1;
  }

  function applyHunk(hunkIndex: number, lines: number[]) {
    applySelection([{ hunk: hunkIndex, lines }]);
  }

  function applyPicked() {
    if (!diff || !selected) return;
    const selection: DiffLineSelection[] = [];
    diff.hunks.forEach((h, hi) => {
      const lines: number[] = [];
      h.lines.forEach((ln, li) => {
        if (ln.kind !== 'ctx' && picked[`${hi}:${li}`]) lines.push(li);
      });
      if (lines.length) selection.push({ hunk: hi, lines });
    });
    if (selection.length) applySelection(selection);
  }

  function askDiscard(f: StatusFile) {
    discardTarget = f;
  }

  async function confirmDiscard() {
    const f = discardTarget;
    if (!f || busy) return;
    discardTarget = null;
    await act('discard', () => call<GitStatus>('git.discard', { path, files: [f.path] }), `Discarded changes to ${f.path}.`);
    picked = {};
    diffNonce += 1;
  }

  async function commit() {
    if (busy || !commitMsg.trim()) return;
    busy = 'commit';
    actionError = null;
    try {
      const wasAmend = amend;
      const st = await call<GitStatus>('git.commit', { path, message: commitMsg, amend: wasAmend });
      commitMsg = '';
      amend = false;
      applyStatus(st);
      notifyGitChanged();
      reloadBranches();
      toast(wasAmend ? 'Commit amended.' : 'Changes committed.', 'success');
    } catch (err) {
      actionError = errText(err);
    } finally {
      busy = null;
    }
  }

  async function switchBranch(name: string) {
    if (!status || name === status.branch || busy) return;
    await act('switch', () => call<GitStatus>('git.switch', { path, name }), `Switched to ${name}.`);
    await reloadBranches();
  }

  async function createBranch() {
    const name = newBranchName.trim();
    if (!name || busy) return;
    busy = 'branch';
    actionError = null;
    try {
      const st = await call<GitStatus>('git.create_branch', { path, name });
      newBranchName = '';
      newBranchOpen = false;
      applyStatus(st);
      notifyGitChanged();
      reloadBranches();
      toast(`Created and switched to ${st.branch}.`, 'success');
    } catch (err) {
      actionError = errText(err);
    } finally {
      busy = null;
    }
  }

  async function sync(kind: 'fetch' | 'pull' | 'push') {
    if (busy) return;
    const labels = { fetch: 'Fetching…', pull: 'Pulling…', push: 'Pushing…' };
    const done = { fetch: 'Fetched from remote.', pull: 'Pulled latest changes.', push: 'Pushed to remote.' };
    await act(kind, async () => {
      toast(labels[kind], 'info', 1800);
      return await call<GitStatus>(`git.${kind}`, { path });
    }, done[kind]);
    reloadBranches();
  }

  async function openPr() {
    if (!owner || !repo || !status?.branch) return;
    setModal({ type: 'new-pr', owner, repo, head: status.branch, base: defaultBranch });
  }

  function onMsgKey(event: KeyboardEvent) {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      commit();
    }
  }

  async function loadHistory(append = false) {
    const id = ++historyReq;
    if (!append) {
      historyLoading = true;
      historyError = null;
    }
    try {
      const skip = append ? commits.length : 0;
      const res = await call<CommitLogData>('git.log', { path, limit: 40, skip });
      if (id !== historyReq) return;
      commits = append ? [...commits, ...res.commits] : res.commits;
      commitsHasMore = res.has_more;
      if (!selectedSha && commits.length > 0) {
        selectedSha = commits[0].sha;
      }
    } catch (err) {
      if (id === historyReq) historyError = errText(err);
    } finally {
      if (id === historyReq) historyLoading = false;
    }
  }

  $effect(() => {
    if (mode === 'history' && path) {
      loadHistory(false);
    }
  });

  $effect(() => {
    const sha = selectedSha;
    if (mode !== 'history' || !sha || !path) {
      commitDetail = null;
      commitLoading = false;
      commitError = null;
      return;
    }
    const id = ++commitReq;
    commitLoading = true;
    commitError = null;
    call<CommitDetailData>('git.show_commit', { path, sha })
      .then((res) => {
        if (id === commitReq) commitDetail = res;
      })
      .catch((err) => {
        if (id === commitReq) commitError = errText(err);
      })
      .finally(() => {
        if (id === commitReq) commitLoading = false;
      });
  });

  async function stashPush() {
    await act('stash', () => call<GitStatus>('git.stash_push', { path }), 'Stashed local changes.');
    stashes = await call<StashEntry[]>('git.stash_list', { path }).catch(() => stashes);
  }

  async function stashPop() {
    if (!stashes.length) return;
    await act('stash-pop', () => call<GitStatus>('git.stash_pop', { path, ref: stashes[0].ref }), 'Restored latest stash.');
    stashes = await call<StashEntry[]>('git.stash_list', { path }).catch(() => []);
  }

  function refresh() {
    loadAll(true);
    reloadBranches();
    if (mode === 'history') loadHistory(false);
  }
</script>

<div class="changes" class:embedded>
  <div class="sync-bar">
    <div class="branch-wrap">
      <GitBranch size={14} class="muted" />
      {#if status && !status.detached}
        <select
          class="branch-select"
          value={status.branch}
          disabled={busy === 'switch' || busy === 'branch'}
          onchange={(e) => {
            const v = (e.currentTarget as HTMLSelectElement).value;
            if (v === '__new__') {
              newBranchOpen = true;
              (e.currentTarget as HTMLSelectElement).value = status?.branch || '';
            } else {
              switchBranch(v);
            }
          }}
          title="Current branch"
        >
          {#if branches}
            {#each branches.branches as b (b.name)}
              <option value={b.name}>{b.name}</option>
            {/each}
          {:else if status.branch}
            <option value={status.branch}>{status.branch}</option>
          {/if}
          <option value="__new__">+ New branch…</option>
        </select>
      {:else if status}
        <span class="detached-pill">Detached HEAD</span>
      {:else}
        <span class="muted small">Loading…</span>
      {/if}
      {#if status && status.ahead > 0}
        <span class="aheadbehind" title={`${status.ahead} commit(s) ahead of ${status.upstream || 'remote'}`}><ArrowUp size={11} />{status.ahead}</span>
      {/if}
      {#if status && status.behind > 0}
        <span class="aheadbehind behind" title={`${status.behind} commit(s) behind ${status.upstream || 'remote'}`}><ArrowDown size={11} />{status.behind}</span>
      {/if}
    </div>
    <div class="seg mode-seg">
      <button class:active={mode === 'changes'} onclick={() => (mode = 'changes')}>
        <FileDiff size={12} /> Changes{#if totalChanged > 0} <span class="badge-count">{totalChanged}</span>{/if}
      </button>
      <button class:active={mode === 'history'} onclick={() => (mode = 'history')}>
        <Clock size={12} /> History
      </button>
    </div>
    <span class="spacer"></span>
    <div class="row sync-actions">
      {#if status && status.dirty}
        <button class="btn btn-sm" onclick={stashPush} disabled={!!busy} title="Stash all local changes (including untracked)">
          {#if busy === 'stash'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<ArrowDown size={13} />{/if} Stash
        </button>
      {/if}
      {#if stashes.length > 0}
        <button class="btn btn-sm" onclick={stashPop} disabled={!!busy} title={`Pop ${stashes[0].message}`}>
          {#if busy === 'stash-pop'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<ArrowUp size={13} />{/if} Pop stash <span class="btn-count">{stashes.length}</span>
        </button>
      {/if}
      <button class="btn btn-sm" onclick={() => sync('fetch')} disabled={!!busy || !status} title="Fetch from origin">
        {#if busy === 'fetch'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<Download size={13} />{/if} Fetch
      </button>
      <button class="btn btn-sm" onclick={() => sync('pull')} disabled={!!busy || !status} title="Pull with fast-forward only">
        {#if busy === 'pull'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<ArrowDownToLine size={13} />{/if} Pull
        {#if status && status.behind > 0}<span class="btn-count">{status.behind}</span>{/if}
      </button>
      <button class="btn btn-sm" onclick={() => sync('push')} disabled={!!busy || !status || status.detached} title="Push current branch to origin">
        {#if busy === 'push'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<Upload size={13} />{/if} Push
        {#if status && status.ahead > 0}<span class="btn-count">{status.ahead}</span>{/if}
      </button>
      <button class="btn btn-sm btn-ghost btn-icon" onclick={refresh} title="Refresh changes" aria-label="Refresh changes">
        <RefreshCw size={13} class={loading ? 'spin' : ''} />
      </button>
      {#if onclose}
        <button class="btn btn-sm btn-ghost btn-icon" onclick={onclose} title="Close (Esc)" aria-label="Close changes"><X size={15} /></button>
      {/if}
    </div>
  </div>

  {#if newBranchOpen}
    <div class="new-branch-row">
      <GitBranch size={13} class="muted" />
      <input
        class="input branch-input"
        placeholder="new-branch-name"
        bind:value={newBranchName}
        onkeydown={(e) => {
          if (e.key === 'Enter') createBranch();
          if (e.key === 'Escape') { newBranchOpen = false; newBranchName = ''; }
        }}
      />
      <button class="btn btn-sm btn-primary" onclick={createBranch} disabled={!newBranchName.trim() || !!busy}>
        {#if busy === 'branch'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<Plus size={13} />{/if} Create & switch
      </button>
      <button class="btn btn-sm btn-ghost" onclick={() => { newBranchOpen = false; newBranchName = ''; }}>Cancel</button>
    </div>
  {/if}

  {#if actionError}
    <div class="action-error">
      <div class="error-box"><CircleAlert size={15} /><div class="grow">{actionError}</div><button class="btn btn-sm btn-ghost btn-icon" onclick={() => (actionError = null)}><X size={13} /></button></div>
    </div>
  {/if}

  {#if discardTarget}
    <div class="confirm-bar">
      <CircleAlert size={15} />
      <span class="grow">Discard changes to <strong class="mono">{discardTarget.path}</strong>? This can't be undone.</span>
      <button class="btn btn-sm btn-danger" onclick={confirmDiscard} disabled={!!busy}>Discard</button>
      <button class="btn btn-sm" onclick={() => (discardTarget = null)}>Cancel</button>
    </div>
  {/if}

  {#if error && !status}
    <div class="center-pad">
      <div class="error-box"><CircleAlert size={16} /><div class="grow">{error}</div><button class="btn btn-sm" onclick={() => loadAll()}>Retry</button></div>
    </div>
  {:else if loading && !status}
    <div class="center-pad"><div class="loading-row"><span class="spinner"></span> Reading repository status…</div></div>
  {:else if status && mode === 'history'}
    <div class="changes-grid">
      <div class="files-col">
        <div class="files-scroll">
          {#if historyError}
            <div style="padding:12px"><div class="error-box"><CircleAlert size={15} /><div class="grow">{historyError}</div></div></div>
          {:else if historyLoading && commits.length === 0}
            <div class="center-pad"><div class="loading-row"><span class="spinner"></span> Loading history…</div></div>
          {:else if commits.length === 0}
            <div class="clean-state">
              <span class="clean-icon"><Clock size={22} /></span>
              <div class="semibold">No commits yet</div>
              <div class="muted small">Make your first commit in the Changes tab.</div>
            </div>
          {:else}
            {#each commits as c (c.sha)}
              <div
                class="file-row commit-item"
                class:active={selectedSha === c.sha}
                role="button"
                tabindex="0"
                onclick={() => (selectedSha = c.sha)}
                onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectedSha = c.sha; } }}
              >
                <div class="commit-item-body">
                  <div class="commit-item-subj truncate" title={c.subject}>{c.subject}</div>
                  <div class="commit-item-meta">
                    <span class="mono">{c.short_sha}</span>
                    <span>· {c.author}</span>
                    <span>· {timeAgo(c.date)}</span>
                  </div>
                  {#if c.refs.length > 0}
                    <div class="commit-refs">
                      {#each c.refs.slice(0, 3) as ref (ref)}
                        <span class="ref-tag">{ref}</span>
                      {/each}
                    </div>
                  {/if}
                </div>
              </div>
            {/each}
            {#if commitsHasMore}
              <div class="load-more-pad">
                <button class="btn btn-sm" onclick={() => loadHistory(true)} disabled={historyLoading}>Load more commits</button>
              </div>
            {/if}
          {/if}
        </div>
      </div>

      <div class="diff-col">
        {#if !selectedSha}
          <div class="diff-empty">
            <span class="clean-icon"><GitCommitHorizontal size={22} /></span>
            <div class="semibold">Select a commit</div>
            <div class="muted small">Pick any commit on the left to inspect its diff.</div>
          </div>
        {:else if commitLoading && !commitDetail}
          <div class="center-pad"><div class="loading-row"><span class="spinner"></span> Loading commit…</div></div>
        {:else if commitError}
          <div style="padding:16px"><div class="error-box"><CircleAlert size={15} /><div class="grow">{commitError}</div></div></div>
        {:else if commitDetail}
          <div class="diff-head commit-detail-head">
            <div class="grow min-w-0">
              <div class="semibold truncate" title={commitDetail.commit.subject}>{commitDetail.commit.subject}</div>
              <div class="muted tiny mt-4">
                <span class="mono">{commitDetail.commit.short_sha}</span> · {commitDetail.commit.author} · {timeAgo(commitDetail.commit.date)} · {commitDetail.files.length} file{commitDetail.files.length === 1 ? '' : 's'}
              </div>
            </div>
          </div>
          <div class="diff-body commit-diffs">
            {#if commitDetail.commit.body}
              <pre class="commit-body-text">{commitDetail.commit.body}</pre>
            {/if}
            {#each commitDetail.files as cf (cf.filename)}
              <section class="commit-file-card">
                <header class="commit-file-head">
                  <FileText size={13} class="muted" />
                  <span class="diff-file truncate">{cf.filename}</span>
                  <span class="spacer"></span>
                  <span class="diff-stats"><span class="add">+{cf.additions}</span> <span class="del">−{cf.deletions}</span></span>
                </header>
                {#if cf.binary}
                  <div class="diff-note small">Binary file — diff not shown.</div>
                {:else if cf.hunks.length > 0}
                  <DiffView hunks={cf.hunks} maxLines={1200} />
                {/if}
              </section>
            {/each}
            {#if commitDetail.truncated}
              <div class="diff-trunc-note tiny muted">Commit diff was large and has been truncated for speed.</div>
            {/if}
          </div>
        {/if}
      </div>
    </div>
  {:else if status}
    <div class="changes-grid">
      <div class="files-col">
        <div class="files-scroll">
          {#if totalChanged === 0}
            <div class="clean-state">
              <span class="clean-icon"><CheckCircle2 size={22} /></span>
              <div class="semibold">Working tree clean</div>
              <div class="muted small">No local changes. Switch branches or make an edit, then come back.</div>
              {#if status.branch && status.upstream && (status.ahead > 0 || status.behind > 0)}
                <div class="muted tiny">Your branch is {status.ahead} ahead and {status.behind} behind {status.upstream}.</div>
              {/if}
            </div>
          {:else}
            {#if stagedFiles.length > 0}
              <div class="file-section">
                <div class="section-bar">
                  <button class="section-toggle" onclick={() => (stagedCollapsed = !stagedCollapsed)}>
                    {#if stagedCollapsed}<ChevronRight size={13} />{:else}<ChevronDown size={13} />{/if}
                    Staged changes <span class="badge-count">{stagedFiles.length}</span>
                  </button>
                  <span class="spacer"></span>
                  <button class="btn btn-ghost btn-sm btn-icon" onclick={unstageAll} disabled={!!busy} title="Unstage all changes" aria-label="Unstage all"><ListMinus size={14} /></button>
                </div>
                {#if !stagedCollapsed}
                  {#each stagedFiles as f (f.path)}
                    <div class="file-row" class:active={selectedKey === `s:${f.path}`} role="button" tabindex="0"
                      onclick={() => selectFile(f, true)}
                      onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectFile(f, true); } }}>
                      <span class="status-code" style={`color:${statusColor(f.index_status)}`} title={statusLabel(f.index_status)}>{f.index_status}</span>
                      <span class="file-names">
                        <span class="fname truncate" title={f.path}>{fileName(f.path)}</span>
                        {#if fileDir(f.path)}<span class="fdir truncate" title={f.orig_path || f.path}>{f.orig_path ? `${fileDir(f.orig_path)} → ` : ''}{fileDir(f.path)}</span>{/if}
                      </span>
                      <button class="btn btn-ghost btn-sm btn-icon row-action" onclick={(e) => { e.stopPropagation(); unstageFile(f); }} disabled={!!busy} title="Unstage this file" aria-label="Unstage file"><Minus size={14} /></button>
                    </div>
                  {/each}
                {/if}
              </div>
            {/if}

            {#if unstagedFiles.length > 0}
              <div class="file-section">
                <div class="section-bar">
                  <button class="section-toggle" onclick={() => (changesCollapsed = !changesCollapsed)}>
                    {#if changesCollapsed}<ChevronRight size={13} />{:else}<ChevronDown size={13} />{/if}
                    Changes <span class="badge-count">{unstagedFiles.length}</span>
                  </button>
                  <span class="spacer"></span>
                  <button class="btn btn-ghost btn-sm btn-icon" onclick={stageAll} disabled={!!busy} title="Stage all changes" aria-label="Stage all"><ListPlus size={14} /></button>
                </div>
                {#if !changesCollapsed}
                  {#each unstagedFiles as f (f.path)}
                    <div class="file-row" class:active={selectedKey === `w:${f.path}`} role="button" tabindex="0"
                      onclick={() => selectFile(f, false)}
                      onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectFile(f, false); } }}>
                      <span class="status-code" style={`color:${statusColor(f.untracked ? '?' : f.work_status)}`} title={statusLabel(f.untracked ? '?' : f.work_status)}>{f.untracked ? '?' : f.work_status}</span>
                      <span class="file-names">
                        <span class="fname truncate" title={f.path}>{fileName(f.path)}</span>
                        {#if fileDir(f.path)}<span class="fdir truncate" title={f.path}>{fileDir(f.path)}</span>{/if}
                      </span>
                      <button class="btn btn-ghost btn-sm btn-icon row-action" onclick={(e) => { e.stopPropagation(); stageFile(f); }} disabled={!!busy} title="Stage this file" aria-label="Stage file"><Plus size={14} /></button>
                      <button class="btn btn-ghost btn-sm btn-icon row-action discard-action" onclick={(e) => { e.stopPropagation(); askDiscard(f); }} disabled={!!busy} title="Discard changes" aria-label="Discard changes"><RotateCcw size={13} /></button>
                    </div>
                  {/each}
                {/if}
              </div>
            {/if}
          {/if}
        </div>

        <div class="commit-box">
          {#if owner && repo}
            <button
              class="btn btn-sm pr-btn"
              onclick={openPr}
              disabled={!canCreatePr}
              title={canCreatePr ? `Open a pull request from ${status.branch} into ${defaultBranch}` : `Switch to a branch other than ${defaultBranch} to open a pull request`}
            >
              <GitPullRequest size={13} /> New pull request
            </button>
          {/if}
          <label class="field-label" for="commit-message">Commit message</label>
          <textarea
            id="commit-message"
            class="input commit-input"
            rows="3"
            placeholder={status.has_head ? 'Describe your changes…' : 'Initial commit…'}
            bind:value={commitMsg}
            onkeydown={onMsgKey}
          ></textarea>
          <div class="commit-foot">
            {#if status.has_head}
              <label class="checkbox-row" title="Amend the previous commit">
                <input type="checkbox" bind:checked={amend} /> Amend
              </label>
            {:else}
              <span class="tiny faint">No commits yet</span>
            {/if}
            <span class="spacer"></span>
            <button class="btn btn-primary btn-sm" onclick={commit} disabled={!!busy || !commitMsg.trim() || (!status.has_head && stagedFiles.length === 0 && !amend)}>
              {#if busy === 'commit'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<GitCommitHorizontal size={14} />{/if}
              {amend ? 'Amend commit' : 'Commit'}
              {#if stagedFiles.length > 0}<span class="commit-count">{stagedFiles.length}</span>{/if}
            </button>
          </div>
          <div class="tiny faint commit-hint">Ctrl+Enter to commit · {stagedFiles.length} staged, {unstagedFiles.length} unstaged</div>
        </div>
      </div>

      <div class="diff-col">
        {#if !selected}
          <div class="diff-empty">
            <span class="clean-icon"><FileDiff size={22} /></span>
            <div class="semibold">Select a file to view its diff</div>
            <div class="muted small">Click a file on the left. Stage files with the + button, or all at once with the list icon.</div>
            {#if totalChanged > 0}
              <div class="tiny faint">{totalChanged} changed file{totalChanged === 1 ? '' : 's'} · {stagedFiles.length} staged</div>
            {/if}
          </div>
        {:else}
          <div class="diff-head">
            <FileText size={14} class="muted" />
            <span class="diff-file truncate" title={selected.orig_path || selected.path}>
              {#if selected.orig_path && selected.orig_path !== selected.path}<span class="muted">{selected.orig_path} → </span>{/if}{selected.path}
            </span>
            <span class="pill pill-neutral diff-status" style={`color:${statusColor(selected.status)}`}>{statusLabel(selected.status)}</span>
            <span class="pill pill-neutral">{selected.staged ? 'Staged' : selected.untracked ? 'Untracked' : 'Unstaged'}</span>
            <span class="spacer"></span>
            {#if diff && !diff.binary}
              <span class="diff-stats"><span class="add">+{diff.additions}</span> <span class="del">−{diff.deletions}</span></span>
            {/if}
            {#if !selected.staged && selectedFile}
              <button class="btn btn-sm btn-ghost" onclick={() => askDiscard(selectedFile!)} disabled={!!busy} title="Discard changes to this file"><RotateCcw size={13} /> Discard</button>
            {/if}
            {#if selected.staged}
              <button class="btn btn-sm" onclick={() => { const f = status?.files.find((x) => x.path === selected?.path); if (f) unstageFile(f); }} disabled={!!busy}><Minus size={13} /> Unstage</button>
            {:else}
              <button class="btn btn-sm" onclick={() => { const f = status?.files.find((x) => x.path === selected?.path); if (f) stageFile(f); }} disabled={!!busy}><Plus size={13} /> Stage</button>
            {/if}
          </div>
          {#if canPartial}
            <div class="select-bar">
              <span class="muted tiny">{selected.staged ? 'Pick lines or a hunk to unstage' : 'Pick lines or a hunk to stage'}</span>
              <span class="spacer"></span>
              {#if pickedCount > 0}
                <button class="btn btn-sm btn-primary" onclick={applyPicked} disabled={!!busy}>
                  {selected.staged ? 'Unstage' : 'Stage'} {pickedCount} line{pickedCount === 1 ? '' : 's'}
                </button>
                <button class="btn btn-sm btn-ghost" onclick={() => (picked = {})} disabled={!!busy}>Clear</button>
              {/if}
            </div>
          {/if}
          <div class="diff-body">
            {#if diffLoading && !diff}
              <div class="loading-row"><span class="spinner"></span> Loading diff…</div>
            {:else if diffError}
              <div style="padding:16px"><div class="error-box"><CircleAlert size={15} /><div class="grow">{diffError}</div></div></div>
            {:else if diff}
              {#if diff.binary}
                <div class="diff-note"><FileQuestion size={22} /><div><strong>Binary file</strong><div class="muted small">This file can't be shown as a text diff. Stage or unstage it from the file list.</div></div></div>
              {:else if diff.empty || diff.hunks.length === 0}
                <div class="diff-note"><FileDiff size={22} /><div><strong>No text changes</strong><div class="muted small">The file may only have mode or rename changes, or the diff is empty.</div></div></div>
              {:else}
                <DiffView
                  hunks={diff.hunks}
                  maxLines={2000}
                  selectable={canPartial}
                  {picked}
                  hunkLabel={selected.staged ? 'Unstage hunk' : 'Stage hunk'}
                  busy={!!busy}
                  onpick={(k) => (picked = { ...picked, [k]: !picked[k] })}
                  onhunk={applyHunk}
                />
                {#if diff.truncated}<div class="diff-trunc-note tiny muted">Diff was large and has been truncated for speed.</div>{/if}
              {/if}
            {/if}
          </div>
        {/if}
      </div>
    </div>
  {/if}
</div>

<style>
  .changes { display: flex; flex-direction: column; height: 100%; min-height: 0; background: var(--bg); }
  .changes.embedded { height: auto; }
  .sync-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 9px 12px; border-bottom: 1px solid var(--border-muted); background: var(--panel); flex: 0 0 auto; }
  .branch-wrap { display: flex; align-items: center; gap: 6px; min-width: 0; }
  .branch-select { background: var(--bg); border: 1px solid var(--border); border-radius: 6px; height: 27px; padding: 0 6px; font-size: 12.5px; font-weight: 600; color: var(--text); max-width: 220px; cursor: pointer; outline: none; }
  .branch-select:focus { border-color: var(--accent); }
  .detached-pill { font-size: 12px; color: var(--yellow); border: 1px solid color-mix(in srgb, var(--yellow) 45%, transparent); background: var(--yellow-bg); border-radius: 6px; padding: 2px 7px; font-weight: 600; }
  .aheadbehind { display: inline-flex; align-items: center; gap: 1px; font-size: 11px; font-weight: 600; color: var(--green); background: var(--green-bg); border-radius: 999px; padding: 1px 6px; }
  .aheadbehind.behind { color: var(--yellow); background: var(--yellow-bg); }
  .sync-actions { flex-wrap: wrap; }
  .btn-count { font-size: 10px; background: rgba(0, 0, 0, 0.25); border-radius: 999px; padding: 0 5px; font-weight: 700; margin-left: 1px; }
  .new-branch-row { display: flex; align-items: center; gap: 7px; padding: 8px 12px; border-bottom: 1px solid var(--border-muted); background: var(--bg-inset); flex: 0 0 auto; }
  .branch-input { height: 28px; font-size: 12.5px; font-family: var(--mono); flex: 1; min-width: 80px; }
  .action-error { padding: 8px 12px 0; flex: 0 0 auto; }
  .confirm-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 8px 12px; background: color-mix(in srgb, var(--red) 10%, var(--bg)); border-bottom: 1px solid color-mix(in srgb, var(--red) 35%, var(--border)); color: var(--text); font-size: 12.5px; flex: 0 0 auto; }
  .confirm-bar .mono { font-family: var(--mono); font-size: 12px; }
  .select-bar { display: flex; align-items: center; gap: 7px; padding: 5px 11px; border-bottom: 1px solid var(--border-muted); background: var(--bg-inset); flex: 0 0 auto; }
  .discard-action:hover:not(:disabled) { color: var(--red); }
  .center-pad { padding: 30px 16px; }
  .changes-grid { display: grid; grid-template-columns: 296px minmax(0, 1fr); flex: 1; min-height: 0; }
  .changes.embedded .changes-grid { height: min(720px, calc(100vh - 260px)); min-height: 460px; border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
  .files-col { display: flex; flex-direction: column; min-height: 0; border-right: 1px solid var(--border); background: var(--bg); }
  .files-scroll { flex: 1; overflow-y: auto; min-height: 0; }
  .clean-state { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 6px; padding: 30px 16px; }
  .clean-icon { width: 42px; height: 42px; border-radius: 50%; display: grid; place-items: center; background: var(--panel-2); color: var(--muted); border: 1px solid var(--border-muted); margin-bottom: 4px; }
  .file-section { border-bottom: 1px solid var(--border-muted); }
  .file-section:last-child { border-bottom: none; }
  .section-bar { display: flex; align-items: center; gap: 4px; padding: 5px 6px 5px 8px; background: var(--panel); position: sticky; top: 0; z-index: 1; border-bottom: 1px solid var(--border-muted); }
  .section-toggle { display: inline-flex; align-items: center; gap: 5px; background: none; border: none; padding: 2px 0; color: var(--muted); font-size: 11.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; cursor: pointer; }
  .section-toggle:hover { color: var(--text); }
  .file-row { display: flex; align-items: center; gap: 8px; padding: 6px 6px 6px 11px; cursor: pointer; border-bottom: 1px solid var(--border-muted); outline: none; }
  .file-row:last-child { border-bottom: none; }
  .file-row:hover { background: var(--panel); }
  .file-row:focus-visible { box-shadow: inset 0 0 0 2px var(--accent); }
  .file-row.active { background: var(--accent-soft); }
  .status-code { width: 15px; text-align: center; font-family: var(--mono); font-size: 12px; font-weight: 700; flex: 0 0 auto; }
  .file-names { flex: 1; min-width: 0; display: flex; flex-direction: column; line-height: 1.3; }
  .fname { font-size: 12.5px; font-weight: 500; color: var(--text); }
  .fdir { font-size: 11px; color: var(--faint); margin-top: 1px; }
  .row-action { opacity: 0.55; flex: 0 0 auto; }
  .file-row:hover .row-action, .file-row.active .row-action { opacity: 1; }
  .commit-box { flex: 0 0 auto; padding: 11px 12px 10px; border-top: 1px solid var(--border); background: var(--panel); display: flex; flex-direction: column; gap: 6px; }
  .commit-box .field-label { margin-bottom: 0; }
  .commit-input { min-height: 68px; font-size: 13px; resize: vertical; }
  .commit-foot { display: flex; align-items: center; gap: 8px; }
  .commit-count { font-size: 10px; background: rgba(0, 0, 0, 0.25); border-radius: 999px; padding: 0 5px; font-weight: 700; }
  .commit-hint { line-height: 1.3; }
  .pr-btn { width: 100%; margin-bottom: 2px; color: var(--accent); border-color: color-mix(in srgb, var(--accent) 40%, var(--border)); }
  .pr-btn:hover:not(:disabled) { background: var(--accent-soft); border-color: var(--accent); }
  .diff-col { display: flex; flex-direction: column; min-width: 0; min-height: 0; background: var(--bg); }
  .diff-empty { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; gap: 6px; padding: 34px 24px; color: var(--text); }
  .diff-head { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; padding: 7px 11px; background: var(--panel); border-bottom: 1px solid var(--border); min-width: 0; flex: 0 0 auto; }
  .diff-file { font-family: var(--mono); font-size: 12px; font-weight: 600; min-width: 0; max-width: 100%; }
  .diff-status { font-size: 10.5px; height: 19px; padding: 0 7px; text-transform: uppercase; letter-spacing: 0.03em; }
  .diff-head .pill { height: 19px; font-size: 10.5px; padding: 0 7px; }
  .diff-stats { font-family: var(--mono); font-size: 11.5px; font-weight: 600; display: inline-flex; gap: 5px; }
  .add { color: var(--green); }
  .del { color: var(--red); }
  .diff-body { flex: 1; overflow: auto; min-height: 0; }
  .diff-note { display: flex; align-items: center; gap: 12px; padding: 28px 20px; color: var(--muted); }
  .diff-trunc-note { padding: 8px 12px; border-top: 1px solid var(--border-muted); background: var(--panel); }
  @media (max-width: 760px) {
    .changes-grid { grid-template-columns: 1fr; grid-template-rows: auto 1fr; }
    .files-col { border-right: none; border-bottom: 1px solid var(--border); max-height: 280px; }
  }
  .mode-seg button { font-size: 12px; height: 26px; padding: 0 9px; }
  .commit-item { padding: 8px 11px; }
  .commit-item-body { display: flex; flex-direction: column; gap: 3px; min-width: 0; width: 100%; }
  .commit-item-subj { font-size: 12.5px; font-weight: 500; color: var(--text); }
  .commit-item-meta { display: flex; flex-wrap: wrap; gap: 4px; font-size: 11px; color: var(--muted); }
  .commit-item-meta .mono { font-family: var(--mono); color: var(--accent); }
  .commit-refs { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px; }
  .ref-tag { font-family: var(--mono); font-size: 10px; padding: 1px 5px; border-radius: 4px; background: var(--accent-soft); color: var(--accent); }
  .load-more-pad { padding: 10px; display: flex; justify-content: center; }
  .commit-detail-head { padding: 10px 14px; }
  .commit-diffs { padding: 12px; display: flex; flex-direction: column; gap: 12px; }
  .commit-body-text { margin: 0; padding: 10px 12px; border-radius: 7px; background: var(--panel); border: 1px solid var(--border-muted); font-family: var(--mono); font-size: 12px; white-space: pre-wrap; color: var(--muted); }
  .commit-file-card { border: 1px solid var(--border); border-radius: 8px; overflow: hidden; background: var(--bg); }
  .commit-file-head { display: flex; align-items: center; gap: 7px; padding: 7px 10px; background: var(--panel); border-bottom: 1px solid var(--border-muted); }
  .min-w-0 { min-width: 0; }
</style>
