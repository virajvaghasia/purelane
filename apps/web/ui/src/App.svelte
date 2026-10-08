<script lang="ts">
  import { api, type Config } from './lib/api/client';
  import SiteHeader from './lib/components/SiteHeader.svelte';
  import { router } from './lib/router.svelte';
  import About from './routes/About.svelte';
  import Compare from './routes/Compare.svelte';
  import Explore from './routes/Explore.svelte';
  import RedTeam from './routes/RedTeam.svelte';
  import Results from './routes/Results.svelte';

  let config = $state<Config | null>(null);

  // ?present=1: larger type for the talk (brief: present mode).
  $effect(() => {
    const present = new URLSearchParams(router.search).get('present') === '1';
    document.documentElement.classList.toggle('present', present);
  });
  let failed = $state<string | null>(null);

  api
    .config()
    .then((c) => (config = c))
    .catch((e: Error) => (failed = e.message));
</script>

<SiteHeader {config} />

<main id="main">
  {#if failed}
    <p class="failed" role="alert">{failed}</p>
  {:else if config}
    {#if router.route === '/compare'}
      <Compare {config} />
    {:else if router.route === '/redteam' && config.redteam_enabled}
      <RedTeam {config} />
    {:else if router.route === '/results' && config.redteam_enabled}
      <Results />
    {:else if router.route === '/about'}
      <About {config} />
    {:else}
      <Explore {config} />
    {/if}
  {/if}
</main>

<style>
  main {
    max-width: 90rem;
    margin: 0 auto;
    padding: var(--space-4) var(--space-4) var(--space-6);
  }

  @media (max-width: 52rem) {
    main {
      padding: var(--space-3) var(--space-2) var(--space-4);
    }
  }

  .failed {
    max-width: var(--doc-measure);
    padding: var(--space-2);
    background: var(--sheet);
    border: 1px solid var(--held);
    border-radius: var(--radius);
  }
</style>
