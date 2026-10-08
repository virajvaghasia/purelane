<script lang="ts">
  import type { Config } from '../api/client';
  import { navigate, router } from '../router.svelte';

  let { config }: { config: Config | null } = $props();

  const links = $derived([
    { href: '/', label: 'Explore' },
    { href: '/compare', label: 'Compare' },
    ...(config?.redteam_enabled
      ? [
          { href: '/redteam', label: 'Red team' },
          { href: '/results', label: 'Results' },
        ]
      : []),
    { href: '/about', label: 'About' },
  ] as const);

  function go(event: MouseEvent, href: string) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    navigate(href);
  }
</script>

<a class="skip" href="#main">Skip to content</a>
<header>
  <div class="bar">
    <a class="mark" href="/" onclick={(e) => go(e, '/')} aria-label="Purelane, home">
      <span class="lanes" aria-hidden="true"></span>Purelane
    </a>
    <nav aria-label="Main">
      <ul>
        {#each links as link (link.href)}
          <li>
            <a
              href={link.href}
              onclick={(e) => go(e, link.href)}
              aria-current={router.route === link.href ? 'page' : undefined}>{link.label}</a
            >
          </li>
        {/each}
      </ul>
    </nav>
  </div>
  {#if config?.notice}
    <p class="notice">
      <strong>{config.notice}.</strong>
      The app is running the rule baseline until a trained checkpoint is configured;
      <a href="/about" onclick={(e) => go(e, '/about')}>what this means</a>.
    </p>
  {/if}
</header>

<style>
  .skip {
    position: absolute;
    left: var(--space-2);
    top: -3rem;
    padding: var(--space-1) var(--space-2);
    background: var(--ink);
    color: var(--sheet);
    border-radius: var(--radius);
  }

  .skip:focus {
    top: var(--space-1);
  }

  header {
    background: var(--sheet);
    border-bottom: 1px solid var(--seam);
  }

  .bar {
    max-width: 82rem;
    margin: 0 auto;
    padding: var(--space-2) var(--space-3);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
    flex-wrap: wrap;
  }

  .mark {
    display: inline-flex;
    align-items: center;
    gap: 0.6rem;
    color: var(--ink);
    text-decoration: none;
    font-weight: 700;
    font-size: var(--step-0);
    letter-spacing: -0.01em;
  }

  /* Two lane lines: the clean lane and the held lane. */
  .lanes {
    width: 0.7rem;
    height: 1.3rem;
    border-left: 3px solid var(--lane);
    border-right: 3px solid var(--held);
  }

  ul {
    display: flex;
    gap: var(--space-3);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  nav a {
    color: var(--slate);
    text-decoration: none;
    padding-block: 0.25rem;
    border-bottom: 2px solid transparent;
  }

  nav a:hover {
    color: var(--ink);
  }

  nav a[aria-current='page'] {
    color: var(--ink);
    border-bottom-color: var(--lane);
  }

  .notice {
    max-width: 82rem;
    margin: 0 auto;
    padding: var(--space-1) var(--space-3) var(--space-2);
    color: var(--slate);
    font-size: var(--step--2);
  }

  .notice strong {
    color: var(--ink);
  }
</style>
