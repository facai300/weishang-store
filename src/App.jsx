import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { Routes, Route, Link, useNavigate, useParams, useLocation } from 'react-router-dom'
import Fuse from 'fuse.js'
import { LANGS, t, useLang, leafLabel, sectionLabel } from './i18n'

const json = (url) =>
  fetch(url).then((r) => {
    if (!r.ok) throw new Error(`${url} ${r.status}`)
    return r.json()
  })

let manifestPromise
let feedPromise
let searchLitePromise
const chunkCache = new Map()
const productPromises = new Map()
const feedPromises = new Map()
const searchPromises = new Map()

const getManifest = () => (manifestPromise ||= json('/catalog/manifest.json'))
const getFeed = () => (feedPromise ||= json('/catalog/feed.json'))
const getFeedLang = (manifest, lang) => {
  const base = assetBase(manifest)
  const build = manifest?.buildId || ''
  if (lang === 'zh' || !base || !build) return getFeed()
  const key = `feed:${build}:${lang}`
  if (!feedPromises.has(key)) {
    feedPromises.set(key, json(`${base}/catalog/v/${build}/feed/${lang}.json.gz?v=${encodeURIComponent(build)}`)
      .catch(() => getFeed()))
  }
  return feedPromises.get(key)
}
const getSearchLite = () => (searchLitePromise ||= json('/catalog/search-lite.json'))
const fromLite = (x) => (x.id ? x : {
  id: x.i, title: x.t, titleShort: x.t, brand: x.b, leafName: x.l,
  image: x.m, cleanImage: x.m, ts: x.ts || 0,
})
const getChunk = (path) => {
  if (!chunkCache.has(path)) {
    chunkCache.set(path, json(`/${path}`).then((d) => ({ ...d, items: (d.items || []).map(fromLite) })))
  }
  return chunkCache.get(path)
}

function fnv1a(s) {
  let h = 2166136261
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i)
    h = Math.imul(h, 16777619) >>> 0
  }
  return h >>> 0
}
const shardOf = (id) => (fnv1a(String(id)) % 256).toString(16).padStart(2, '0')
const assetBase = (m) => (m?.assetBase || '').replace(/\/+$/, '')
const getProduct = (id, manifest) => {
  const shard = shardOf(id)
  const base = assetBase(manifest)
  const build = manifest?.buildId || ''
  const key = `${build}:${shard}`
  if (!productPromises.has(key)) {
    const url = base
      ? `${base}/catalog/v/${build}/products/${shard}.json.gz?v=${encodeURIComponent(build)}`
      : `/catalog/products/${shard}.json`
    productPromises.set(key, json(url))
  }
  return productPromises.get(key).then((list) => list.find((x) => x.id === id) || null)
}

const imgUrl = (p) => (p?.startsWith('http') ? p : `/${String(p || '').replace(/^\/+/, '')}`)

const reviewsPromises = new Map()
const getReviews = (manifest) => {
  const base = assetBase(manifest)
  const build = manifest?.buildId || ''
  if (!base || !build) return Promise.resolve(null)
  if (!reviewsPromises.has(build)) {
    reviewsPromises.set(build, json(`${base}/catalog/v/${build}/reviews.json.gz?v=${encodeURIComponent(build)}`)
      .catch(() => null))
  }
  return reviewsPromises.get(build)
}

const LangCtx = createContext(['zh', () => {}])
const useL = () => useContext(LangCtx)

const titleCache = new Map()
const getTitles = (manifest, lang, leafId) => {
  const base = assetBase(manifest)
  const build = manifest?.buildId || ''
  if (!leafId || lang === 'zh' || !base || !build) return Promise.resolve({})
  const key = `${build}:${lang}:${leafId}`
  if (!titleCache.has(key)) {
    titleCache.set(key, json(`${base}/catalog/v/${build}/titles/${lang}/${leafId}.json.gz?v=${encodeURIComponent(build)}`)
      .catch(() => ({})))
  }
  return titleCache.get(key)
}

const mergeTitles = (map) => (items) => (map && Object.keys(map).length
  ? items.map((x) => (map[x.id] ? { ...x, title: map[x.id], titleShort: map[x.id] } : x))
  : items)

function CleanImage({ item, className = '', alt = '', loading = 'lazy', ...rest }) {
  const fallback = imgUrl(item?.image || item?.cover)
  const src = imgUrl(item?.cleanImage || item?.cleanCover || item?.image || item?.cover)
  return (
    <img
      className={className}
      src={src}
      alt={alt || item?.title || ''}
      loading={loading}
      referrerPolicy="no-referrer"
      onError={(e) => {
        const el = e.currentTarget
        if (el.dataset.fb || !fallback) return
        el.dataset.fb = '1'
        el.src = fallback
      }}
      {...rest}
    />
  )
}

