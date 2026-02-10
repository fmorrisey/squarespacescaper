# Squarespace → Astro Migration (Scraper + Rebuild Guide)

This repository contains a **Squarespace-aware scraper** and a **step-by-step migration process** for moving a Squarespace site into a self-hosted Astro site with full ownership of content, assets, styling, and deployment.

Squarespace’s export tools are incomplete and lossy. This approach captures **what actually exists** on the live site and lets you rebuild it cleanly.

---

## What This Project Is

- A **full-site snapshot tool** (HTML, CSS, JS, images, fonts)
- A **migration workflow**, not a one-click clone
- A way to preserve content *and* visual identity (colors, layout patterns)
- Designed for long-term portability and version control

## What This Project Is Not

- Not an HTML → Markdown magic converter
- Not a CMS replacement
- Not a pixel-perfect Squarespace clone

You rebuild **patterns and intent**, not Squarespace DOM.

---

## Repository Structure

```text
.
├─ squarespace_scraper.py      # Main scraper script
├─ requirements.txt            # Python dependencies
├─ mirror/                     # Generated snapshot (DO NOT EDIT)
│  ├─ pages/                   # Saved HTML pages
│  ├─ assets/                  # CSS, JS, images, fonts
│  └─ meta/                    # Crawl metadata
└─ README.md
````

`mirror/` is generated output and should usually be git-ignored.

---

## Prerequisites

* Python **3.10+**
* pip
* Internet access to the Squarespace site you own

---

## Setup

### 1. Create a virtual environment (recommended)

```bash
python3 -m venv .venv
source .venv/bin/activate
```

You should see:

```text
(.venv)
```

---

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

Dependencies:

* `requests`
* `beautifulsoup4`
* `lxml`

---

## Running the Scraper

### Basic usage

```bash
python squarespace_scraper.py \
  --base https://www.example.com \
  --out mirror \
  --delay 0.5 \
  --max-pages 500
```

### Arguments

| Flag           | Description                                    |
| -------------- | ---------------------------------------------- |
| `--base`       | Base URL of the Squarespace site               |
| `--out`        | Output directory (default: `mirror`)           |
| `--delay`      | Delay between requests (be polite)             |
| `--max-pages`  | Maximum pages to crawl                         |
| `--no-sitemap` | Disable sitemap usage and crawl via links only |

---

## Expected Output

```text
mirror/
├─ pages/
│  ├─ index.html
│  ├─ projects.html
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

You should be able to open `mirror/pages/index.html` locally and navigate the site.

---

## If Pages or Assets Are Missing

1. Retry without sitemap:

   ```bash
   python squarespace_scraper.py --base https://www.example.com --no-sitemap
   ```

2. Increase crawl depth:

   ```bash
   --max-pages 1000
   ```

3. Ensure the pages are reachable via navigation (Squarespace hides some URLs).

---

## Migration Workflow (How to Use the Snapshot)

### Step 1: Treat the mirror as read-only truth

Do **not** edit files in `mirror/`.

Use it as:

* content reference
* image source
* style reference
* fallback if you miss something during migration

---

### Step 2: Extract the visual theme (colors + feel)

Search mirrored CSS for brand colors:

```bash
grep -R "#00ff" mirror/assets
grep -R "rgb(" mirror/assets
```

For `forrestmorrisey.com`, the key accent color is:

```css
--accent: #00FF71;
```

Define Astro theme tokens:

```css
:root {
  --bg: #0B0D10;
  --surface: #141824;
  --text: #E7EAF0;
  --muted: #A6ADBB;
  --border: #232A3A;
  --accent: #00FF71;
}
```

Use the accent for:

* site title underline
* nav hover / active states
* buttons and CTAs
* subtle separators

---

### Step 3: Map Squarespace routes → Astro

Create a simple mapping (mentally or in a doc):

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

This prevents scope creep and accidental omissions.

---

### Step 4: Move assets into Astro

Create a clean public asset structure:

```text
apps/site/public/assets/images/
  adventures/iat-2020/
  portfolio/spoker/
  photography/highlights/
  photography/portraits/
  photography/climate-strike/
```

From `mirror/assets/`:

* copy images into the correct folders
* rename sanely (`hero.jpg`, `tile.jpg`, etc.)
* ignore Squarespace cache hashes

---

### Step 5: Convert content to Markdown (manually, on purpose)

Create content files like:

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

Paste **clean prose** from the mirrored HTML body.
Do not paste raw HTML unless absolutely necessary.

Repeat for:

* writing/blog posts
* portfolio projects
* photography galleries

---

## Build & Deploy (Astro Side)

```bash
cd apps/site
npm install
npm run build
```

Serve the resulting `dist/` directory via:

* Caddy or Nginx
* Cloudflare Tunnel
* your existing deployment pipeline

---

## Definition of Done

* All Squarespace pages are represented in Astro
* Images and galleries preserved
* Accent green matches original site
* Content lives in Markdown
* Updates = git commit + push
* No Squarespace dependency remains

---

## Ethics & Usage

Use this script **only on sites you own or control**.
Respect crawl delays.

---

## Final Note

Squarespace’s export tools give you fragments.

This gives you **leverage**.

Once migrated, your content is:

* portable
* inspectable
* future-proof

No lock-in. No silent feature removals. No platform tax.