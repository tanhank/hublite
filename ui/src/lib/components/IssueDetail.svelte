<script lang="ts">
  import { onMount } from 'svelte';
  import {
    ArrowLeft, CircleDot, CircleCheck, CircleSlash, CircleAlert, MessageSquare, ExternalLink, Send, Lock, Clock,
  } from '@lucide/svelte';
  import { call, errText, openExternal } from '../bridge';
  import { notifyIssuesChanged, toast } from '../app.svelte';
  import { formatDate, labelCss, timeAgo } from '../format';
  import type { IssueDetail } from '../types';
  import Avatar from './Avatar.svelte';
  import Markdown from './Markdown.svelte';

  let { owner, repo, number, onback }: { owner: string; repo: string; number: number; onback: () => void } = $props();
  let issue = $state<IssueDetail | null>(null);
  let loading = $state(true);
  let error = $state<string | null>(null);
  let comment = $state('');
  let posting = $state(false);
  let commentError = $state<string | null>(null);
  let stateBusy = $state(false);
  let req = 0;

  const baseUrl = $derived(`https://github.com/${owner}/${repo}/`);

  async function load(silent = false) {
    const id = ++req;
    if (!silent) loading = true;
    error = null;
    try {
      const data = await call<IssueDetail>('issue.get', { owner, repo, number });
      if (id === req) issue = data;
    } catch (err) {
      if (id === req) error = errText(err);
    } finally {
      if (id === req) loading = false;
    }
  }

  $effect(() => {
    number;
    load();
  });

  onMount(() => {
    const refresh = () => load(true);
    window.addEventListener('hublite:refresh', refresh);
    return () => window.removeEventListener('hublite:refresh', refresh);
  });

  async function postComment() {
    if (!comment.trim() || posting) return;
    posting = true;
    commentError = null;
    try {
      await call('issue.comment', { owner, repo, number, body: comment });
      comment = '';
      await load(true);
    } catch (err) {
      commentError = errText(err);
    } finally {
      posting = false;
    }
  }

  async function toggleState() {
    if (!issue || stateBusy) return;
    stateBusy = true;
    try {
      const next = issue.state === 'open' ? 'closed' : 'open';
      const updated = await call<any>('issue.set_state', { owner, repo, number, state: next });
      issue = { ...issue, ...updated, comments_list: issue.comments_list };
      notifyIssuesChanged();
      toast(next === 'closed' ? `Closed #${number}.` : `Reopened #${number}.`, 'success');
    } catch (err) {
      toast(errText(err), 'error');
    } finally {
      stateBusy = false;
    }
  }

  function onComposeKey(event: KeyboardEvent) {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      postComment();
    }
  }
</script>

