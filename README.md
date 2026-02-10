# Squarespace → Astro Migration (Scraper + Rebuild Guide)

This repo contains a **Squarespace-aware scraper** and a **repeatable migration workflow** for moving a Squarespace site into a self-hosted Astro site with full control over content, assets, styling, and deployment.

Squarespace export is lossy. This approach captures **what actually exists** on the live site (HTML, CSS, JS, images, fonts), so you can rebuild cleanly without guessing.

Repo: `fmorrisey/squarespacescaper`

---

## What This Project Is

- A **full-site snapshot tool** (HTML, CSS, JS, images, fonts)
- A migration workflow (not a one-click clone)
- A way to preserve content **and** visual identity (colors, layout patterns)
- Friendly to being dropped into a “migration” repo and reused later

## What This Project Is Not

- Not a perfect HTML → Markdown converter
- Not a pixel-perfect Squarespace DOM clone
- Not a CMS replacement

You rebuild **patterns and intent**, not Squarespace markup.

---

## Repo Structure

Current files in this repo: `.gitignore`, `LICENSE`, `README.md`, `requirements.txt`, and **`squarespace_scarper.py`**.

Expected generated output (you create this):
```text
mirror/
  pages/        # saved HTML pages
  assets/       # CSS, JS, images, fonts
  meta/         # crawl metadata (pages, assets, url map)
```

---

## Prerequisites

- Python **3.10+**
- pip

---

## Setup

### 1. Create and activate a virtual environment (recommended)

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

If you hit: `ModuleNotFoundError: No module named 'bs4'`, it means step 2 didn’t run in the environment you’re executing with.

---

## Run the Scraper

**Important:** The script filename in this repo is `squarespace_scarper.py` (not `squarespace_scraper.py`).

### Basic usage

```bash
python3 squarespace_scarper.py \
  --base https://www.forrestmorrisey.com \
  --out mirror \
  --delay 0.5 \
  --max-pages 500
```

### Options

| Flag           | Meaning                                     |
| -------------- | ------------------------------------------- |
| `--base`       | Base URL of the Squarespace site            |
| `--out`        | Output directory (default: `mirror`)        |
| `--delay`      | Delay between requests (be polite)          |
| `--max-pages`  | Max pages to crawl                          |
| `--no-sitemap` | Ignore sitemap and crawl by following links |

---

## Expected Output

After a successful run:

```text
mirror/
├─ pages/
│  ├─ index.html
│  ├─ projects.html
│  ├─ explore.html
│  ├─ iat-2020.html
│  └─ ...
├─ assets/
│  ├─ *.css
│  ├─ *.js
│  ├─ *.jpg / *.png / *.svg
│  └─ *.woff2
└─ meta/
   ├─ pages.txt
   ├─ assets.txt
   └─ url_map.jsonl
```

Quick sanity check:

- Open `mirror/pages/index.html` in a browser
- Click around
- Confirm images load and pages render

---

## Troubleshooting

### Pages missing?

1. Run without sitemap:

```bash
python3 squarespace_scarper.py --base https://www.forrestmorrisey.com --out mirror --no-sitemap
```

2. Increase crawl budget:

```bash
python3 squarespace_scarper.py --base https://www.forrestmorrisey.com --out mirror --max-pages 1000
```

### Lots of 403 / blocked assets?

- Reduce request rate:

```bash
--delay 1.0
```

---

## Migration Workflow (Using the Snapshot)

The snapshot is **read-only truth**. Don’t edit `mirror/`. Use it to extract clean content and assets into your Astro repo.

### Step 1. Create a route mapping

Make a mapping doc in your Astro repo: `docs/migration-map.md`:

```text
/                → src/pages/index.astro
/projects        → src/content/portfolio/*
/explore         → src/pages/adventures/index.astro
/iat-2020        → src/content/adventures/iat-2020.md
/blog            → src/content/writing/*
/browse          → src/pages/photography/index.astro
/portraits       → src/content/photography/portraits.md
/climatestrike   → src/content/photography/climate-strike.md
/about           → src/pages/about.astro
/services        → src/pages/contact.astro
/social-feeds    → src/pages/social.astro
```

### Step 2. Pull the color scheme (the green accent)

Search mirrored CSS for the green accent and header underline rules:

```bash
grep -R "#00ff" mirror/assets
grep -R "rgb(" mirror/assets
```

Then set Astro theme tokens (example):

```css
:root {
  --bg: #0B0D10;
  --surface: #141824;
  --text: #E7EAF0;
  --muted: #A6ADBB;
  --border: #232A3A;
  --accent: #00FF71; /* adjust if your CSS search shows a different exact value */
}
```

Use `--accent` for:

- site title underline
- nav hover/active
- buttons/CTAs
- subtle separators

### Step 3. Copy images into Astro `public/assets`

Create a clean structure (in your Astro repo):

```text
apps/site/public/assets/images/
  adventures/iat-2020/
  portfolio/spoker/
  photography/highlights/
  photography/portraits/
  photography/climate-strike/
```

From `mirror/assets/`, copy images into these folders and rename sanely (`hero.jpg`, `tile.jpg`, etc.).

### Step 4. Convert content into Markdown (clean, intentional)

Create content files in Astro collections, for example:

```text
src/content/adventures/iat-2020.md
```

Frontmatter template:

```yaml
---
title: "Ice Age Trail"
date: 2020-08-01
heroSubtitle: "August 2020"
summary: "Backpacking in the Kettle Moraine State Forest."
heroImage: "/assets/images/adventures/iat-2020/hero.jpg"
coverImage: "/assets/images/adventures/iat-2020/tile.jpg"
featured: true
ctaLabel: "Read"
tags: ["backpacking", "wisconsin"]
---
```

Copy prose from the mirrored HTML into Markdown (avoid pasting raw HTML unless you need a specific layout).

---

## Definition of Done

- `mirror/` snapshot opens locally and contains all important pages + images
- Astro site reproduces the core structure (Home / Projects / Adventures / Galleries / About / Contact)
- Accent green + overall feel matches the original
- Content is Markdown + assets under `public/`
- Updates become "edit Markdown, drop images, git push"

---

## License / Ethics

Use only for sites you own or control. Respect crawl delays.
