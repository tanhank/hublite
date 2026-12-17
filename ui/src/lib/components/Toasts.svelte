<script lang="ts">
  import { X, CheckCircle2, CircleAlert, Info } from '@lucide/svelte';
  import { app, dismissToast } from '../app.svelte';
</script>

{#if app.toasts.length > 0}
  <div class="toasts" aria-live="polite">
    {#each app.toasts as t (t.id)}
      <div class="toast {t.kind}">
        {#if t.kind === 'success'}<CheckCircle2 size={16} class="icon-green" />
        {:else if t.kind === 'error'}<CircleAlert size={16} class="icon-red" />
        {:else}<Info size={16} class="icon-accent" />{/if}
        <span class="grow">{t.message}</span>
        <button onclick={() => dismissToast(t.id)} title="Dismiss" aria-label="Dismiss"><X size={14} /></button>
      </div>
    {/each}
  </div>
{/if}
