<script lang="ts">
  import { onMount } from 'svelte';
  import {
    ArrowLeft, GitPullRequest, GitMerge, GitPullRequestClosed, GitPullRequestDraft, CircleAlert, MessageSquare,
    ExternalLink, GitBranch, GitCommitHorizontal, CheckCircle2, XCircle, Clock, ChevronDown, ChevronRight,
    FileText, Check, Eye, Send, ThumbsUp, Lock, GitCompareArrows, Rocket, Info,
  } from '@lucide/svelte';
  import { call, errText, openExternal } from '../bridge';
  import { notifyGitChanged, notifyPullsChanged, toast } from '../app.svelte';
  import { formatDate, labelCss, timeAgo } from '../format';
  import type { PullDetailData, PullSummary, RepoSummary } from '../types';
  import Avatar from './Avatar.svelte';
  import Markdown from './Markdown.svelte';
  import DiffView from './DiffView.svelte';

  let {
    owner,
    repo,
    number,
    repoMeta,
    localPath,
    onback,
  }: {
    owner: string;
    repo: string;
    number: number;
    repoMeta: RepoSummary | null;
    localPath: string | null;
    onback: () => void;
  } = $props();

  let data = $state<PullDetailData | null>(null);
  let loading = $state(true);
  let error = $state<string | null>(null);
  let tab = $state<'conversation' | 'commits' | 'files'>('conversation');
  let stateBusy = $state(false);
  let req = 0;
  let baseUrl = $derived(`https://github.com/${owner}/${repo}/`);

  let comment = $state('');
  let busyAction = $state<'comment' | 'approve' | 'request' | null>(null);
  let reviewError = $state<string | null>(null);

  let mergeMethod = $state('merge');
  let deleteBranch = $state(true);
  let confirmingMerge = $state(false);
  let merging = $state(false);
  let mergeError = $state<string | null>(null);
  let mergeDone = $state<string | null>(null);

  let checkoutBusy = $state(false);
  let viewed = $state<Set<string>>(new Set());
  let collapsed = $state<Set<string>>(new Set());

  const mergeMethods = $derived.by(() => {
    const meta = repoMeta;
    const out: { value: string; label: string }[] = [];
    if (meta?.allow_merge_commit !== false) out.push({ value: 'merge', label: 'Create a merge commit' });
    if (meta?.allow_squash_merge !== false) out.push({ value: 'squash', label: 'Squash and merge' });
    if (meta?.allow_rebase_merge !== false) out.push({ value: 'rebase', label: 'Rebase and merge' });
    return out;
  });

  $effect(() => {
    if (mergeMethods.length && !mergeMethods.some((m) => m.value === mergeMethod)) {
      mergeMethod = mergeMethods[0].value;
    }
  });

  const pull = $derived(data?.pull ?? null);
  const timeline = $derived.by(() => {
    if (!data) return [] as Array<{ key: string; kind: 'comment' | 'review'; user: any; body: string; time: string; state?: string; html_url?: string }>;
    const items = [
      ...data.comments.map((c) => ({ key: `c-${c.id}`, kind: 'comment' as const, user: c.user, body: c.body, time: c.created_at, html_url: c.html_url })),
      ...data.reviews
        .filter((r) => (r.body || '').trim() || ['APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'].includes(r.state || ''))
        .map((r) => ({ key: `r-${r.id}`, kind: 'review' as const, user: r.user, body: r.body, time: r.submitted_at || r.created_at, state: r.state, html_url: r.html_url })),
    ];
    items.sort((a, b) => new Date(a.time).getTime() - new Date(b.time).getTime());
    return items;
  });

  function mergeButtonLabel(): string {
    if (mergeMethod === 'squash') return 'Squash and merge';
    if (mergeMethod === 'rebase') return 'Rebase and merge';
    return 'Merge pull request';
  }

  function reviewStateText(state?: string): string {
    if (state === 'APPROVED') return 'approved these changes';
    if (state === 'CHANGES_REQUESTED') return 'requested changes';
    if (state === 'DISMISSED') return 'review was dismissed';
    return 'reviewed';
  }

  function reviewStateClass(state?: string): string {
    if (state === 'APPROVED') return 'approved';
    if (state === 'CHANGES_REQUESTED') return 'changes';
    return 'neutral';
  }

  async function load(silent = false) {
    const id = ++req;
    if (!silent) loading = true;
    error = null;
    try {
      const res = await call<PullDetailData>('pull.get', { owner, repo, number });
      if (id === req) {
        data = res;
        mergeError = null;
        reviewError = null;
      }
    } catch (err) {
      if (id === req) error = errText(err);
    } finally {
      if (id === req) loading = false;
    }
  }

  $effect(() => {
    number;
    load();
    tab = 'conversation';
  });

  onMount(() => {
    const refresh = () => load(true);
    window.addEventListener('hublite:refresh', refresh);
    return () => window.removeEventListener('hublite:refresh', refresh);
  });

  async function submitComment() {
    if (!comment.trim() || busyAction) return;
    busyAction = 'comment';
    reviewError = null;
    try {
      await call('pull.comment', { owner, repo, number, body: comment });
      comment = '';
      await load(true);
      notifyPullsChanged();
    } catch (err) {
      reviewError = errText(err);
    } finally {
      busyAction = null;
    }
  }

  async function submitReview(event: 'APPROVE' | 'REQUEST_CHANGES') {
    if (busyAction) return;
    if (event === 'REQUEST_CHANGES' && !comment.trim()) {
      reviewError = 'Add a short note explaining what needs to change.';
      return;
    }
    busyAction = event === 'APPROVE' ? 'approve' : 'request';
    reviewError = null;
    try {
      await call('pull.review', { owner, repo, number, event, body: comment });
      comment = '';
      await load(true);
      notifyPullsChanged();
      toast(event === 'APPROVE' ? `Approved pull request #${number}.` : `Requested changes on #${number}.`, 'success');
    } catch (err) {
      reviewError = errText(err);
    } finally {
      busyAction = null;
    }
  }

  async function doMerge() {
    if (merging || !pull) return;
    merging = true;
    mergeError = null;
    try {
      const res = await call<{ merged: boolean; message: string; sha?: string; branch_deleted: boolean }>('pull.merge', {
        owner, repo, number, method: mergeMethod, delete_branch: deleteBranch,
      });
      mergeDone = res.message + (res.branch_deleted ? ' Source branch deleted.' : '');
      confirmingMerge = false;
      toast(`Merged pull request #${number}.`, 'success');
      await load(true);
      notifyPullsChanged();
      notifyGitChanged();
    } catch (err) {
      mergeError = errText(err);
      confirmingMerge = false;
    } finally {
      merging = false;
    }
  }

  async function checkout() {
    if (!localPath || checkoutBusy) return;
    checkoutBusy = true;
    try {
      await call('git.checkout_pr', { path: localPath, number });
      notifyGitChanged();
      toast(`Checked out PR #${number} on branch pr-${number}. Open Changes to see it.`, 'success');
    } catch (err) {
      toast(errText(err), 'error');
    } finally {
      checkoutBusy = false;
    }
  }

  async function togglePullState() {
    if (!pull || pull.merged || stateBusy) return;
    const nextState = pull.state === 'open' ? 'closed' : 'open';
    stateBusy = true;
    try {
      await call('pull.set_state', { owner, repo, number, state: nextState });
      toast(nextState === 'closed' ? `Closed pull request #${number}.` : `Reopened pull request #${number}.`, 'success');
      await load(true);
      notifyPullsChanged();
    } catch (err) {
      toast(errText(err), 'error');
    } finally {
      stateBusy = false;
    }
  }

  function toggleViewed(name: string) {
    const next = new Set(viewed);
    if (next.has(name)) next.delete(name);
    else next.add(name);
    viewed = next;
  }

  function toggleCollapsed(name: string) {
    const next = new Set(collapsed);
    if (next.has(name)) next.delete(name);
    else next.add(name);
    collapsed = next;
  }

  function scrollToFile(index: number) {
    document.getElementById(`pr-file-${index}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function onComposeKey(event: KeyboardEvent) {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      submitComment();
    }
  }
</script>

<div class="pr-view">
  <button class="back-link" onclick={onback}><ArrowLeft size={14} /> Back to pull requests</button>

  {#if error && !data}
    <div class="error-box"><CircleAlert size={16} /><div class="grow">{error}</div><button class="btn btn-sm" onclick={() => load()}>Retry</button></div>
  {:else if loading && !data}
    <div class="card" style="padding:22px">
      <div class="skeleton" style="width:72%;height:24px"></div>
      <div class="skeleton mt-12" style="width:42%;height:13px"></div>
      <div class="skeleton mt-24" style="width:100%;height:150px"></div>
    </div>
  {:else if pull && data}
    {#if error}<div class="error-box mb-12"><CircleAlert size={16} /><div class="grow">{error}</div></div>{/if}

    <div class="pr-head">
      <div class="title-row">
        <span class="state-icon" class:open={!pull.merged && pull.state === 'open' && !pull.draft} class:merged={pull.merged} class:closed={pull.state === 'closed' && !pull.merged} class:draft={pull.draft}>
          {#if pull.merged}<GitMerge size={22} />{:else if pull.state === 'closed'}<GitPullRequestClosed size={22} />{:else if pull.draft}<GitPullRequestDraft size={22} />{:else}<GitPullRequest size={22} />{/if}
        </span>
        <h1>{pull.title} <span class="num">#{pull.number}</span></h1>
      </div>
      <div class="head-meta">
        {#if pull.merged}
          <span class="pill pill-merged"><GitMerge size={12} /> Merged</span>
        {:else if pull.state === 'closed'}
          <span class="pill pill-closed"><GitPullRequestClosed size={12} /> Closed</span>
        {:else if pull.draft}
          <span class="pill pill-draft"><GitPullRequestDraft size={12} /> Draft</span>
        {:else}
          <span class="pill pill-open"><GitPullRequest size={12} /> Open</span>
        {/if}
        <span class="meta-text">
          <strong>{pull.user?.login || 'ghost'}</strong>
          {#if pull.merged}merged {pull.commits} commit{pull.commits === 1 ? '' : 's'} into <code>{pull.base.ref}</code> from <code>{pull.head.ref}</code> {timeAgo(pull.merged_at)}{:else if pull.state === 'closed'}closed this pull request {timeAgo(pull.closed_at)}{:else}wants to merge {pull.commits} commit{pull.commits === 1 ? '' : 's'} into <code>{pull.base.ref}</code> from <code>{pull.head.ref}</code>{/if}
        </span>
      </div>
      <div class="head-actions">
        {#if localPath && pull.state === 'open'}
          <button class="btn btn-sm" onclick={checkout} disabled={checkoutBusy} title="Fetch this pull request and check it out on a local branch">
            {#if checkoutBusy}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<GitBranch size={13} />{/if}
            Checkout locally
          </button>
        {/if}
        {#if !pull.merged}
          <button class="btn btn-sm" onclick={togglePullState} disabled={stateBusy}>
            {#if stateBusy}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else if pull.state === 'open'}<GitPullRequestClosed size={13} />{:else}<GitPullRequest size={13} />{/if}
            {pull.state === 'open' ? 'Close pull request' : 'Reopen pull request'}
          </button>
        {/if}
        {#if pull.html_url}
          <button class="btn btn-sm" onclick={() => openExternal(pull!.html_url!)}><ExternalLink size={13} /> Open on GitHub</button>
        {/if}
      </div>
    </div>

    <div class="tabs pr-tabs">
      <button class="tab" class:active={tab === 'conversation'} onclick={() => (tab = 'conversation')}>
        <MessageSquare size={15} /> Conversation <span class="count">{timeline.length}</span>
      </button>
      <button class="tab" class:active={tab === 'commits'} onclick={() => (tab = 'commits')}>
        <GitCommitHorizontal size={15} /> Commits <span class="count">{data.commits?.length ?? pull.commits}</span>
      </button>
      <button class="tab" class:active={tab === 'files'} onclick={() => (tab = 'files')}>
        <FileText size={15} /> Files changed <span class="count">{data.files.length}</span>
      </button>
      <span class="spacer"></span>
      <span class="stat-summary"><span class="add">+{pull.additions}</span> <span class="del">−{pull.deletions}</span></span>
    </div>

    {#if tab === 'conversation'}
      <div class="pr-layout mt-16">
        <div class="main-col">
          <article class="card comment-card">
            <header class="comment-head">
              <Avatar user={pull.user} size={22} />
              <strong>{pull.user?.login || 'ghost'}</strong>
              <span class="muted small">opened this pull request {timeAgo(pull.created_at)}</span>
              <span class="spacer"></span>
              {#if pull.labels.length > 0}
                {#each pull.labels as label (label.name)}<span class="label-chip" style={labelCss(label.color)}>{label.name}</span>{/each}
              {/if}
            </header>
            <div class="comment-body">
              {#if pull.body}<Markdown source={pull.body} baseUrl={baseUrl} />{:else}<span class="muted">No description provided.</span>{/if}
            </div>
          </article>

          {#if timeline.length > 0}
            <div class="timeline-divider"><span>{timeline.length} event{timeline.length === 1 ? '' : 's'}</span></div>
            {#each timeline as item (item.key)}
              <article class="card comment-card">
                <header class="comment-head">
                  <Avatar user={item.user} size={22} />
                  <strong>{item.user?.login || 'ghost'}</strong>
                  {#if item.kind === 'review'}
                    <span class="review-state {reviewStateClass(item.state)}">{reviewStateText(item.state)}</span>
                  {:else}
                    <span class="muted small">commented {timeAgo(item.time)}</span>
                  {/if}
                  {#if item.kind === 'review'}<span class="muted small">{timeAgo(item.time)}</span>{/if}
                  <span class="spacer"></span>
                  {#if item.html_url}<button class="btn btn-ghost btn-sm btn-icon" title="Open on GitHub" onclick={() => openExternal(item.html_url!)}><ExternalLink size={13} /></button>{/if}
                </header>
                {#if item.body && item.body.trim()}
                  <div class="comment-body"><Markdown source={item.body} baseUrl={baseUrl} /></div>
                {/if}
              </article>
            {/each}
          {/if}

          {#if pull.state === 'open'}
            <section class="card compose-card">
              <header class="comment-head"><MessageSquare size={15} class="muted" /><strong>Add a comment or review</strong></header>
              <div class="compose-body">
                {#if reviewError}<div class="error-box mb-12"><CircleAlert size={15} /><span>{reviewError}</span></div>{/if}
                <textarea class="input" rows="4" placeholder="Leave a comment, or write a note for your review…" bind:value={comment} onkeydown={onComposeKey}></textarea>
                <div class="compose-foot">
                  <span class="tiny faint">Markdown supported · Ctrl+Enter to comment</span>
                  <div class="row wrap">
                    <button class="btn btn-sm" disabled={!!busyAction || !comment.trim()} onclick={submitComment}>
                      {#if busyAction === 'comment'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<Send size={13} />{/if} Comment
                    </button>
                    <button class="btn btn-sm btn-approve" disabled={!!busyAction} onclick={() => submitReview('APPROVE')}>
                      {#if busyAction === 'approve'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<ThumbsUp size={13} />{/if} Approve
                    </button>
                    <button class="btn btn-sm btn-request" disabled={!!busyAction} onclick={() => submitReview('REQUEST_CHANGES')}>
                      Request changes
                    </button>
                  </div>
                </div>
              </div>
            </section>
          {/if}
        </div>

        <aside class="side-col">
          {#if data.checks && data.checks.total > 0}
            <div class="card side-box">
              <div class="side-title">Checks</div>
              <div class="checks-summary">
                {#if data.checks.failed > 0}<XCircle size={16} class="icon-red" /><span>{data.checks.failed} failing · {data.checks.passed}/{data.checks.total} passed</span>
                {:else if data.checks.pending > 0}<Clock size={16} class="icon-yellow" /><span>{data.checks.pending} pending · {data.checks.passed}/{data.checks.total} passed</span>
                {:else}<CheckCircle2 size={16} class="icon-green" /><span>All {data.checks.total} checks passed</span>{/if}
              </div>
              <div class="check-runs">
                {#each data.checks.runs.slice(0, 8) as run, i (i)}
                  <button class="check-run" onclick={() => run.html_url && openExternal(run.html_url)} title={run.name}>
                    {#if run.status !== 'completed'}<Clock size={12} class="icon-yellow" />
                    {:else if ['success', 'neutral', 'skipped'].includes(run.conclusion || '')}<CheckCircle2 size={12} class="icon-green" />
                    {:else}<XCircle size={12} class="icon-red" />{/if}
                    <span class="truncate">{run.name}</span>
                  </button>
                {/each}
                {#if data.checks.runs.length > 8}<div class="tiny faint">+{data.checks.runs.length - 8} more</div>{/if}
              </div>
            </div>
          {/if}

          {#if pull.merged}
            <div class="card side-box merged-box">
              <div class="side-title"><GitMerge size={14} class="icon-purple" /> Merged</div>
              <div class="muted small">This pull request was merged {formatDate(pull.merged_at)} into <code>{pull.base.ref}</code>.</div>
            </div>
          {:else if pull.state === 'open'}
            <div class="card side-box merge-box">
              <div class="side-title">Merge</div>
              {#if mergeDone}<div class="notice-box small"><CheckCircle2 size={14} /><span>{mergeDone}</span></div>{/if}
              {#if mergeError}<div class="error-box small"><CircleAlert size={14} /><span>{mergeError}</span></div>{/if}
              {#if pull.mergeable === false}
                <div class="warn-box small"><CircleAlert size={14} /><span>GitHub reports merge conflicts. Resolve them locally or on GitHub first.</span></div>
              {:else if pull.draft}
                <div class="notice-box small"><Info size={14} /><span>This pull request is still a draft. Mark it ready for review before merging.</span></div>
              {/if}
              {#if confirmingMerge}
                <div class="confirm-box">
                  <div class="small">Merge <strong>{pull.head.ref}</strong> into <strong>{pull.base.ref}</strong>{#if deleteBranch} and delete the source branch{/if}?</div>
                  <div class="row">
                    <button class="btn btn-sm btn-primary grow" onclick={doMerge} disabled={merging}>
                      {#if merging}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<Rocket size={13} />{/if} Confirm merge
                    </button>
                    <button class="btn btn-sm" onclick={() => (confirmingMerge = false)} disabled={merging}>Cancel</button>
                  </div>
                </div>
              {:else}
                <label class="field-label" for="merge-method">Method</label>
                <select id="merge-method" class="input" bind:value={mergeMethod} disabled={merging}>
                  {#each mergeMethods as m (m.value)}<option value={m.value}>{m.label}</option>{/each}
                </select>
                <label class="checkbox-row">
                  <input type="checkbox" bind:checked={deleteBranch} /> Delete source branch after merge
                </label>
                <button class="btn btn-primary merge-btn" disabled={merging || pull.mergeable === false || pull.draft} onclick={() => (confirmingMerge = true)}>
                  <GitMerge size={14} /> {mergeButtonLabel()}
                </button>
              {/if}
            </div>
          {/if}

          <div class="card side-box">
            <div class="side-title">Details</div>
            <div class="detail-line"><GitBranch size={13} /><span class="truncate"><code>{pull.head.label || pull.head.ref}</code> → <code>{pull.base.ref}</code></span></div>
            <div class="detail-line"><GitCommitHorizontal size={13} /><span>{pull.commits} commit{pull.commits === 1 ? '' : 's'}</span></div>
            <div class="detail-line"><FileText size={13} /><span>{data.files.length} file{data.files.length === 1 ? '' : 's'} changed</span></div>
            <div class="detail-line"><Eye size={13} /><span>{data.reviews.filter((r) => r.state === 'APPROVED').length} approval{data.reviews.filter((r) => r.state === 'APPROVED').length === 1 ? '' : 's'} · {data.reviews.filter((r) => r.state === 'CHANGES_REQUESTED').length} change request{data.reviews.filter((r) => r.state === 'CHANGES_REQUESTED').length === 1 ? '' : 's'}</span></div>
            {#if pull.requested_reviewers?.length}
              <div class="side-group">
                <div class="tiny faint semibold">REVIEW REQUESTED</div>
                {#each pull.requested_reviewers as r (r.login)}
                  <div class="row"><Avatar user={r} size={18} /><span class="small">{r.login}</span></div>
                {/each}
              </div>
            {/if}
          </div>
        </aside>
      </div>
    {:else if tab === 'commits'}
      <div class="card list mt-16 commits-list">
        {#if !data.commits || data.commits.length === 0}
          <div class="empty">
            <div class="empty-icon"><GitCommitHorizontal size={20} /></div>
            <div class="semibold">No commits listed</div>
          </div>
        {:else}
          {#each data.commits as c (c.sha)}
            <div class="commit-row">
              <Avatar user={c.author} login={c.author_name} size={22} />
              <div class="grow min-w-0">
                <div class="commit-subject truncate" title={c.subject}>{c.subject}</div>
                <div class="muted tiny">
                  <strong>{c.author?.login || c.author_name}</strong>
                  {#if c.date} · committed {timeAgo(c.date)}{/if}
                </div>
              </div>
              <span class="commit-sha mono">{c.short_sha}</span>
              {#if c.html_url}
                <button class="btn btn-ghost btn-sm btn-icon" title="Open commit on GitHub" onclick={() => openExternal(c.html_url!)}><ExternalLink size={13} /></button>
              {/if}
            </div>
          {/each}
        {/if}
      </div>
    {:else}
      {#if data.files.length === 0}
        <div class="card empty mt-16"><div class="empty-icon"><FileText size={20} /></div><div class="semibold">No files changed</div></div>
      {:else}
        <div class="files-layout mt-16">
          <aside class="file-nav card">
            <div class="file-nav-head"><FileText size={13} /> {data.files.length} file{data.files.length === 1 ? '' : 's'}</div>
            <div class="file-nav-list">
              {#each data.files as f, i (f.filename + i)}
                <button class="file-nav-item" class:seen={viewed.has(f.filename)} onclick={() => scrollToFile(i)} title={f.filename}>
                  <span class="grow truncate">{f.filename}</span>
                  <span class="file-stat"><span class="add">+{f.additions}</span><span class="del">−{f.deletions}</span></span>
                </button>
              {/each}
            </div>
            {#if data.files.length >= 100}<div class="tiny faint" style="padding:8px 10px">Showing the first 100 files.</div>{/if}
          </aside>

          <div class="file-diffs">
            {#each data.files as f, i (f.filename + i)}
              <section class="card file-card" id={`pr-file-${i}`}>
                <header class="file-head">
                  <button class="chev" onclick={() => toggleCollapsed(f.filename)} title={collapsed.has(f.filename) ? 'Expand diff' : 'Collapse diff'}>
                    {#if collapsed.has(f.filename)}<ChevronRight size={16} />{:else}<ChevronDown size={16} />{/if}
                  </button>
                  <FileText size={14} class="muted" />
                  <span class="file-name truncate" title={f.filename}>
                    {#if f.previous_filename && f.previous_filename !== f.filename}<span class="muted">{f.previous_filename} → </span>{/if}{f.filename}
                  </span>
                  {#if f.status !== 'modified'}<span class="pill pill-neutral status-pill">{f.status}</span>{/if}
                  <span class="spacer"></span>
                  <span class="file-stat"><span class="add">+{f.additions}</span><span class="del">−{f.deletions}</span></span>
                  <label class="checkbox-row viewed-check" title="Mark this file as viewed (local to HubLite)">
                    <input type="checkbox" checked={viewed.has(f.filename)} onchange={() => toggleViewed(f.filename)} /> Viewed
                  </label>
                </header>
                {#if !collapsed.has(f.filename)}
                  {#if f.binary}
                    <div class="file-note muted">Binary file — diff not shown. <button class="link-button" onclick={() => pull && openExternal(`https://github.com/${owner}/${repo}/pull/${number}/files`)}>Open on GitHub</button></div>
                  {:else if f.hunks.length === 0}
                    <div class="file-note muted">No text diff available for this file (it may be renamed, empty, or too large). <button class="link-button" onclick={() => pull && openExternal(`https://github.com/${owner}/${repo}/pull/${number}/files`)}>Open on GitHub</button></div>
                  {:else}
                    <DiffView hunks={f.hunks} />
                  {/if}
                {/if}
              </section>
            {/each}
          </div>
        </div>
      {/if}
    {/if}
  {/if}
</div>

<style>
  .pr-view { display: flex; flex-direction: column; }
  .back-link { display: inline-flex; align-items: center; gap: 6px; align-self: flex-start; background: none; border: none; padding: 0; margin-bottom: 12px; color: var(--muted); font-size: 12.5px; cursor: pointer; }
  .back-link:hover { color: var(--accent); }
  .pr-head { display: flex; flex-direction: column; gap: 8px; }
  .title-row { display: flex; align-items: flex-start; gap: 10px; }
  .title-row h1 { font-size: 23px; line-height: 1.35; letter-spacing: -0.015em; }
  .title-row h1 .num { color: var(--faint); font-weight: 400; }
  .state-icon { margin-top: 4px; display: inline-flex; }
  .state-icon.open { color: var(--green); }
  .state-icon.merged { color: var(--purple); }
  .state-icon.closed { color: var(--red); }
  .state-icon.draft { color: var(--muted); }
  .head-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 12.5px; }
  .meta-text { color: var(--muted); }
  .meta-text strong { color: var(--text); font-weight: 600; }
  .meta-text code, .side-box code { font-family: var(--mono); font-size: 11px; background: var(--code-bg); padding: 1px 5px; border-radius: 4px; color: var(--text); }
  .head-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; margin-top: 2px; }
  .pr-tabs { margin-top: 14px; }
  .stat-summary { display: inline-flex; gap: 6px; font-family: var(--mono); font-size: 12px; font-weight: 600; padding-right: 8px; }
  .add { color: var(--green); }
  .del { color: var(--red); }
  .pr-layout { display: grid; grid-template-columns: minmax(0, 1fr) 286px; gap: 20px; align-items: start; }
  .main-col { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
  .comment-card { overflow: hidden; }
  .comment-head { display: flex; align-items: center; gap: 8px; padding: 9px 14px; background: var(--panel); border-bottom: 1px solid var(--border-muted); font-size: 12.5px; flex-wrap: wrap; }
  .comment-body { padding: 15px 16px; font-size: 14px; overflow-wrap: anywhere; }
  .timeline-divider { display: flex; align-items: center; gap: 10px; color: var(--faint); font-size: 11.5px; padding: 2px 4px; }
  .timeline-divider::before, .timeline-divider::after { content: ''; height: 1px; flex: 1; background: var(--border-muted); }
  .review-state { font-weight: 600; font-size: 12px; }
  .review-state.approved { color: var(--green); }
  .review-state.changes { color: var(--red); }
  .review-state.neutral { color: var(--muted); }
  .compose-card { overflow: hidden; }
  .compose-body { padding: 12px 14px 13px; }
  .compose-foot { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
  .btn-approve { color: var(--green); border-color: color-mix(in srgb, var(--green) 45%, var(--border)); }
  .btn-approve:hover:not(:disabled) { background: var(--green-bg); border-color: var(--green); }
  .btn-request { color: var(--red); border-color: color-mix(in srgb, var(--red) 45%, var(--border)); }
  .btn-request:hover:not(:disabled) { background: var(--red-bg); border-color: var(--red); }
  .side-col { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
  .side-box { padding: 13px 14px; display: flex; flex-direction: column; gap: 9px; }
  .side-title { display: flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 600; color: var(--text); }
  .checks-summary { display: flex; align-items: center; gap: 7px; font-size: 12.5px; font-weight: 600; }
  .check-runs { display: flex; flex-direction: column; gap: 2px; padding-top: 8px; border-top: 1px solid var(--border-muted); }
  .check-run { display: flex; align-items: center; gap: 6px; background: none; border: none; padding: 3px 0; text-align: left; color: var(--muted); font-size: 11.5px; cursor: pointer; width: 100%; }
  .check-run:hover { color: var(--text); }
  .merge-box { gap: 10px; }
  .merge-btn { width: 100%; }
  .confirm-box { display: flex; flex-direction: column; gap: 9px; padding: 10px; border-radius: 8px; background: var(--yellow-bg); border: 1px solid color-mix(in srgb, var(--yellow) 40%, transparent); }
  .merged-box { border-color: color-mix(in srgb, var(--purple) 35%, var(--border)); }
  .detail-line { display: flex; align-items: flex-start; gap: 7px; font-size: 12px; color: var(--muted); line-height: 1.45; }
  .detail-line :global(svg) { margin-top: 2px; }
  .side-group { display: flex; flex-direction: column; gap: 6px; padding-top: 9px; border-top: 1px solid var(--border-muted); }
  .warn-box { display: flex; align-items: flex-start; gap: 7px; padding: 8px 9px; border-radius: 7px; background: var(--yellow-bg); border: 1px solid color-mix(in srgb, var(--yellow) 40%, transparent); color: var(--text); line-height: 1.45; }
  .files-layout { display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 16px; align-items: start; }
  .file-nav { position: sticky; top: 12px; max-height: calc(100vh - 130px); display: flex; flex-direction: column; overflow: hidden; }
  .file-nav-head { display: flex; align-items: center; gap: 6px; padding: 9px 11px; border-bottom: 1px solid var(--border-muted); background: var(--panel); font-size: 12px; font-weight: 600; }
  .file-nav-list { overflow-y: auto; padding: 5px; }
  .file-nav-item { display: flex; align-items: center; gap: 8px; width: 100%; padding: 5px 6px; border: none; border-radius: 5px; background: transparent; color: var(--muted); font-size: 11.5px; cursor: pointer; text-align: left; }
  .file-nav-item:hover { background: var(--panel-2); color: var(--text); }
  .file-nav-item.seen { opacity: 0.55; }
  .file-stat { display: inline-flex; gap: 5px; font-family: var(--mono); font-size: 11px; font-weight: 600; flex: 0 0 auto; }
  .file-diffs { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
  .file-card { overflow: hidden; scroll-margin-top: 12px; }
  .file-head { display: flex; align-items: center; gap: 7px; padding: 7px 10px; background: var(--panel); border-bottom: 1px solid var(--border-muted); min-width: 0; }
  .chev { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border: none; background: transparent; color: var(--muted); cursor: pointer; border-radius: 5px; flex: 0 0 auto; }
  .chev:hover { background: var(--panel-3); color: var(--text); }
  .file-name { font-family: var(--mono); font-size: 12px; font-weight: 600; min-width: 0; }
  .status-pill { text-transform: capitalize; height: 19px; font-size: 10.5px; }
  .viewed-check { flex: 0 0 auto; font-size: 11.5px; white-space: nowrap; }
  .file-note { padding: 18px 14px; font-size: 12.5px; text-align: center; }
  @media (max-width: 1120px) {
    .pr-layout { grid-template-columns: minmax(0, 1fr) 260px; }
    .files-layout { grid-template-columns: 200px minmax(0, 1fr); }
  }
  @media (max-width: 960px) {
    .pr-layout { grid-template-columns: minmax(0, 1fr); }
    .files-layout { grid-template-columns: minmax(0, 1fr); }
    .file-nav { position: static; max-height: 220px; }
  }
  .commits-list { overflow: hidden; }
  .commit-row { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-bottom: 1px solid var(--border-muted); }
  .commit-row:last-child { border-bottom: none; }
  .commit-subject { font-size: 13.5px; font-weight: 500; color: var(--text); }
  .commit-sha { font-family: var(--mono); font-size: 12px; color: var(--muted); background: var(--code-bg); padding: 2px 7px; border-radius: 5px; flex: 0 0 auto; }
  .min-w-0 { min-width: 0; }
</style>
