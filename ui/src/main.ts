import { mount } from 'svelte';
import './app.css';
import App from './App.svelte';
import { installBridge } from './lib/bridge';
import { applyTheme } from './lib/app.svelte';

installBridge();
applyTheme();

const app = mount(App, { target: document.getElementById('app')! });

export default app;
