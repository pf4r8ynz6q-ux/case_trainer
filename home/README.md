# sinknuckle.org home page

A static page (the picture that opens the Case Trainer) served by its own small Cloudflare
Worker: files only, no code, no container. Projects live on their own subdomains with their own
Workers, for example the Case Trainer on `trainer.sinknuckle.org` (the rest of this repository).

| File | What it is |
| `public/index.html` | the page |
| `public/home.css` | its style (light and dark follow the device) |
| `public/404.html` | shown for addresses that do not exist |
| `public/_headers` | security and cache headers |
| `public/images/` | the picture in several sizes (made by `tools/make_landing_images.py`) |
| `wrangler.jsonc` | the Worker: serves `public/` on `sinknuckle.org` |

## First setup (once)

1. **Free the domain**: in the Case Trainer's `wrangler.jsonc` (one folder up) keep only
   `trainer.sinknuckle.org` in `routes`, and deploy it. In the dashboard, check that
   Workers & Pages > case-trainer > Settings > Domains & Routes no longer lists `sinknuckle.org`.
   A hostname can belong to one Worker only.
2. **Create the Worker from Git**: Workers & Pages > Create > Import a repository > this repo.
   - Project name: `sinknuckle-home`
   - Root directory: `home`
   - Build command: (leave empty)
   - Deploy command: `npx wrangler deploy`
   Or from your computer: `cd home`, `npm install`, `npx wrangler deploy`.
3. The deploy adds `sinknuckle.org` as the Worker's custom domain (DNS and certificate are
   created by Cloudflare).

## Redirect for old Case Trainer links

Old bookmarks such as `sinknuckle.org/quizzes` are sent on by a Redirect Rule (Rules > Redirect
Rules), type **Dynamic**, status 301, "Preserve query string" ticked:

    (http.host eq "sinknuckle.org" and (
      starts_with(http.request.uri.path, "/quiz") or
      starts_with(http.request.uri.path, "/start/") or
      starts_with(http.request.uri.path, "/results/") or
      starts_with(http.request.uri.path, "/stats") or
      starts_with(http.request.uri.path, "/reference") or
      starts_with(http.request.uri.path, "/guide") or
      starts_with(http.request.uri.path, "/account") or
      starts_with(http.request.uri.path, "/login") or
      starts_with(http.request.uri.path, "/logout") or
      starts_with(http.request.uri.path, "/register") or
      starts_with(http.request.uri.path, "/forgot") or
      starts_with(http.request.uri.path, "/reset/") or
      starts_with(http.request.uri.path, "/verify/")))

    URL: concat("https://trainer.sinknuckle.org", http.request.uri.path)

Everything else on `sinknuckle.org` (new pages you add here) is left alone.
