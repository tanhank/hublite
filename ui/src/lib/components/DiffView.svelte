<script lang="ts">
  import type { Hunk } from '../types';

  let {
    hunks = [],
    maxLines = 800,
    selectable = false,
    picked = {},
    hunkLabel = 'Stage hunk',
    busy = false,
    onpick = undefined,
    onhunk = undefined,
  }: {
    hunks?: Hunk[];
    maxLines?: number;
    selectable?: boolean;
    picked?: Record<string, boolean>;
    hunkLabel?: string;
    busy?: boolean;
    onpick?: ((key: string) => void) | undefined;
    onhunk?: ((hunkIndex: number, lines: number[]) => void) | undefined;
  } = $props();

  type Row =
    | { kind: 'hunk'; hunkIndex: number; changeLines: number[]; old_no: null; new_no: null; text: string }
    | { kind: 'ctx' | 'add' | 'del'; hunkIndex: number; lineIndex: number; old_no: number | null; new_no: number | null; text: string; noNewline: boolean };

  const built = $derived.by(() => {
    const rows: Row[] = [];
    let hidden = 0;
    hunks.forEach((hunk, hunkIndex) => {
      const changeLines = hunk.lines.map((ln, li) => (ln.kind !== 'ctx' ? li : -1)).filter((li) => li >= 0);
      rows.push({
        kind: 'hunk',
        hunkIndex,
        changeLines,
        old_no: null,
        new_no: null,
        text: `@@ -${hunk.old_start},${hunk.old_lines} +${hunk.new_start},${hunk.new_lines} @@${hunk.header ? ' ' + hunk.header : ''}`,
      });
      hunk.lines.forEach((line, lineIndex) => {
        if (rows.length >= maxLines) {
          hidden += 1;
          return;
        }
        rows.push({
          kind: line.kind,
          hunkIndex,
          lineIndex,
          old_no: line.old_no,
          new_no: line.new_no,
          text: line.text,
          noNewline: !!line.no_newline,
        });
      });
    });
    return { rows, hidden };
  });
</script>

<div class="diff-wrap">
  <table class="diff-table">
    <tbody>
      {#each built.rows as row, i (i)}
        {#if row.kind === 'hunk'}
          <tr class="diff-hunk">
            <td colspan="3">
              <div class="hunk-row">
                <span class="hunk-title">{row.text}</span>
                {#if selectable}
                  <button
                    class="hunk-btn"
                    onclick={() => onhunk?.(row.hunkIndex, row.changeLines)}
                    disabled={busy || row.changeLines.length === 0}
                    title={`${hunkLabel} (${row.changeLines.length} changed lines)`}
                  >
                    {hunkLabel}
                  </button>
                {/if}
              </div>
            </td>
          </tr>
        {:else}
          {@const key = `${row.hunkIndex}:${row.lineIndex}`}
          <tr class:diff-line-add={row.kind === 'add'} class:diff-line-del={row.kind === 'del'}>
            <td class="ln">{row.old_no ?? ''}</td>
            <td class="ln">{row.new_no ?? ''}</td>
            <td class="code">
              {#if selectable && row.kind !== 'ctx'}
                <button
                  class="line-pick"
                  class:picked={picked[key]}
                  onclick={() => onpick?.(key)}
                  aria-pressed={picked[key] ? 'true' : 'false'}
                  title={picked[key] ? 'Remove line from selection' : 'Add line to selection'}
                  aria-label="Select changed line"
                >{picked[key] ? '✓' : ''}</button>
              {/if}
              <span class="diff-marker">{row.kind === 'add' ? '+' : row.kind === 'del' ? '−' : ' '}</span>{row.text || ' '}
            </td>
          </tr>
          {#if row.noNewline}
            <tr class="diff-no-newline"><td class="ln"></td><td class="ln"></td><td class="code">\ No newline at end of file</td></tr>
          {/if}
        {/if}
      {/each}
    </tbody>
  </table>
  {#if built.hidden > 0}
    <div class="diff-more muted small">… {built.hidden} more lines hidden for speed. Open the file on GitHub to see everything.</div>
  {/if}
</div>

<style>
  .diff-more { padding: 8px 12px; border-top: 1px solid var(--border-muted); font-family: var(--sans); background: var(--panel); }
  .hunk-row { display: flex; align-items: center; gap: 8px; }
  .hunk-title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .hunk-btn { font: inherit; font-size: 11px; font-weight: 600; font-family: var(--sans); padding: 1px 7px; border-radius: 5px; border: 1px solid color-mix(in srgb, var(--accent) 45%, var(--border)); background: var(--accent-soft); color: var(--accent); cursor: pointer; white-space: nowrap; }
  .hunk-btn:hover:not(:disabled) { background: var(--accent); color: #fff; }
  .hunk-btn:disabled { opacity: 0.5; cursor: default; }
  .line-pick { width: 14px; height: 14px; padding: 0; margin-right: 4px; display: inline-grid; place-items: center; vertical-align: middle; font-size: 10px; line-height: 1; border-radius: 3px; border: 1px solid var(--border-strong); background: var(--bg); color: #fff; cursor: pointer; }
  .line-pick.picked { background: var(--accent); border-color: var(--accent); }
  .diff-no-newline td.code { color: var(--faint); font-style: italic; }
</style>
