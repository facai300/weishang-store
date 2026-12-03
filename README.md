# weishang-store

Static storefront for a WeChat-album supplier catalog. Built and deployed entirely by GitHub Actions:

- source data: `data/sample2.json`, `data/sample3.json`, `data/placement3/placement.json`
- catalog build: `scripts/build_catalog.py`
- background removal: `scripts/clean_covers.py` (rembg / u2net)
- frontend: Vite + React, output in `dist/`
- deploy: Cloudflare Pages project `weishang-store`

## Required repository secrets

| Secret | Purpose |
|---|---|
| `CLOUDFLARE_API_TOKEN` | API token with **Cloudflare Pages: Edit** permission |
| `CLOUDFLARE_ACCOUNT_ID` | `c4728c7e46c2c2997ca35132024f2bc3` |

`SZWEGO_COOKIE` is optional and only needed when the workflow starts pulling albums directly.

## Manual run

Actions → `build-and-deploy` → **Run workflow**.

## Notes

- The free Pages plan allows up to 20,000 files per deployment. The pipeline stores thumbnails and clean covers only.
- Full album ingestion, GLM classification and the 5,000-per-leaf cap will be added on top of this workflow.
