// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

import tailwindcss from '@tailwindcss/vite';

// https://astro.build/config
export default defineConfig({
  site: 'https://mcp-tool-shop-org.github.io',
  base: '/sprite-foundry',
  integrations: [
    starlight({
      title: 'Sprite Foundry',
      description: 'Sprite Foundry handbook',
      social: [
        { icon: 'github', label: 'GitHub', href: 'https://github.com/mcp-tool-shop-org/sprite-foundry' },
      ],
      sidebar: [
        { label: 'Handbook', items: [{ autogenerate: { directory: 'handbook' } }] },
      ],
      customCss: ['./src/styles/starlight-custom.css'],
      components: {
        Search: './src/components/Search.astro',
      },
      disable404Route: true,
    }),
  ],
  vite: {
    plugins: [tailwindcss()]
  }
});
