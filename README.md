# weishang-store

Static storefront for 微商相册 (szwego) supplier catalogs, built and deployed entirely by GitHub Actions.

## How it fits together

The production path is `.github/workflows/sync.yml` (weekly, Monday 18:00 UTC, plus manual dispatch):

```
preflight → fetch (3 sources) → plan → clean covers (32 shards) → finalize → gates → deploy
```

- **fetch** — `scripts/sync_fetch.py` pulls every tag / album page with `errcode` checks and
  resumable state (`raw/<source>/state.json` + `partial.json.gz` in R2).
- **plan** — `scripts/sync_plan.py` classifies items with `scripts/lib/brands.py` and
  `scripts/lib/classify.py`, dedupes, caps every leaf at 5,000 and writes the clean worklist.
- **clean** — `scripts/clean_covers_shard.py` removes backgrounds (rembg u2net, 480px WebP)
  and uploads `covers/<source>/<id>.webp`; items already in the clean map are skipped.
- **finalize** — `scripts/finalize_catalog.py` writes Pages files (manifest, trimmed leaf
  chunks, feed, boot search, brands) and versioned R2 shards (products, full search).
- **gates** — `check_registry.py`, `validate_catalog.py`, `brand_report.py`,
  `check_site_budget.py`; any failure blocks the deploy.
- **deploy** — `wrangler pages deploy dist --project-name weishang-store`.
  `verify_site.py` then checks the manifest, an R2 product shard (incl. CORS) and the proxy.

Weekly runs are incremental: a source that fails falls back to `raw/latest/<source>`, critical
sources (木子 / 太子男装) degrade to the previous `releases` snapshot, and the run exits red so the
failure is visible without publishing empty data.

`build.yml` is the legacy sample pipeline and is manual-only.

## Required repository secrets

| Secret | Purpose |
|---|---|
| `CLOUDFLARE_API_TOKEN` | Cloudflare token with **Pages: Edit** |
| `CLOUDFLARE_ACCOUNT_ID` | `c4728c7e46c2c2997ca35132024f2bc3` |
| `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY` | R2 S3 credentials |
| `R2_ENDPOINT` | `https://<account_id>.r2.cloudflarestorage.com` (no bucket suffix) |
| `R2_BUCKET` | `weishang-images` |
| `R2_PUBLIC_BASE` | `https://pub-798372a73741438eb8a552c6ddfb9d04.r2.dev` |

`SZWEGO_COOKIE` lives on the **Pages project** (used by `functions/szw2-x7k2m9.js`); when it
expires, taizi / belts fetches fail preflight and the run deploys the last good catalog.

R2 needs a CORS rule allowing `GET, HEAD` from `https://weishang-store.pages.dev` and
`https://*.weishang-store.pages.dev` (already configured for `weishang-images`).

## Manual run

Actions → `sync` → **Run workflow** (`mode=preview|production|dry-run`, `sources=all|muzi,taizi,belts`).

## Notes

- Pages free plan: 20,000 files per deployment. Leaf chunks stay on Pages; product/search
  shards and covers live in R2.
- `public/catalog/search-index.json` is a working file for gates and is deleted before build.
- Brand rules and aliases live in `data/brands.json`; run
  `python3 scripts/brand_inventory.py --fetch-samples 200` to see brands that are not registered.
