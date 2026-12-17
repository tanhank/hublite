<script lang="ts">
  import { onMount } from 'svelte';
  import {
    GitPullRequest, GitMerge, GitPullRequestClosed, GitPullRequestDraft, MessageSquare, CircleAlert, GitBranch,
  } from '@lucide/svelte';
  import { call, errText } from '../bridge';
  import { labelCss, timeAgo } from '../format';
  import type { PullSummary } from '../types';

  let { owner, repo, onopen }: { owner: string; repo: string; onopen: (n: number) => void } = $props();
  type Filter = 'open' | 'merged' | 'closed';
  let filter = $state<Filter>('open');
  let pulls = $state<PullSummary[]>([]);
  let page = $state(1);
  let hasMore = $state(false);
  let loading = $state(true);
  let loadingMore = $state(false);
  let error = $state<string | null>(null);
  let req = 0;

  async function load(append = false) {
    const id = ++req;
    const nextPage = append ? page + 1 : 1;
    if (append) {
      loadingMore = true;
    } else {
      loading = true;
      error = null;
    }
    try {
      const rows = await call<PullSummary[]>('pulls.list', { owner, repo, filter, page: nextPage });
      if (id !== req) return;
      if (append) {
        const seen = new Set(pulls.map((p) => p.number));
        const merged = [...pulls, ...rows.filter((r) => !seen.has(r.number))];
        pulls = merged;
      } else {
        pulls = rows;
      }
      page = nextPage;
      hasMore = rows.length >= 50 || (filter !== 'open' && rows.length > 0 && nextPage < 5);
    } catch (err) {
      if (id === req) {
        error = errText(err);
        if (!append) pulls = [];
      }
    } finally {
      if (id === req) {
        loading = false;
        loadingMore = false;
      }
    }
  }

  $effect(() => {
    filter;
    load(false);
  });

  onMount(() => {
    const refresh = () => load(false);
    window.addEventListener('hublite:refresh', refresh);
    window.addEventListener('hublite:pulls-changed', refresh);
    return () => {
      window.removeEventListener('hublite:refresh', refresh);
      window.removeEventListener('hublite:pulls-changed', refresh);
    };
  });
</script>

<div class="panel">
  <div class="panel-bar">
    <div class="seg">
      <button class:active={filter === 'open'} onclick={() => (filter = 'open')}><GitPullRequest size={13} class="icon-green" /> Open</button>
      <button class:active={filter === 'merged'} onclick={() => (filter = 'merged')}><GitMerge size={13} class="icon-purple" /> Merged</button>
      <button class:active={filter === 'closed'} onclick={() => (filter = 'closed')}><GitPullRequestClosed size={13} class="icon-red" /> Closed</button>
    </div>
  </div>

  {#if error}
    <div class="error-box"><CircleAlert size={16} /><div class="grow">{error}</div><button class="btn btn-sm" onclick={() => load(false)}>Retry</button></div>
  {:else if loading}
    <div class="card list">
      {#each [1, 2, 3, 4, 5] as _}
        <div class="list-row" style="cursor:default">
          <div class="skeleton" style="width:18px;height:18px;border-radius:50%"></div>
          <div class="grow"><div class="skeleton" style="width:62%;height:14px"></div><div class="skeleton mt-8" style="width:40%;height:11px"></div></div>
        </div>
      {/each}
    </div>
  {:else if pulls.length === 0}
    <div class="card empty">
      <div class="empty-icon"><GitPullRequest size={20} /></div>
      <div class="semibold">No {filter} pull requests</div>
      <div class="small">{filter === 'open' ? 'Open a local clone and use the Changes shelf to create one.' : `Nothing ${filter} here yet.`}</div>
    </div>
  {:else}
    <div class="card list pulls-list">
      {#each pulls as pr (pr.number)}
        <button class="list-row" onclick={() => onopen(pr.number)}>
          <span
            class="row-icon"
            class:icon-green={pr.state === 'open' && !pr.merged && !pr.draft}
            class:icon-purple={pr.merged}
            class:icon-red={pr.state === 'closed' && !pr.merged}
            class:icon-muted={pr.state === 'open' && !pr.merged && pr.draft}
          >
            {#if pr.merged}
              <GitMerge size={17} />
            {:else if pr.state === 'closed'}
              <GitPullRequestClosed size={17} />
            {:else if pr.draft}
              <GitPullRequestDraft size={17} />
            {:else}
              <GitPullRequest size={17} />
            {/if}
          </span>
          <span class="grow">
            <span class="row-title">{pr.title}</span>
            <span class="row-meta">
              <span>#{pr.number}</span>
              {#if pr.merged}<span class="merged-text">merged {timeAgo(pr.merged_at)}</span>{:else}<span>opened {timeAgo(pr.created_at)} by <strong>{pr.user?.login || 'ghost'}</strong></span>{/if}
              <span class="branch-pair"><GitBranch size={11} /> <code>{pr.head.ref}</code> → <code>{pr.base.ref}</code></span>
            </span>
            {#if pr.labels.length > 0}
              <span class="row-labels">
                {#each pr.labels as label (label.name)}<span class="label-chip" style={labelCss(label.color)}>{label.name}</span>{/each}
              </span>
            {/if}
          </span>
          {#if pr.comments > 0}<span class="comments muted small"><MessageSquare size={13} /> {pr.comments}</span>{/if}
        </button>
      {/each}
    </div>
    {#if hasMore}
      <div class="load-more-row">
        <button class="btn btn-sm" onclick={() => load(true)} disabled={loadingMore}>
          {#if loadingMore}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Loading…{:else}Load more pull requests{/if}
        </button>
      </div>
    {/if}
  {/if}
</div>

<style>
  .panel { display: flex; flex-direction: column; gap: 12px; }
  .panel-bar { display: flex; align-items: center; gap: 10px; }
  .pulls-list { overflow: hidden; }
  .row-title { display: block; }
  .row-labels { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 7px; }
  .comments { display: inline-flex; align-items: center; gap: 4px; margin-top: 3px; flex: 0 0 auto; }
  .row-meta strong { color: var(--text); font-weight: 500; }
  .branch-pair { display: inline-flex; align-items: center; gap: 4px; }
  .branch-pair code { font-family: var(--mono); font-size: 11px; background: var(--code-bg); padding: 1px 5px; border-radius: 4px; color: var(--muted); }
  .merged-text { color: var(--purple); }
  .load-more-row { display: flex; justify-content: center; padding: 4px 0 8px; }
</style>
