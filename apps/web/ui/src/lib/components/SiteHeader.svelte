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

  // The server's notice, its first clause in bold: "Rule scorer, not the trained … model".
  const lead = $derived(config?.notice?.split(',')[0] ?? '');
  const rest = $derived(config?.notice?.slice(lead.length) ?? '');

  function go(event: MouseEvent, href: string) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    navigate(href);
  }
</script>

<a class="skip" href="#main">Skip to content</a>
<header>
  <div class="bar">
    <a class="mark" href="/" onclick={(e) => go(e, '/')} aria-label="Purelane, home">PURELANE</a>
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
    {#if config?.notice}
      <p class="notice">
        <span><strong>{lead}</strong>{rest}</span>
        <a href="/about" onclick={(e) => go(e, '/about')}>why</a>
      </p>
    {/if}
  </div>
</header>

<style>
  .skip {
    position: absolute;
    left: var(--space-2);
    top: -3rem;
    z-index: 2;
    padding: var(--space-1) var(--space-2);
    background: var(--amber);
    color: var(--night);
    border-radius: 4px;
  }

  .skip:focus {
    top: var(--space-1);
  }

  header {
    position: sticky;
    top: 0;
    z-index: 10;
    background: var(--paper);
    color: var(--ink);
    border-bottom: 1px solid var(--paper-edge);
  }

  .bar {
    max-width: 90rem;
    margin: 0 auto;
    padding: 0 var(--space-4);
    min-height: 4rem;
    display: flex;
    align-items: stretch;
    gap: var(--space-4);
    flex-wrap: wrap;
  }

  .mark {
    display: flex;
    align-items: center;
    color: var(--night);
    text-decoration: none;
    font-family: var(--font-board);
    font-weight: 600;
    font-size: 1.125rem;
    letter-spacing: 0.14em;
  }

  nav,
  ul {
    display: flex;
  }

  ul {
    gap: 0.25rem;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  nav a {
    display: flex;
    align-items: center;
    height: 100%;
    padding: 0 var(--space-2);
    color: var(--slate);
    text-decoration: none;
    font-weight: 700;
    white-space: nowrap;
    border-bottom: 3px solid transparent;
  }

  nav a:hover {
    color: var(--ink);
  }

  nav a[aria-current='page'] {
    color: var(--ink);
    border-bottom-color: var(--amber);
  }

  nav a:focus-visible,
  .mark:focus-visible,
  .notice a:focus-visible {
    outline: 2px solid var(--night);
    outline-offset: -2px;
  }

  .notice {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    margin-left: auto;
    color: var(--slate);
    font-size: var(--step--2);
  }

  .notice strong {
    color: var(--ink);
  }

  .notice a {
    color: var(--ink);
    text-decoration-color: var(--amber);
    text-decoration-thickness: 2px;
  }

  @media (max-width: 52rem) {
    header {
      position: static;
    }

    .bar {
      padding: var(--space-1) var(--space-2) 0;
      gap: 0 var(--space-2);
    }

    .notice {
      order: 3;
      width: 100%;
      margin: 0;
      padding: 0.25rem 0 var(--space-1);
    }

    nav {
      width: 100%;
    }

    ul {
      width: 100%;
      justify-content: space-between;
      gap: 0;
    }

    nav a {
      min-height: 2.75rem;
      padding: 0 0.35rem;
      font-size: var(--step--1);
    }
  }
</style>
