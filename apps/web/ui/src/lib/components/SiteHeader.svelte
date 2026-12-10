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

  const running = $derived(
    config === null
      ? null
      : config.model_kind === 'rule'
        ? 'Rule scorer'
        : config.model_kind === 'onnx'
          ? 'Trained detector · ONNX'
          : 'Trained detector',
  );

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
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
        <rect width="20" height="20" rx="5" fill="#111714" />
        <path d="M6.5 4.5v11M13.5 4.5v11" stroke="#fff" stroke-width="1.6" stroke-linecap="round" />
        <path d="M10 6v2.2M10 11.8V14" stroke="#5fd3a6" stroke-width="1.6" stroke-linecap="round" />
      </svg>
      <span>Purelane</span>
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
    {#if config?.notice}
      <p class="notice">
        <span><strong>{lead}</strong>{rest}</span>
        <a href="/about" onclick={(e) => go(e, '/about')}>why</a>
      </p>
    {:else if running}
      <p class="running" title={config?.model}>
        <span class="led" aria-hidden="true"></span>{running}
      </p>
    {/if}
  </div>
</header>

<style>
  .skip {
    position: absolute;
    left: var(--space-4);
    top: -3rem;
    z-index: 20;
    padding: var(--space-2) var(--space-3);
    background: var(--ink);
    color: #fff;
    border-radius: var(--radius);
  }

  .skip:focus {
    top: var(--space-2);
  }

  header {
    position: sticky;
    top: 0;
    z-index: 10;
    background: var(--surface);
    border-bottom: 1px solid var(--line);
  }

  .bar {
    max-width: var(--page-max);
    margin: 0 auto;
    padding: 0 var(--space-6);
    min-height: var(--header-h);
    display: flex;
    align-items: stretch;
    gap: var(--space-6);
  }

  .mark {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    color: var(--ink);
    text-decoration: none;
    font-size: var(--text-md);
    font-weight: 600;
    letter-spacing: -0.01em;
  }

  nav,
  ul {
    display: flex;
  }

  ul {
    gap: var(--space-1);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  nav a {
    position: relative;
    display: flex;
    align-items: center;
    height: 100%;
    padding: 0 var(--space-3);
    color: var(--muted);
    text-decoration: none;
    font-weight: 500;
    white-space: nowrap;
    transition: color 120ms ease-out;
  }

  nav a:hover {
    color: var(--ink);
  }

  nav a[aria-current='page'] {
    color: var(--ink);
  }

  nav a[aria-current='page']::after {
    content: '';
    position: absolute;
    left: var(--space-3);
    right: var(--space-3);
    bottom: -1px;
    height: 2px;
    background: var(--ink);
    border-radius: 2px 2px 0 0;
  }

  nav a:focus-visible,
  .mark:focus-visible {
    outline-offset: -4px;
    border-radius: var(--radius);
  }

  .notice,
  .running {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    margin-left: auto;
    color: var(--muted);
    font-size: var(--text-sm);
  }

  .notice strong {
    color: var(--ink);
    font-weight: 600;
  }

  .running {
    white-space: nowrap;
  }

  .led {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--lane);
    box-shadow: 0 0 0 3px var(--lane-wash);
  }

  @media (max-width: 52rem) {
    header {
      position: static;
    }

    .bar {
      flex-wrap: wrap;
      padding: var(--space-2) var(--space-4) 0;
      gap: 0 var(--space-4);
    }

    .mark {
      min-height: 2.5rem;
    }

    .notice,
    .running {
      min-height: 2.5rem;
    }

    nav {
      order: 3;
      width: 100%;
      overflow-x: auto;
    }

    nav a {
      min-height: 2.75rem;
      padding: 0 var(--space-2);
    }

    nav a[aria-current='page']::after {
      left: var(--space-2);
      right: var(--space-2);
    }
  }
</style>
