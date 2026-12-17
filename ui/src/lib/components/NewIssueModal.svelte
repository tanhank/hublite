<script lang="ts">
  import { CircleAlert, Send, CircleDot } from '@lucide/svelte';
  import { call, errText } from '../bridge';
  import { app, navigate, notifyIssuesChanged, toast } from '../app.svelte';
  import type { IssueSummary } from '../types';
  import ModalShell from './ModalShell.svelte';

  let { owner, repo }: { owner: string; repo: string } = $props();

  let title = $state('');
  let body = $state('');
  let busy = $state(false);
  let error = $state<string | null>(null);

  async function submit() {
    if (busy || !title.trim()) return;
    busy = true;
    error = null;
    try {
      const issue = await call<IssueSummary>('issue.create', { owner, repo, title, body });
      notifyIssuesChanged();
      toast(`Opened issue #${issue.number}.`, 'success');
      const route = app.route;
      if (route.name === 'repo' && route.owner === owner && route.repo === repo) {
        navigate({ ...route, tab: 'issues', issue: issue.number, pull: undefined });
      } else {
        navigate({ name: 'repo', owner, repo, tab: 'issues', issue: issue.number });
      }
    } catch (err) {
      error = errText(err);
    } finally {
      busy = false;
    }
  }

  function onKey(event: KeyboardEvent) {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      submit();
    }
  }
</script>

<ModalShell title="New issue" subtitle={`${owner}/${repo}`} wide>
  {#if error}<div class="error-box form-error"><CircleAlert size={15} /><span>{error}</span></div>{/if}
  <div class="form-row">
    <label class="field-label" for="new-issue-title">Title</label>
    <input id="new-issue-title" class="input" placeholder="Something is broken, or could be better…" bind:value={title} onkeydown={onKey} />
  </div>
  <div class="form-row">
    <label class="field-label" for="new-issue-body">Description <span class="muted" style="font-weight:400">(Markdown supported)</span></label>
    <textarea id="new-issue-body" class="input" rows="8" placeholder="What happened? What did you expect? Include steps to reproduce if it's a bug…" bind:value={body} onkeydown={onKey}></textarea>
  </div>
  {#snippet footer()}
    <span class="tiny faint grow">Ctrl+Enter to submit · opens the issue immediately</span>
    <button class="btn" onclick={() => (app.modal = null)} disabled={busy}>Cancel</button>
    <button class="btn btn-primary" onclick={submit} disabled={busy || !title.trim()}>
      {#if busy}<span class="spinner" style="width:13px;height:13px;border-width:2px"></span>{:else}<CircleDot size={14} />{/if}
      Create issue
    </button>
  {/snippet}
</ModalShell>
