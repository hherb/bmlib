# bmlib.org

The site is plain HTML, CSS, and a small script for copying install commands. Cloudflare publishes only `public/`, so the site has no build step or runtime dependencies.

## Preview

Use Wrangler to preview the site with the same routing and response headers as the deployed site.

```sh
npx wrangler dev --config website/wrangler.jsonc
```

Open <http://localhost:8787/>. For a quick preview with Python, run `python3 -m http.server 8787 --directory website/public`.

## Deploy on Cloudflare Workers Free

Use the Cloudflare account that manages the `bmlib.org` zone.

```sh
npx wrangler login
npx wrangler deploy --config website/wrangler.jsonc --dry-run
npx wrangler deploy --config website/wrangler.jsonc
```

Wrangler attaches `bmlib.org` as a custom domain on deploy. Cloudflare creates the DNS record and provisions the certificate. The Worker serves only static assets, which Cloudflare offers on the Free plan. [Static Assets pricing](https://developers.cloudflare.com/workers/platform/pricing/#static-assets) · [Custom Domain instructions](https://developers.cloudflare.com/workers/configuration/routing/custom-domains/)

After the domain becomes active, check that `https://bmlib.org/` loads, the artwork and styles appear, and an unknown path returns HTTP 404 with the site's error page.

## Artwork

The hero image was made with the built-in OpenAI image generation tool and exported in two WebP sizes. The social preview uses a crop of the same artwork.

> Original editorial photograph for the homepage of an open-source biomedical literature software project. Tall portrait 4:5 or 3:4 composition. A single cream scientific article sheet, with plausible tiny but unreadable text lines in two columns and a sparse technical figure, caught between several large upright translucent teal and pale lime optical glass slabs. One large round optical glass lens refracts the paper near its lower left, with a few overlapping thin sheets beneath. Photorealistic physical studio still life, rich dark evergreen backdrop, sharp studio light from upper right, tinted transmitted sunlight and refraction, deep shadows at edges, controlled warm paper highlights, quiet scholarly mood. The objects form a bold central silhouette from the top middle to bottom middle. Elevated editorial photography, materially tactile, visually dramatic but simple. Full bleed, no border, no text overlays, no logos, no people, no digital HUD, no decorative typography. Palette dominated by dark pine green and muted pale green.
