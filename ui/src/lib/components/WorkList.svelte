<script lang="ts">
  import { Eye, GitPullRequest, CircleDot, MessageSquare, GitPullRequestDraft, GitPullRequestClosed, GitMerge } from '@lucide/svelte';
  import { openRepoFromWork } from '../app.svelte';
  import { labelCss, timeAgo } from '../format';
  import type { WorkItem } from '../types';
  import Avatar from './Avatar.svelte';

  let {
    title,
    subtitle = '',
    items,
    emptyText,
    kind,
  }: {
    title: string;
    subtitle?: string;
    items: WorkItem[];
    emptyText: string;
    kind: 'review' | 'pull' | 'issue';
  } = $props();
</script>

<section class="card work-card">
  <div class="work-head">
    <span class="work-icon" class:review={kind === 'review'} class:pull={kind === 'pull'} class:issue={kind === 'issue'}>
      {#if kind === 'review'}<Eye size={15} />{:else if kind === 'pull'}<GitPullRequest size={15} />{:else}<CircleDot size={15} />{/if}
    </span>
    <h3>{title}</h3>
    <span class="badge-count">{items.length}</span>
    <span class="spacer"></span>
    {#if subtitle}<span class="tiny faint">{subtitle}</span>{/if}
  </div>
  {#if items.length === 0}
    <div class="work-empty">{emptyText}</div>
  {:else}
    <div class="list">
      {#each items as item (`${item.repo.full_name}#${item.number}`)}
        <button class="list-row" onclick={() => openRepoFromWork(item.repo.owner, item.repo.name, item.is_pull, item.number)}>
          <span class="row-icon" class:icon-green={item.is_pull && !item.draft} class:icon-red={!item.is_pull} class:icon-muted={item.is_pull && item.draft}>
            {#if item.is_pull}
              {#if item.draft}<GitPullRequestDraft size={16} />{:else}<GitPullRequest size={16} />{/if}
            {:else}
              <CircleDot size={16} />
            {/if}
          </span>
          <span class="grow">
            <span class="row-title clamp-2">{item.title}</span>
            <span class="row-meta">
              <span class="repo-name">{item.repo.full_name}</span>
              <span>#{item.number}</span>
              {#if item.user}
                <span class="dot">·</span>
                <Avatar user={item.user} size={15} />
                <span>{item.user.login}</span>
              {/if}
              <span class="dot">·</span>
              <span>updated {timeAgo(item.updated_at)}</span>
              {#if item.draft}<span class="pill pill-draft">Draft</span>{/if}
            </span>
            {#if item.labels.length > 0}
              <span class="row-labels">
                {#each item.labels.slice(0, 3) as label (label.name)}
                  <span class="label-chip" style={labelCss(label.color)}>{label.name}</span>
                {/each}
                {#if item.labels.length > 3}<span class="tiny faint">+{item.labels.length - 3}</span>{/if}
              </span>
            {/if}
          </span>
          {#if item.comments > 0}
            <span class="comments muted small"><MessageSquare size={13} /> {item.comments}</span>
          {/if}
        </button>
      {/each}
    </div>
  {/if}
</section>

<style>
  .work-card { overflow: hidden; }
  .work-head { display: flex; align-items: center; gap: 8px; padding: 11px 14px; border-bottom: 1px solid var(--border-muted); background: var(--panel); }
  .work-head h3 { font-size: 13px; font-weight: 600; }
  .work-icon { display: inline-flex; width: 26px; height: 26px; align-items: center; justify-content: center; border-radius: 7px; }
  .work-icon.review { background: var(--yellow-bg); color: var(--yellow); }
  .work-icon.pull { background: var(--green-bg); color: var(--green); }
  .work-icon.issue { background: var(--accent-soft); color: var(--accent); }
  .work-empty { padding: 24px 16px; text-align: center; color: var(--muted); font-size: 13px; }
  .repo-name { color: var(--text); font-weight: 500; }
  .dot { color: var(--faint); }
  .row-meta :global(.avatar-fallback) { vertical-align: -3px; margin-right: 3px; }
  .row-labels { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 7px; }
  .comments { display: inline-flex; align-items: center; gap: 4px; margin-top: 3px; flex: 0 0 auto; }
  .row-title { display: block; }
</style>
