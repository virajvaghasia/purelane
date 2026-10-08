import '@fontsource/atkinson-hyperlegible-next/400.css';
import '@fontsource/atkinson-hyperlegible-next/700.css';
import '@fontsource/martian-mono/400.css';
import '@fontsource/martian-mono/600.css';
import './lib/styles/tokens.css';
import './lib/styles/base.css';
import './lib/styles/ui.css';
import { mount } from 'svelte';
import App from './App.svelte';

const target = document.getElementById('app');
if (!target) throw new Error('missing #app');
export default mount(App, { target });