function CategoryHero({ title, kicker, meta, items = [], cn, action }) {
  return (
    <section className="cat-hero">
      <div className="cat-fan">
        {items.slice(0, 5).map((item, k) => (
          <CleanImage key={item.id || k} item={item} className={`fan-img fan-${k}`} alt="" loading={k < 2 ? 'eager' : 'lazy'} />
        ))}
      </div>
      <div className="cat-hero-copy">
        {kicker ? <div className="cat-kicker">{kicker}</div> : null}
        <h1 className={`cat-title${cn ? ' cn' : ''}${title.length > 9 ? ' long' : ''}`}>{title}</h1>
        {meta ? <div className="cat-meta">{meta}</div> : null}
      </div>
      {action}
    </section>
  )
}

function useManifest() {
  const [manifest, setManifest] = useState(null)
  useEffect(() => {
    getManifest().then(setManifest).catch(() => setManifest({ error: true }))
  }, [])
  return manifest
}

function useFeed(manifest, lang) {
  const [items, setItems] = useState(null)
  useEffect(() => {
    if (!manifest) return
    let alive = true
    getFeedLang(manifest, lang)
      .then((rows) => alive && setItems((rows || []).map(fromLite)))
      .catch(() => alive && setItems([]))
    return () => { alive = false }
  }, [manifest, lang])
  return items
}

function useSearchLite(manifest, lang) {
  const [items, setItems] = useState(null)
  useEffect(() => {
    let alive = true
    if (!manifest) return undefined
    const base = assetBase(manifest)
    const build = manifest?.buildId
    if (lang !== 'zh' && base && build) {
      const bootUrl = `${base}/catalog/v/${build}/search-boot/${lang}.json.gz?v=${encodeURIComponent(build)}`
      json(bootUrl).then((rows) => alive && setItems((rows || []).map(fromLite))).catch(() => {
        getSearchLite().then((rows) => alive && setItems((rows || []).map(fromLite))).catch(() => alive && setItems([]))
      })
      const jobs = []
      for (let n = 0; n < 32; n++) {
        const shard = n.toString(16).padStart(2, '0')
        jobs.push(json(`${base}/catalog/v/${build}/search/${lang}/${shard}.json.gz?v=${encodeURIComponent(build)}`)
          .catch(() => []))
      }
      Promise.all(jobs).then((parts) => {
        if (!alive) return
        const seen = new Map()
        for (const row of parts.flat()) if (!seen.has(row.i)) seen.set(row.i, fromLite(row))
        if (seen.size) setItems([...seen.values()])
      }).catch(() => {})
      return () => { alive = false }
    }
    getSearchLite()
      .then((rows) => alive && setItems((rows || []).map(fromLite)))
      .catch(() => alive && setItems([]))
    getManifest().then((manifest) => {
      const base = assetBase(manifest)
      const build = manifest?.buildId
      if (!base || !build) return
      const jobs = []
      for (let n = 0; n < 32; n++) {
        const shard = n.toString(16).padStart(2, '0')
        jobs.push(json(`${base}/catalog/v/${build}/search/${shard}.json.gz?v=${encodeURIComponent(build)}`)
          .catch(() => []))
      }
      Promise.all(jobs).then((parts) => {
        if (!alive) return
        const seen = new Map()
        for (const row of parts.flat()) if (!seen.has(row.i)) seen.set(row.i, fromLite(row))
        if (seen.size) setItems([...seen.values()])
      }).catch(() => {})
    }).catch(() => {})
    return () => { alive = false }
  }, [manifest, lang])
  return items
}

function useProduct(id, manifest) {
  const [state, setState] = useState({ loading: true, item: null })
  useEffect(() => {
    let alive = true
    setState({ loading: true, item: null })
    getProduct(id, manifest)
      .then((item) => alive && setState({ loading: false, item }))
      .catch(() => alive && setState({ loading: false, item: null }))
    return () => { alive = false }
  }, [id, manifest])
  return state
}

function findLeaf(manifest, leafId) {
  for (const section of manifest?.sections || []) {
    const leaf = section.leaves.find((l) => l.id === leafId)
    if (leaf) return { ...leaf, section }
  }
  return null
}

