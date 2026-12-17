<script lang="ts">
  import { onMount } from 'svelte';
  import { CircleAlert, GitPullRequest, GitBranch, ArrowRight } from '@lucide/svelte';
  import { call, errText } from '../bridge';
  import { app, navigate, notifyPullsChanged, toast } from '../app.svelte';
  import type { PullSummary } from '../types';
  import ModalShell from './ModalShell.svelte';

  let { owner, repo, head = '', base = 'main' }: { owner: string; repo: string; head?: string; base?: string } = $props();

  let title = $state('');
  let headRef = $state('');
  let baseRef = $state('');
  let body = $state('');
  let draft = $state(false);
  let busy = $state(false);
  let error = $state<string | null>(null);
  let branches = $state<string[]>([]);

  onMount(() => {
    headRef = head;
    baseRef = base;
    call<string[]>('repo.branches', { owner, repo })
      .then((rows) => (branches = rows))
      .catch(() => {
        /* suggestions are optional */
      });
  });

  const canSubmit = $derived(!!title.trim() && !!headRef.trim() && !!baseRef.trim() && headRef.trim() !== baseRef.trim());

  async function submit() {
    if (busy || !canSubmit) return;
    busy = true;
    error = null;
    try {
      const pr = await call<PullSummary>('pull.create', {
        owner, repo,
        title,
        head: headRef.trim(),
        base: baseRef.trim(),
        body,
        draft,
      });
      notifyPullsChanged();
      toast(`Opened pull request #${pr.number}.`, 'success');
      const route = app.route;
      if (route.name === 'repo' && route.owner === owner && route.repo === repo) {
        navigate({ ...route, tab: 'pulls', pull: pr.number, issue: undefined });
      } else {
        navigate({ name: 'repo', owner, repo, tab: 'pulls', pull: pr.number });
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

<ModalShell title="New pull request" subtitle={`${owner}/${repo}`} wide>
  {#if error}<div class="error-box form-error"><CircleAlert size={15} /><span>{error}</span></div>{/if}

  <div class="branch-pair-row">
    <div class="form-row grow">
      <label class="field-label" for="pr-base">Base branch <span class="muted" style="font-weight:400">(merge into)</span></label>
      <div class="input-icon-wrap">
        <GitBranch size={13} class="muted" />
        <input id="pr-base" class="input inner" list="pr-branches" placeholder="main" bind:value={baseRef} onkeydown={onKey} spellcheck="false" />
      </div>
    </div>
    <span class="pair-arrow"><ArrowRight size={16} class="muted" /></span>
    <div class="form-row grow">
      <label class="field-label" for="pr-head">Compare branch <span class="muted" style="font-weight:400">(your changes)</span></label>
      <div class="input-icon-wrap">
        <GitBranch size={13} class="muted" />
        <input id="pr-head" class="input inner" list="pr-branches" placeholder="feature-branch" bind:value={headRef} onkeydown={onKey} spellcheck="false" />
      </div>
    </div>
  </div>
  <datalist id="pr-branches">
    {#each branches as b (b)}<option value={b}></option>{/each}
  </datalist>
  {#if branches.length > 0 && headRef === baseRef}
    <div class="form-hint mb-12" style="margin-top:-8px">Pick a different compare branch. Open <strong>Changes</strong> to create and switch to a branch first.</div>
  {/if}

  <div class="form-row">
    <label class="field-label" for="pr-title">Title</label>
    <input id="pr-title" class="input" placeholder="Summarize your changes" bind:value={title} onkeydown={onKey} />
  </div>
  <div class="form-row">
    <label class="field-label" for="pr-body">Description <span class="muted" style="font-weight:400">(Markdown supported)</span></label>
    <textarea id="pr-body" class="input" rows="6" placeholder="What changed, and why?" bind:value={body} onkeydown={onKey}></textarea>
  </div>
  <label class="checkbox-row">
    <input type="checkbox" bind:checked={draft} /> Create as draft
  </label>
  {#snippet footer()}
    <span class="tiny faint grow">Ctrl+Enter to submit</span>
    <button class="btn" onclick={() => (app.modal = null)} disabled={busy}>Cancel</button>
    <button class="btn btn-primary" onclick={submit} disabled={busy || !canSubmit}>
      {#if busy}<span class="spinner" style="width:13px;height:13px;border-width:2px"></span>{:else}<GitPullRequest size={14} />{/if}
      Create pull request
    </button>
  {/snippet}
</ModalShell>

<style>
  .branch-pair-row { display: flex; align-items: flex-end; gap: 8px; margin-bottom: 14px; }
  .branch-pair-row .form-row { margin-bottom: 0; }
  .pair-arrow { display: inline-flex; margin-bottom: 9px; flex: 0 0 auto; }
  .input-icon-wrap { position: relative; display: flex; align-items: center; }
  .input-icon-wrap :global(svg) { position: absolute; left: 9px; pointer-events: none; }
  .input-icon-wrap .inner { padding-left: 29px; font-family: var(--mono); font-size: 12.5px; }
  @media (max-width: 540px) {
    .branch-pair-row { flex-direction: column; align-items: stretch; }
    .pair-arrow { display: none; }
  }
</style>
