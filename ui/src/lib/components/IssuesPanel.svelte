<script lang="ts">
  import { onMount } from 'svelte';
  import { CircleDot, CircleCheck, MessageSquare, Plus, CircleAlert, CircleSlash } from '@lucide/svelte';
  import { call, errText } from '../bridge';
  import { setModal } from '../app.svelte';
  import { labelCss, timeAgo } from '../format';
  import type { IssueSummary } from '../types';
  import Avatar from './Avatar.svelte';

  let { owner, repo, onopen }: { owner: string; repo: string; onopen: (n: number) => void } = $props();
  let filter = $state<'open' | 'closed'>('open');
  let issues = $state<IssueSummary[]>([]);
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
      const rows = await call<IssueSummary[]>('issues.list', { owner, repo, state: filter, page: nextPage });
      if (id !== req) return;
      if (append) {
        const seen = new Set(issues.map((i) => i.number));
        issues = [...issues, ...rows.filter((r) => !seen.has(r.number))];
      } else {
        issues = rows;
      }
      page = nextPage;
      hasMore = rows.length >= 25;
    } catch (err) {
      if (id === req) {
        error = errText(err);
        if (!append) issues = [];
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
    const changed = () => {
      if (filter === 'open') load(false);
    };
    window.addEventListener('hublite:refresh', refresh);
    window.addEventListener('hublite:issues-changed', changed);
    return () => {
      window.removeEventListener('hublite:refresh', refresh);
      window.removeEventListener('hublite:issues-changed', changed);
    };
  });
</script>

<div class="panel">
  <div class="panel-bar">
    <div class="seg">
      <button class:active={filter === 'open'} onclick={() => (filter = 'open')}>
        <CircleDot size={13} class="icon-green" /> Open
      </button>
      <button class:active={filter === 'closed'} onclick={() => (filter = 'closed')}>
        <CircleCheck size={13} class="icon-purple" /> Closed
      </button>
    </div>
    <span class="spacer"></span>
    <button class="btn btn-primary btn-sm" onclick={() => setModal({ type: 'new-issue', owner, repo })}>
      <Plus size={14} /> New issue
    </button>
  </div>

  {#if error}
    <div class="error-box"><CircleAlert size={16} /><div class="grow">{error}</div><button class="btn btn-sm" onclick={() => load(false)}>Retry</button></div>
  {:else if loading}
    <div class="card list">
      {#each [1, 2, 3, 4, 5] as _}
        <div class="list-row" style="cursor:default">
          <div class="skeleton" style="width:18px;height:18px;border-radius:50%"></div>
          <div class="grow"><div class="skeleton" style="width:58%;height:14px"></div><div class="skeleton mt-8" style="width:34%;height:11px"></div></div>
        </div>
      {/each}
    </div>
  {:else if issues.length === 0}
    <div class="card empty">
      <div class="empty-icon">{#if filter === 'open'}<CircleDot size={20} />{:else}<CircleSlash size={20} />{/if}</div>
      <div class="semibold">No {filter} issues</div>
      <div class="small">{filter === 'open' ? 'Something broken or worth improving? Open an issue.' : 'Closed issues will show up here.'}</div>
      {#if filter === 'open'}
        <button class="btn btn-primary btn-sm mt-4" onclick={() => setModal({ type: 'new-issue', owner, repo })}><Plus size={14} /> New issue</button>
      {/if}
    </div>
  {:else}
    <div class="card list issues-list">
      {#each issues as issue (issue.number)}
        <button class="list-row" onclick={() => onopen(issue.number)}>
          <span class="row-icon" class:icon-green={issue.state === 'open'} class:icon-purple={issue.state === 'closed'}>
            {#if issue.state === 'open'}<CircleDot size={17} />{:else}<CircleCheck size={17} />{/if}
          </span>
          <span class="grow">
            <span class="row-title">{issue.title}</span>
            <span class="row-meta">
              <span>#{issue.number}</span>
              <span>opened {timeAgo(issue.created_at)} by <strong>{issue.user?.login || 'ghost'}</strong></span>
              <span>· updated {timeAgo(issue.updated_at)}</span>
            </span>
            {#if issue.labels.length > 0}
              <span class="row-labels">
                {#each issue.labels as label (label.name)}
                  <span class="label-chip" style={labelCss(label.color)}>{label.name}</span>
                {/each}
              </span>
            {/if}
          </span>
          {#if issue.assignees?.length}
            <span class="assignees">
              {#each issue.assignees.slice(0, 3) as a (a.login)}
                <Avatar user={a} size={20} />
              {/each}
            </span>
          {/if}
          {#if issue.comments > 0}
            <span class="comments muted small"><MessageSquare size={13} /> {issue.comments}</span>
          {/if}
        </button>
      {/each}
    </div>
    {#if hasMore}
      <div class="load-more-row">
        <button class="btn btn-sm" onclick={() => load(true)} disabled={loadingMore}>
          {#if loadingMore}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Loading…{:else}Load more issues{/if}
        </button>
      </div>
    {/if}
  {/if}
</div>

<style>
  .panel { display: flex; flex-direction: column; gap: 12px; }
  .panel-bar { display: flex; align-items: center; gap: 10px; }
  .issues-list { overflow: hidden; }
  .row-title { display: block; }
  .row-labels { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 7px; }
  .comments { display: inline-flex; align-items: center; gap: 4px; margin-top: 3px; flex: 0 0 auto; }
  .assignees { display: flex; align-items: center; margin-top: 3px; }
  .assignees :global(.avatar-fallback) { margin-left: -5px; box-shadow: 0 0 0 2px var(--bg); }
  .row-meta strong { color: var(--text); font-weight: 500; }
  .load-more-row { display: flex; justify-content: center; padding: 4px 0 8px; }
</style>
