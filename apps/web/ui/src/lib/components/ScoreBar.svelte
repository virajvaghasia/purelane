<script lang="ts">
  import { position, score } from '../document';

  let {
    value,
    threshold,
    removed,
    label,
  }: { value: number; threshold: number; removed: boolean; label: string } = $props();
</script>

<span
  class="bar"
  class:removed
  role="img"
  aria-label="{label}: score {score(value)}, threshold {score(threshold)}{removed ? ', held' : ''}"
>
  <span class="fill" style:width={position(value)}></span>
  <span class="tick" style:left={position(threshold)}></span>
</span>

<style>
  .bar {
    position: relative;
    display: block;
    height: 0.5rem;
    background: var(--sheet);
    box-shadow: inset 0 0 0 1px var(--seam);
    border-radius: var(--radius);
  }

  .fill {
    position: absolute;
    inset: 0 auto 0 0;
    background: var(--lane);
    border-radius: var(--radius);
  }

  .removed .fill {
    background: var(--held);
  }

  .tick {
    position: absolute;
    top: -0.2rem;
    bottom: -0.2rem;
    width: 2px;
    margin-left: -1px;
    background: var(--ink);
  }
</style>
