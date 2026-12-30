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
        : 'Live model: the trained detector',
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
      <!-- The same mark as public/favicon.svg: lines of text, one struck out. -->
      <svg width="24" height="24" viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="7" fill="#1c1b19" />
        <rect x="7" y="9" width="18" height="2.5" rx="1.25" fill="#f4f1ea" />
        <rect x="7" y="21" width="12" height="2.5" rx="1.25" fill="#f4f1ea" />
        <rect x="7" y="15" width="18" height="2.5" rx="1.25" fill="#f4f1ea" opacity="0.35" />
        <rect x="5" y="15.25" width="22" height="2" rx="1" fill="#d9480f" />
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
    <a
      class="repo"
      href="https://github.com/virajvaghasia/purelane"
      target="_blank"
      rel="noopener noreferrer"
      aria-label="Source on GitHub"
    >
      <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path
          d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12"
        />
      </svg>
      <span>Source</span>
    </a>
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
    color: var(--on-ink);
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

  .mark svg {
    border-radius: 6px;
    box-shadow: 0 0 0 1px var(--mark-ring);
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

  .repo {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-left: auto;
    color: var(--muted);
    font-size: var(--text-sm);
    text-decoration: none;
    white-space: nowrap;
  }

  .notice + .repo,
  .running + .repo {
    margin-left: 0;
  }

  .repo:hover {
    color: var(--ink);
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
    .running,
    .repo {
      min-height: 2.75rem;
    }

    .repo {
      order: 4;
    }

    nav {
      order: 3;
      flex: 1 1 60%;
      min-width: 0;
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