<div class="issue-view">
  <button class="back-link" onclick={onback}><ArrowLeft size={14} /> Back to issues</button>

  {#if error && !issue}
    <div class="error-box"><CircleAlert size={16} /><div class="grow">{error}</div><button class="btn btn-sm" onclick={() => load()}>Retry</button></div>
  {:else if loading && !issue}
    <div class="card" style="padding:22px">
      <div class="skeleton" style="width:70%;height:24px"></div>
      <div class="skeleton mt-12" style="width:36%;height:13px"></div>
      <div class="skeleton mt-24" style="width:100%;height:110px"></div>
    </div>
  {:else if issue}
    {#if error}<div class="error-box mb-12"><CircleAlert size={16} /><div class="grow">{error}</div></div>{/if}
    <div class="issue-head">
      <div class="title-row">
        {#if issue.state === 'open'}
          <span class="state-icon open"><CircleDot size={20} /></span>
        {:else}
          <span class="state-icon closed"><CircleCheck size={20} /></span>
        {/if}
        <h1>{issue.title} <span class="num">#{issue.number}</span></h1>
      </div>
      <div class="head-meta">
        <span class="pill {issue.state === 'open' ? 'pill-open' : 'pill-closed'}">
          {#if issue.state === 'open'}<CircleDot size={12} /> Open{:else}<CircleCheck size={12} /> Closed{/if}
        </span>
        <span class="muted">{issue.user?.login || 'ghost'} opened this issue {timeAgo(issue.created_at)} · {issue.comments} comment{issue.comments === 1 ? '' : 's'}</span>
      </div>
    </div>

    <div class="issue-layout">
      <div class="main-col">
        <article class="card comment-card">
          <header class="comment-head">
            <Avatar user={issue.user} size={22} />
            <strong>{issue.user?.login || 'ghost'}</strong>
            <span class="muted small">commented {timeAgo(issue.created_at)}</span>
            <span class="spacer"></span>
            {#if issue.html_url}<button class="btn btn-ghost btn-sm btn-icon" title="Open on GitHub" onclick={() => openExternal(issue!.html_url!)}><ExternalLink size={13} /></button>{/if}
          </header>
          <div class="comment-body">
            {#if issue.body}
              <Markdown source={issue.body} baseUrl={baseUrl} />
            {:else}
              <span class="muted">No description provided.</span>
            {/if}
          </div>
        </article>

        {#if issue.comments_list.length > 0}
          <div class="timeline-divider"><span>{issue.comments_list.length} comment{issue.comments_list.length === 1 ? '' : 's'}</span></div>
          {#each issue.comments_list as c (c.id)}
            <article class="card comment-card">
              <header class="comment-head">
                <Avatar user={c.user} size={22} />
                <strong>{c.user?.login || 'ghost'}</strong>
                <span class="muted small">commented {timeAgo(c.created_at)}</span>
                <span class="spacer"></span>
                {#if c.html_url}<button class="btn btn-ghost btn-sm btn-icon" title="Open on GitHub" onclick={() => openExternal(c.html_url!)}><ExternalLink size={13} /></button>{/if}
              </header>
              <div class="comment-body"><Markdown source={c.body} baseUrl={baseUrl} /></div>
            </article>
          {/each}
        {/if}

        <section class="card compose-card">
          <header class="comment-head"><MessageSquare size={15} class="muted" /><strong>Add a comment</strong></header>
          <div class="compose-body">
            {#if commentError}<div class="error-box mb-12"><CircleAlert size={15} /><span>{commentError}</span></div>{/if}
            <textarea class="input" rows="4" placeholder="Leave a comment…" bind:value={comment} onkeydown={onComposeKey}></textarea>
            <div class="compose-foot">
              <span class="tiny faint">Markdown supported · Ctrl+Enter to send</span>
              <button class="btn btn-primary btn-sm" disabled={posting || !comment.trim()} onclick={postComment}>
                {#if posting}<span class="spinner" style="width:13px;height:13px;border-width:2px"></span>{:else}<Send size={13} />{/if}
                Comment
              </button>
            </div>
          </div>
        </section>
      </div>

      <aside class="side-col">
        <div class="card side-box">
          <div class="side-title">Actions</div>
          <button class="btn side-action" class:btn-primary={issue.state !== 'open'} onclick={toggleState} disabled={stateBusy}>
            {#if stateBusy}<span class="spinner" style="width:13px;height:13px;border-width:2px"></span>
            {:else if issue.state === 'open'}<CircleSlash size={14} /> Close issue
            {:else}<CircleDot size={14} /> Reopen issue{/if}
          </button>
          {#if issue.html_url}
            <button class="btn side-action" onclick={() => openExternal(issue!.html_url!)}><ExternalLink size={14} /> Open on GitHub</button>
          {/if}
        </div>

        <div class="card side-box">
          <div class="side-title">Details</div>
          {#if issue.labels.length > 0}
            <div class="side-group">
              <div class="tiny faint semibold">LABELS</div>
              <div class="label-wrap">
                {#each issue.labels as label (label.name)}<span class="label-chip" style={labelCss(label.color)}>{label.name}</span>{/each}
              </div>
            </div>
          {/if}
          {#if issue.assignees?.length}
            <div class="side-group">
              <div class="tiny faint semibold">ASSIGNEES</div>
              {#each issue.assignees as a (a.login)}
                <div class="row"><Avatar user={a} size={18} /><span class="small">{a.login}</span></div>
              {/each}
            </div>
          {/if}
          <div class="side-group">
            <div class="tiny faint semibold">TIMELINE</div>
            <div class="meta-line"><Clock size={12} /><span>Opened {formatDate(issue.created_at)}</span></div>
            {#if issue.closed_at}<div class="meta-line"><CircleCheck size={12} /><span>Closed {formatDate(issue.closed_at)}</span></div>{/if}
          </div>
          <div class="side-group">
            <div class="tiny faint semibold">REPOSITORY</div>
            <div class="meta-line"><Lock size={12} /><span>{owner}/{repo}</span></div>
          </div>
        </div>
      </aside>
    </div>
  {/if}
</div>

<style>
  .issue-view { display: flex; flex-direction: column; gap: 14px; }
  .back-link { display: inline-flex; align-items: center; gap: 6px; align-self: flex-start; background: none; border: none; padding: 0; color: var(--muted); font-size: 12.5px; cursor: pointer; }
  .back-link:hover { color: var(--accent); }
  .issue-head { display: flex; flex-direction: column; gap: 8px; padding-bottom: 4px; }
  .title-row { display: flex; align-items: flex-start; gap: 10px; }
  .title-row h1 { font-size: 23px; line-height: 1.35; letter-spacing: -0.015em; }
  .title-row h1 .num { color: var(--faint); font-weight: 400; }
  .state-icon { margin-top: 4px; display: inline-flex; }
  .state-icon.open { color: var(--green); }
  .state-icon.closed { color: var(--purple); }
  .head-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 12.5px; }
  .issue-layout { display: grid; grid-template-columns: minmax(0, 1fr) 268px; gap: 20px; align-items: start; }
  .main-col { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
  .comment-card { overflow: hidden; }
  .comment-head { display: flex; align-items: center; gap: 8px; padding: 9px 14px; background: var(--panel); border-bottom: 1px solid var(--border-muted); font-size: 12.5px; }
  .comment-body { padding: 15px 16px; font-size: 14px; overflow-wrap: anywhere; }
  .timeline-divider { display: flex; align-items: center; gap: 10px; color: var(--faint); font-size: 11.5px; padding: 2px 4px; }
  .timeline-divider::before, .timeline-divider::after { content: ''; height: 1px; flex: 1; background: var(--border-muted); }
  .compose-card { overflow: hidden; }
  .compose-body { padding: 12px 14px 13px; }
  .compose-foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 8px; }
  .side-col { display: flex; flex-direction: column; gap: 12px; }
  .side-box { padding: 13px 14px; display: flex; flex-direction: column; gap: 9px; }
  .side-title { font-size: 12px; font-weight: 600; color: var(--text); }
  .side-action { width: 100%; justify-content: center; }
  .side-group { display: flex; flex-direction: column; gap: 6px; padding-top: 9px; border-top: 1px solid var(--border-muted); }
  .label-wrap { display: flex; flex-wrap: wrap; gap: 5px; }
  .meta-line { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); }
  @media (max-width: 1080px) {
    .issue-layout { grid-template-columns: minmax(0, 1fr); }
    .side-col { flex-direction: row; flex-wrap: wrap; }
    .side-box { flex: 1; min-width: 220px; }
  }
</style>
