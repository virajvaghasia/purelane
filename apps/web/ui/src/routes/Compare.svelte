<script lang="ts">
  import type { Config } from '../lib/api/client';

  let { config }: { config: Config } = $props();
</script>

<h1>Compare</h1>
<p>Purelane next to {config.baselines[0]?.label ?? 'a baseline'}: coming in the next step.</p>