function LanguageMenu() {
  const [lang, setLang] = useL()
  const [open, setOpen] = useState(false)
  const current = LANGS.find((l) => l.code === lang)
  return (
    <div className="lang-menu">
      <button className="icon-btn lang-btn" onClick={() => setOpen((v) => !v)} aria-label={t(lang, 'language')}>
        🌐 {current?.code?.toUpperCase()}
      </button>
      {open ? (
        <div className="lang-pop" onClick={() => setOpen(false)}>
          {LANGS.map((l) => (
            <button key={l.code} className={l.code === lang ? 'active' : ''} onClick={() => setLang(l.code)}>
              {l.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}

function TopBar({ title, back, right }) {
  const navigate = useNavigate()
  const [lang] = useL()
  return (
    <header className="topbar">
      {back ? (
        <button className="icon-btn" onClick={() => navigate(-1)} aria-label={t(lang, 'back')}>‹</button>
      ) : null}
      <div className="topbar-title">{title || t(lang, 'storeName')}</div>
      <div className="topbar-right"><LanguageMenu />{right}</div>
    </header>
  )
}

function SearchButton() {
  const [lang] = useL()
  return (
    <Link className="icon-btn" to="/search" aria-label={t(lang, 'search')}>⌕</Link>
  )
}

function LeafPicture({ leaf, label }) {
  const [logoOk, setLogoOk] = useState(true)
  if (leaf?.logo && logoOk) {
    return (
      <img className="leaf-logo" src={leaf.logo} alt={label || ''} loading="lazy"
           onError={() => setLogoOk(false)} />
    )
  }
  return <CleanImage item={{ image: leaf?.cover, cleanImage: leaf?.coverClean, title: label || '' }} />
}

function LeafTile({ leaf }) {
  const [lang] = useL()
  const label = leafLabel(leaf, lang)
  return (
    <Link to={`/leaf/${leaf.id}`} className="leaf-tile">
      <div className="thumb">
        <LeafPicture leaf={leaf} label={label} />
      </div>
      <div className="leaf-name">{label}</div>
      <div className="leaf-count">{leaf.count}</div>
    </Link>
  )
}

function ProductCard({ item, titles }) {
  const title = (titles && titles[item.id]) || item.titleShort || item.title
  return (
    <Link to={`/product/${item.id}`} className="product-card">
      <div className="thumb">
        <CleanImage item={item} loading="lazy" />
      </div>
      <div className="product-body">
        <div className="product-title">{title}</div>
      </div>
    </Link>
  )
}

function FeedCard({ item }) {
  const [lang] = useL()
  const share = async (e) => {
    e.preventDefault()
    e.stopPropagation()
    const url = `${window.location.origin}/#/product/${item.id}`
    try { await navigator.clipboard.writeText(url) } catch { /* ignore */ }
  }
  return (
    <Link to={`/product/${item.id}`} className="feed-card">
      <div className="thumb">
        <CleanImage item={item} loading="lazy" />
      </div>
      <button className="feed-share" onClick={share} aria-label={t(lang, 'share')}>↗</button>
      <div className="feed-card-body">
        <div className="feed-title">{item.titleShort || item.title}</div>
      </div>
    </Link>
  )
}

function ReviewsSection({ manifest }) {
  const [lang] = useL()
  const [data, setData] = useState(null)
  useEffect(() => {
    let alive = true
    if (!manifest) return undefined
    getReviews(manifest).then((d) => { if (alive) setData(d) })
    return () => { alive = false }
  }, [manifest])
  const countries = (data?.countries || []).filter((c) => c && c.id && c.count > 0)
  if (!countries.length) return null
  return (
    <section className="reviews-section">
      <div className="reviews-banner">{t(lang, 'reviewBanner')}</div>
      <div className="reviews-scroll">
        {countries.map((c) => (
          <Link key={c.id} to={`/reviews/${c.id}`} className="review-card">
            <img className="review-flag" src={c.flag || `/flags/${c.id}.svg`} alt="" loading="lazy" />
            <div className="review-title">{c.title}</div>
            <div className="review-sub">{c.subtitle}</div>
            <div className="review-count">{Number(c.count || 0).toLocaleString()} {t(lang, 'items')}</div>
            <span className="review-cta"><span className="review-cta-icon" aria-hidden="true" />{c.cta}</span>
          </Link>
        ))}
      </div>
    </section>
  )
}

function ReviewsPage({ manifest }) {
  const { countryId } = useParams()
  const [lang] = useL()
  const [data, setData] = useState(null)
  const [loaded, setLoaded] = useState(false)
  const [visible, setVisible] = useState(30)
  const [active, setActive] = useState(null)
  useEffect(() => {
    let alive = true
    setLoaded(false); setData(null); setVisible(30); setActive(null)
    getReviews(manifest).then((d) => {
      if (alive) { setData(d); setLoaded(true) }
    })
    return () => { alive = false }
  }, [manifest, countryId])
  useEffect(() => {
    if (!active) return undefined
    const onKey = (e) => { if (e.key === 'Escape') setActive(null) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [active])
  if (!manifest || !loaded) return <div className="loading">{t(lang, 'loading')}</div>
  const country = (data?.countries || []).find((c) => c.id === countryId)
  if (!country) {
    return (
      <>
        <TopBar title={t(lang, 'noMatch')} back />
        <div className="empty">{t(lang, 'noMatch')}</div>
      </>
    )
  }
  const items = country.items || []
  return (
    <>
      <TopBar title={country.title} back />
      <div className="reviews-page">
        <div className="review-page-head">
          <img className="review-flag-sm" src={country.flag || `/flags/${country.id}.svg`} alt="" />
          <div>
            <div className="review-page-sub">{country.subtitle}</div>
            <div className="review-page-count">{Number(country.count || 0).toLocaleString()} {t(lang, 'items')}</div>
          </div>
        </div>
        <div className="review-grid">
          {items.slice(0, visible).map((it) => (
            <button key={it.id} className="review-tile" onClick={() => setActive(it)}>
              <div className="review-tile-img">
                <img src={imgUrl(it.images?.[0])} alt="" loading="lazy" referrerPolicy="no-referrer" />
              </div>
              <div className="review-tile-title">{it.title || ''}</div>
            </button>
          ))}
        </div>
        {visible < items.length ? (
          <button className="load-more" onClick={() => setVisible((v) => v + 30)}>
            {t(lang, 'loadMore')}（{Math.min(visible, items.length)}/{items.length}）
          </button>
        ) : null}
      </div>
      {active ? (
        <div className="review-lightbox" onClick={() => setActive(null)}>
          <div className="review-lightbox-inner" onClick={(e) => e.stopPropagation()}>
            <button className="review-lightbox-close" onClick={() => setActive(null)} aria-label={t(lang, 'close')}>✕</button>
            {(active.images || []).map((u) => (
              <img key={u} src={imgUrl(u)} alt="" loading="lazy" referrerPolicy="no-referrer" />
            ))}
            {active.title ? <div className="review-lightbox-title">{active.title}</div> : null}
          </div>
        </div>
      ) : null}
    </>
  )
}

function Home({ manifest, onContact }) {
  const [lang] = useL()
  const items = useFeed(manifest, lang)
  const [tab, setTab] = useState('all')
  const [visible, setVisible] = useState(30)
  useEffect(() => { setVisible(30) }, [tab])
  if (!manifest) return <div className="loading">{t(lang, 'loading')}</div>
  if (manifest.error) return <div className="notice">{t(lang, 'manifestError')}</div>
  const feed = items || []
  const showFeed = tab === 'all' || tab === 'new'
  const shown = showFeed ? feed.slice(0, visible) : []
  const heroImgs = feed.slice(0, 8)
  return (
    <>
      <PdpTopBar manifest={manifest} storeName={manifest.store?.name} onContact={onContact} />
      <CategoryHero
        title={manifest.store?.name || t(lang, 'storeName')}
        cn
        kicker="WEIXIANG ALBUM SELECT"
        items={heroImgs}
        action={<button className="home-openapp" onClick={onContact}>{t(lang, 'openApp')}</button>}
      />

      <ReviewsSection manifest={manifest} />

      {manifest.sections.map((section) => (
        <section className="section" key={section.id}>
          <Link className="section-head section-link" to={`/section/${section.id}`}>
            <h2>{sectionLabel(section, lang)}</h2>
            <span>{section.leaves.reduce((a, l) => a + l.count, 0)} {t(lang, 'items')} · {t(lang, 'viewAll')} →</span>
          </Link>
          <div className="leaf-grid">
            {section.leaves.map((leaf) => <LeafTile key={leaf.id} leaf={leaf} />)}
          </div>
        </section>
      ))}

      <section className="home-feed">
        <div className="feed-tabs">
          {[['all', 'All'], ['new', 'New'], ['video', 'Video'], ['photos', 'Photos']].map(([k, label]) => (
            <button key={k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
        {showFeed ? (
          <>
            <div className="product-grid feed-grid">
              {shown.map((item) => <FeedCard key={item.id} item={item} />)}
            </div>
            {visible < feed.length ? (
              <button className="load-more" onClick={() => setVisible((v) => v + 30)}>
                {t(lang, 'loadMore')}（{shown.length}/{feed.length}）
              </button>
            ) : null}
          </>
        ) : <div className="empty">{t(lang, 'feedEmpty')}</div>}
      </section>
    </>
  )
}

function LeafPage({ manifest }) {
  const { leafId } = useParams()
  const [lang] = useL()
  const [titles, setTitles] = useState({})
  const leaf = useMemo(() => findLeaf(manifest, leafId), [manifest, leafId])
  const [items, setItems] = useState([])
  const [loaded, setLoaded] = useState(0)
  const [loading, setLoading] = useState(false)
  const [query, setQuery] = useState('')
  const [brand, setBrand] = useState('')

  useEffect(() => {
    setItems([]); setLoaded(0); setQuery(''); setBrand('')
    if (!leaf) return
    let alive = true
    const first = Math.min(2, leaf.chunks.length)
    setLoading(true)
    Promise.all(leaf.chunks.slice(0, first).map((c) => getChunk(c)))
      .then((parts) => {
        if (!alive) return
        setItems(parts.flatMap((p) => p.items))
        setLoaded(first)
      })
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [leafId, leaf])

  const brands = leaf?.brands || []

  useEffect(() => {
    if (!brand || !leaf || loading || loaded >= leaf.chunks.length) return
    let alive = true
    setLoading(true)
    Promise.all(leaf.chunks.slice(loaded).map((c) => getChunk(c)))
      .then((parts) => {
        if (!alive) return
        setItems((prev) => [...prev, ...parts.flatMap((p) => p.items)])
        setLoaded(leaf.chunks.length)
      })
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [brand, leaf, loaded, loading])

  const visible = useMemo(() => {
    let list = items
    if (brand) list = list.filter((x) => (x.brand || '') === brand)
    if (!query.trim()) return list
    const q = query.trim().toLowerCase()
    return list.filter((x) => `${x.title} ${x.brand} ${x.leafName}`.toLowerCase().includes(q))
  }, [items, query, brand])

  const loadMore = async () => {
    if (!leaf || loading || loaded >= leaf.chunks.length) return
    setLoading(true)
    const next = Math.min(loaded + 2, leaf.chunks.length)
    const parts = await Promise.all(leaf.chunks.slice(loaded, next).map((c) => getChunk(c)))
    setItems((prev) => [...prev, ...parts.flatMap((p) => p.items)])
    setLoaded(next)
    setLoading(false)
  }

  useEffect(() => {
    if (!leaf || !manifest) return undefined
    let alive = true
    getTitles(manifest, lang, leaf.id).then((map) => alive && setTitles(map || {}))
    return () => { alive = false }
  }, [leaf, lang, manifest])

  if (!manifest) return <div className="loading">{t(lang, 'loading')}</div>
  if (!leaf) return <div className="notice">{t(lang, 'missingLeaf')}</div>

  const label = leafLabel(leaf, lang)
  const latin = /^[A-Za-z0-9 .&'-]+$/.test(label)

  return (
    <>
      <TopBar title={`${label} · ${leaf.count}`} back right={<SearchButton />} />
      <CategoryHero
        title={label}
        cn={!latin}
        kicker={`${sectionLabel(leaf.section, lang)} ${t(lang, 'collection')}`}
        meta={`${leaf.count} ${t(lang, 'goods')}`}
        items={items}
      />
      <div className="leaf-toolbar">
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`${t(lang, 'searchIn')} ${label}`} />
      </div>
      {brands.length > 1 ? (
        <div className="brand-chips">
          <button className={`brand-chip${brand === '' ? ' active' : ''}`} onClick={() => setBrand('')}>
            {t(lang, 'all')} {leaf.count}
          </button>
          {brands.map((b) => (
            <button key={b.name} className={`brand-chip${brand === b.name ? ' active' : ''}`} onClick={() => setBrand(b.name)}>
              {b.name} {b.count}
            </button>
          ))}
        </div>
      ) : null}
      <div className="product-grid">
        {visible.map((item) => <ProductCard key={item.id} item={item} titles={titles} />)}
      </div>
      {visible.length === 0 && !loading ? <div className="empty">{t(lang, 'noMatch')}</div> : null}
      {loaded < leaf.chunks.length ? (
        <button className="load-more" onClick={loadMore} disabled={loading}>
          {loading ? t(lang, 'loading') : `${t(lang, 'loadMore')}（${items.length}/${leaf.count}）`}
        </button>
      ) : null}
    </>
  )
}

const SECTION_ICONS = {
  clothing: '👕', sneakers: '👟', bags: '👜', watches: '⌚', belts: '🪢', accessories: '🕶️',
}

function CategoryPanel({ manifest, open, onClose }) {
  const [lang] = useL()
  const sections = manifest?.sections || []
  const [active, setActive] = useState('')
  useEffect(() => {
    if (!open) return
    setActive((cur) => (sections.some((s) => s.id === cur) ? cur : (sections[0]?.id || '')))
  }, [open, sections])
  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!open) return null
  const section = sections.find((s) => s.id === active) || sections[0]
  if (!section) return null
  return (
    <div className="cat-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-label={t(lang, 'category')}>
      <div className="cat-panel" onClick={(e) => e.stopPropagation()}>
        <div className="cat-panel-head">
          <span>{t(lang, 'category')}</span>
          <button className="cat-close" onClick={onClose} aria-label={t(lang, 'close')}>✕</button>
        </div>
        <div className="cat-panel-body">
          <div className="cat-side">
            {sections.map((s) => (
              <button key={s.id}
                      className={`cat-side-item${s.id === section.id ? ' active' : ''}`}
                      onClick={() => setActive(s.id)}>
                <span className="cat-side-icon" aria-hidden="true">{SECTION_ICONS[s.id] || '•'}</span>
                <span>{sectionLabel(s, lang)}</span>
              </button>
            ))}
          </div>
          <div className="cat-main">
            <Link className="cat-main-head" to={`/section/${section.id}`} onClick={onClose}>
              <span>{sectionLabel(section, lang)}</span>
              <span className="cat-arrow" aria-hidden="true">›</span>
            </Link>
            <div className="cat-leaf-grid">
              {section.leaves.map((leaf) => {
                const label = leafLabel(leaf, lang)
                return (
                  <Link key={leaf.id} className="cat-leaf" to={`/leaf/${leaf.id}`} onClick={onClose}>
                    <div className="thumb"><LeafPicture leaf={leaf} label={label} /></div>
                    <div className="cat-leaf-name">{label}</div>
                    <div className="cat-leaf-count">{leaf.count}</div>
                  </Link>
                )
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

function PdpTopBar({ storeName, manifest, onContact }) {
  const [lang] = useL()
  const [panelOpen, setPanelOpen] = useState(false)
  const closePanel = () => setPanelOpen(false)
  return (
    <>
      <header className="pdp-topbar">
        <div className="pdp-top-left">
          <button className="pdp-topitem pdp-topitem-btn" onClick={() => setPanelOpen((v) => !v)}>
            ☰ <span>{t(lang, 'category')}</span>
          </button>
          <Link className="pdp-topitem" to="/search">⌕ <span>{t(lang, 'search')}</span></Link>
        </div>
        <div className="pdp-brand">
          <span className="pdp-logo">{(storeName || t(lang, 'storeName'))[0]}</span>
          <span>{storeName || t(lang, 'storeName')}</span>
        </div>
        <div className="pdp-top-right">
          <LanguageMenu />
          <button className="pdp-signin" onClick={onContact}>{t(lang, 'contact')}</button>
        </div>
      </header>
      <CategoryPanel manifest={manifest} open={panelOpen} onClose={closePanel} />
    </>
  )
}

function ProductPage({ manifest, onContact }) {
  const { id } = useParams()
  const [lang] = useL()
  const { loading, item } = useProduct(id, manifest)
  const [active, setActive] = useState(0)
  const [shared, setShared] = useState(false)
  const [translated, setTranslated] = useState('')

  useEffect(() => { setActive(0); setTranslated('') }, [id])

  useEffect(() => {
    if (!item || !manifest || lang === 'zh') return undefined
    let alive = true
    getTitles(manifest, lang, item.leaf).then((map) => {
      if (alive && map && map[item.id]) setTranslated(map[item.id])
    })
    return () => { alive = false }
  }, [item, lang, manifest])

  if (loading) return <div className="loading">{t(lang, 'loading')}</div>
  if (!item) return <div className="notice">{t(lang, 'missingProduct')}</div>

  const gallery = item.galleryImages?.length ? item.galleryImages : (item.images?.length ? item.images : [item.image])
  const imgs = item.cleanImage ? [item.cleanImage, ...gallery.slice(1)] : gallery
  const detailImgs = item.detailImages?.length ? item.detailImages : gallery
  const fallbackImg = (k) => item.images?.[Math.min(k, item.images.length - 1)] || item.image
  const onImgError = (e, k) => {
    const f = fallbackImg(k)
    if (f && e.currentTarget.src !== imgUrl(f)) e.currentTarget.src = imgUrl(f)
  }
  const share = async () => {
    const url = window.location.href
    try {
      if (navigator.share) await navigator.share({ title: translated || item.title, url })
      else { await navigator.clipboard.writeText(url); setShared(true); setTimeout(() => setShared(false), 1600) }
    } catch { /* user cancelled */ }
  }

  return (
    <div className="pdp-page">
      <PdpTopBar manifest={manifest} storeName={manifest?.store?.name} onContact={onContact} />
      <div className="pdp-main-grid">
        <div className="pdp-main-wrap">
          <img
            className="pdp-main"
            src={imgUrl(imgs[active])}
            alt={item.title}
            referrerPolicy="no-referrer"
            onError={(e) => onImgError(e, active)}
          />
          <span className="pdp-counter">{active + 1} / {imgs.length}</span>
        </div>
        <div className="pdp-thumbs">
          {imgs.map((src, k) => (
            <button key={src} className={k === active ? 'active' : ''} onClick={() => setActive(k)}>
              <img src={imgUrl(src)} alt="" loading="lazy" referrerPolicy="no-referrer" onError={(e) => onImgError(e, k)} />
            </button>
          ))}
        </div>
      </div>
      <div className="pdp-info">
        <div className="pdp-seller">{item.source} · {t(lang, 'sourceDirect')}</div>
        <h1>{translated || item.title}</h1>
        <div className="pdp-actions">
          <ContactButton contact={manifest?.store?.contact} label={t(lang, 'consult')} className="pdp-consult" />
          <button className="pdp-share" onClick={share}>{shared ? t(lang, 'copied') : t(lang, 'share')}</button>
        </div>
        <div className="pdp-store">
          <div className="pdp-avatar">{(manifest?.store?.name || '精')[0]}</div>
          <div className="pdp-store-meta">
            <b>{manifest?.store?.name || t(lang, 'storeName')}</b>
            <span>{t(lang, 'store')}</span>
          </div>
          <Link className="pdp-view-store" to="/">{t(lang, 'viewStore')}</Link>
        </div>
        <div className="pdp-stats-row">
          <div><span>{t(lang, 'newItems')}</span><b>0</b></div>
          <div><span>{t(lang, 'totalItems')}</span><b>{manifest?.store?.totalItems || 0}</b></div>
          <div><span>{t(lang, 'popularity')}</span><b>0</b></div>
        </div>
        <div className="pdp-divider"><span>{t(lang, 'details')}</span></div>
        <p className="pdp-desc">{item.description || item.title}</p>
        <div className="pdp-detail-imgs">
          {detailImgs.map((src, k) => (
            <img
              key={`${src}-${k}`}
              className="pdp-detail-img"
              src={imgUrl(src)}
              alt=""
              loading="lazy"
              referrerPolicy="no-referrer"
              onError={(e) => onImgError(e, k)}
            />
          ))}
        </div>
        <ContactButton contact={manifest?.store?.contact} label="Contact US" className="pdp-contact-us" />
        <p className="pdp-note">{item.source} · {t(lang, 'sourceNote')}</p>
      </div>
    </div>
  )
}

function SectionPage({ manifest }) {
  const { sectionId } = useParams()
  const [lang] = useL()
  const [titles, setTitles] = useState({})
  const section = useMemo(
    () => (manifest?.sections || []).find((s) => s.id === sectionId),
    [manifest, sectionId],
  )
  const [items, setItems] = useState([])
  const [round, setRound] = useState(0)
  const [loading, setLoading] = useState(false)
  const maxChunks = useMemo(
    () => Math.max(0, ...(section?.leaves || []).map((l) => l.chunks.length)),
    [section],
  )

  useEffect(() => {
    setItems([]); setRound(0)
    if (!section) return
    let alive = true
    setLoading(true)
    const paths = section.leaves.map((l) => l.chunks[0]).filter(Boolean)
    Promise.all(paths.map(getChunk))
      .then((parts) => {
        if (!alive) return
        setItems(parts.flatMap((p) => p.items))
        setRound(1)
      })
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [sectionId, section])

  const loadMore = async () => {
    if (!section || loading || round >= maxChunks) return
    setLoading(true)
    const paths = section.leaves.map((l) => l.chunks[round]).filter(Boolean)
    const parts = await Promise.all(paths.map(getChunk))
    setItems((prev) => [...prev, ...parts.flatMap((p) => p.items)])
    setRound((r) => r + 1)
    setLoading(false)
  }

  useEffect(() => {
    if (!section || !manifest || lang === 'zh') { setTitles({}); return undefined }
    let alive = true
    Promise.all(section.leaves.map((l) => getTitles(manifest, lang, l.id))).then((maps) => {
      if (!alive) return
      const merged = {}
      for (const m of maps) Object.assign(merged, m || {})
      setTitles(merged)
    })
    return () => { alive = false }
  }, [section, lang, manifest])

  if (!manifest) return <div className="loading">{t(lang, 'loading')}</div>
  if (!section) return <div className="notice">{t(lang, 'missingLeaf')}</div>

  const total = section.leaves.reduce((a, l) => a + l.count, 0)
  const secLabel = sectionLabel(section, lang)
  const heroItems = items.length
    ? items
    : section.leaves.map((l) => ({ id: l.id, image: l.cover, cleanImage: l.coverClean, title: l.name }))

  return (
    <>
      <TopBar title={secLabel} back right={<SearchButton />} />
      <CategoryHero
        title={secLabel}
        kicker={`${section.leaves.length} ${t(lang, 'category')}`}
        meta={`${total} ${t(lang, 'goods')}`}
        items={heroItems}
      />
      <section className="section section-sub">
        <div className="section-head">
          <h2>{t(lang, 'category')}</h2>
          <span>{section.leaves.length}</span>
        </div>
        <div className="leaf-grid">
          {section.leaves.map((leaf) => <LeafTile key={leaf.id} leaf={leaf} />)}
        </div>
      </section>
      <section className="section">
        <div className="section-head">
          <h2>{secLabel}</h2>
          <span>{items.length} / {total}</span>
        </div>
        <div className="product-grid">
          {items.map((item) => <ProductCard key={item.id} item={item} titles={titles} />)}
        </div>
        {round < maxChunks ? (
          <button className="load-more" onClick={loadMore} disabled={loading}>
            {loading ? t(lang, 'loading') : `${t(lang, 'loadMore')}（${items.length}/${total}）`}
          </button>
        ) : null}
      </section>
    </>
  )
}

function SearchPage({ manifest }) {
  const [lang] = useL()
  const items = useSearchLite(manifest, lang)
  const [q, setQ] = useState('')
  const fuse = useMemo(() => new Fuse(items || [], {
    keys: ['title', 'brand', 'leafName'],
    threshold: 0.35,
    ignoreLocation: true,
  }), [items])
  const results = q.trim() ? fuse.search(q).map((r) => r.item) : []
  return (
    <>
      <TopBar title={t(lang, 'search')} back />
      <div className="leaf-toolbar">
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={t(lang, 'searchPlaceholder')} />
      </div>
      {q.trim() && <div className="search-count">{results.length} {t(lang, 'results')}</div>}
      <div className="product-grid">
        {results.map((item) => <ProductCard key={item.id} item={item} />)}
      </div>
      {!q.trim() ? <div className="empty">{t(lang, 'searchHint')}</div> : null}
    </>
  )
}

function ContactButton({ contact, label, className = 'btn' }) {
  const [lang] = useL()
  const [open, setOpen] = useState(false)
  const whatsapp = (contact?.whatsapp || '').replace(/[^\d]/g, '')
  const href = whatsapp ? `https://wa.me/${whatsapp}` : ''
  return (
    <>
      <button className={className} onClick={() => { if (href) window.open(href, '_blank'); else setOpen(true) }}>
        {label || t(lang, 'contactService')}
      </button>
      {open ? (
        <div className="modal" onClick={() => setOpen(false)}>
          <div className="sheet" onClick={(e) => e.stopPropagation()}>
            <h3>{t(lang, 'contactService')}</h3>
            <p className="muted">{t(lang, 'noContact')} catalog/manifest.json → store.contact</p>
            <button className="btn ghost" onClick={() => setOpen(false)}>{t(lang, 'gotIt')}</button>
          </div>
        </div>
      ) : null}
    </>
  )
}

function BottomNav({ onContact }) {
  const { pathname } = useLocation()
  const [lang] = useL()
  return (
    <nav className="bottom-nav">
      <Link className={pathname === '/' ? 'active' : ''} to="/">
        <span className="nav-icon">▦</span><span>{t(lang, 'category')}</span>
      </Link>
      <button onClick={onContact}>
        <span className="nav-icon">☏</span><span>{t(lang, 'contact')}</span>
      </button>
    </nav>
  )
}

const prettyPhone = (s) => {
  const raw = String(s || '').trim()
  const d = raw.replace(/[^\d]/g, '')
  if (!d) return raw
  if (d.startsWith('86') && d.length === 13) return `+86 ${d.slice(2, 5)} ${d.slice(5, 9)} ${d.slice(9)}`
  return raw.startsWith('+') ? raw : `+${d}`
}

function ContactSheet({ contact, onClose }) {
  const [lang] = useL()
  const [copied, setCopied] = useState(false)
  const raw = contact?.whatsapp || ''
  const whatsapp = raw.replace(/[^\d]/g, '')
  const display = prettyPhone(raw)
  const copy = async () => {
    try { await navigator.clipboard.writeText(display) } catch { /* ignore */ }
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <div className="modal" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <h3>{t(lang, 'contactService')}</h3>
        {whatsapp ? (
          <div className="contact-card">
            <div className="contact-label">{t(lang, 'whatsapp')}</div>
            <div className="contact-number">{display}</div>
            <div className="contact-actions">
              <a className="btn" href={`https://wa.me/${whatsapp}`} target="_blank" rel="noreferrer">
                {t(lang, 'chatOnWhatsApp')}
              </a>
              <button className="btn ghost" onClick={copy}>
                {copied ? t(lang, 'copied') : t(lang, 'copyNumber')}
              </button>
            </div>
          </div>
        ) : (
          <p className="muted">{t(lang, 'noContact')} catalog/manifest.json → store.contact</p>
        )}
        {contact?.wechat ? <p className="muted">{t(lang, 'wechat')}: {contact.wechat}</p> : null}
        <button className="btn ghost" onClick={onClose}>{t(lang, 'close')}</button>
      </div>
    </div>
  )
}

function ContactBall({ onOpen }) {
  const [lang] = useL()
  return (
    <button className="contact-ball" aria-label={t(lang, 'contactService')} onClick={onOpen}>
      <span aria-hidden="true">✆</span>
    </button>
  )
}

export default function App() {
  const manifest = useManifest()
  const [lang, setLang] = useLang()
  const [contactOpen, setContactOpen] = useState(false)
  const location = useLocation()
  const hideNav = location.pathname.startsWith('/product/')
  return (
    <LangCtx.Provider value={[lang, setLang]}>
    <div className={`app-shell ${hideNav ? 'pdp-shell' : ''}`}>
      <Routes>
        <Route path="/" element={<Home manifest={manifest} onContact={() => setContactOpen(true)} />} />
        <Route path="/section/:sectionId" element={<SectionPage manifest={manifest} />} />
        <Route path="/leaf/:leafId" element={<LeafPage manifest={manifest} />} />
        <Route path="/product/:id" element={<ProductPage manifest={manifest} onContact={() => setContactOpen(true)} />} />
        <Route path="/reviews/:countryId" element={<ReviewsPage manifest={manifest} />} />
        <Route path="/search" element={<SearchPage manifest={manifest} />} />
        <Route path="*" element={<Home manifest={manifest} onContact={() => setContactOpen(true)} />} />
      </Routes>
      {!hideNav ? <BottomNav onContact={() => setContactOpen(true)} /> : null}
      <ContactBall onOpen={() => setContactOpen(true)} />
      {contactOpen ? <ContactSheet contact={manifest?.store?.contact} onClose={() => setContactOpen(false)} /> : null}
    </div>
    </LangCtx.Provider>
  )
}
