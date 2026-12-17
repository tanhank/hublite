<script lang="ts">
  import type { Snippet } from 'svelte';
  import { X } from '@lucide/svelte';
  import { closeModal } from '../app.svelte';

  let {
    title,
    subtitle = '',
    wide = false,
    children,
    footer,
  }: {
    title: string;
    subtitle?: string;
    wide?: boolean;
    children: Snippet;
    footer?: Snippet;
  } = $props();
</script>

<div
  class="scrim"
  role="presentation"
  onmousedown={(e) => {
    if (e.target === e.currentTarget) closeModal();
  }}
>
  <div class="modal" class:wide role="dialog" aria-modal="true" aria-label={title}>
    <div class="modal-head">
      <div class="grow">
        <h2>{title}</h2>
        {#if subtitle}<div class="muted small mt-4">{subtitle}</div>{/if}
      </div>
      <button class="btn btn-ghost btn-icon btn-sm" onclick={closeModal} title="Close" aria-label="Close"><X size={16} /></button>
    </div>
    <div class="modal-body">
      {@render children()}
    </div>
    {#if footer}
      <div class="modal-foot">{@render footer()}</div>
    {/if}
  </div>
</div>
