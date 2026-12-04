import { useEffect, useMemo, useState } from 'react'
import { Routes, Route, Link, useNavigate, useParams, useLocation } from 'react-router-dom'
import Fuse from 'fuse.js'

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

const getManifest = () => (manifestPromise ||= json('/catalog/manifest.json'))
const getFeed = () => (feedPromise ||= json('/catalog/feed.json'))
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

const SECTION_EN = {
  footwear: 'Footwear', clothing: 'Clothing', bags: 'Bags', watches: 'Watches', accessories: 'Accessories',
}
const TYPE_EN = {
  围巾: 'Scarves', 眼镜: 'Eyewear', 首饰: 'Jewelry', 帽子: 'Hats', 毯子: 'Blankets', 包: 'Bags',
}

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

function useFeed() {
  const [items, setItems] = useState(null)
  useEffect(() => {
    getFeed().then(setItems).catch(() => setItems([]))
  }, [])
  return items
}

function useSearchLite() {
  const [items, setItems] = useState(null)
  useEffect(() => {
    let alive = true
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
  }, [])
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

function TopBar({ title, back, right }) {
  const navigate = useNavigate()
  return (
    <header className="topbar">
      {back ? (
        <button className="icon-btn" onClick={() => navigate(-1)} aria-label="返回">‹</button>
      ) : null}
      <div className="topbar-title">{title || '精选货源'}</div>
      <div className="topbar-right">{right}</div>
    </header>
  )
}

function SearchButton() {
  return (
    <Link className="icon-btn" to="/search" aria-label="搜索">⌕</Link>
  )
}

function LeafTile({ leaf }) {
  return (
    <Link to={`/leaf/${leaf.id}`} className="leaf-tile">
      <div className="thumb">
        <CleanImage item={{ image: leaf.cover, cleanImage: leaf.coverClean, title: leaf.name }} />
      </div>
      <div className="leaf-name">{leaf.name}</div>
      <div className="leaf-count">{leaf.count}</div>
    </Link>
  )
}

function ProductCard({ item }) {
  return (
    <Link to={`/product/${item.id}`} className="product-card">
      <div className="thumb">
        <CleanImage item={item} loading="lazy" />
      </div>
      <div className="product-body">
        <div className="product-title">{item.titleShort || item.title}</div>
      </div>
    </Link>
  )
}

function FeedCard({ item }) {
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
      <button className="feed-share" onClick={share} aria-label="分享">↗</button>
      <div className="feed-card-body">
        <div className="feed-title">{item.titleShort || item.title}</div>
      </div>
    </Link>
  )
}

function Home({ manifest, onContact }) {
  const items = useFeed()
  const [tab, setTab] = useState('all')
  const [visible, setVisible] = useState(30)
  useEffect(() => { setVisible(30) }, [tab])
  if (!manifest) return <div className="loading">加载中…</div>
  if (manifest.error) return <div className="notice">目录加载失败，请检查 /catalog/manifest.json</div>
  const total = manifest.store?.totalItems || 0
  const feed = items || []
  const showFeed = tab === 'all' || tab === 'new'
  const shown = showFeed ? feed.slice(0, visible) : []
  const heroImgs = feed.slice(0, 8)
  return (
    <>
      <PdpTopBar storeName={manifest.store?.name} onContact={onContact} />
      <CategoryHero
        title={manifest.store?.name || '精选货源'}
        cn
        kicker="WEIXIANG ALBUM SELECT"
        meta={`${total} 件商品 · ${manifest.sections?.length || 0} 个大类 · ${manifest.sources?.length || 0} 个货源`}
        items={heroImgs}
        action={<button className="home-openapp" onClick={onContact}>打开APP</button>}
      />

      {manifest.sections.map((section) => (
        <section className="section" key={section.id}>
          <Link className="section-head section-link" to={`/section/${section.id}`}>
            <h2>{section.name}</h2>
            <span>{section.leaves.reduce((a, l) => a + l.count, 0)} 件 · 查看全部 →</span>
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
                加载更多（{shown.length}/{feed.length}）
              </button>
            ) : null}
          </>
        ) : <div className="empty">暂无{tab === 'video' ? '视频' : '图集'}内容</div>}
      </section>

      <div className="notice">
        每个最小分类最多展示 5000 件；当前为真实样本目录。
      </div>
    </>
  )
}

function LeafPage({ manifest }) {
  const { leafId } = useParams()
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

  if (!manifest) return <div className="loading">加载中…</div>
  if (!leaf) return <div className="notice">分类不存在</div>

  const latin = /^[A-Za-z0-9 .&'-]+$/.test(leaf.name)

  return (
    <>
      <TopBar title={`${leaf.name} · ${leaf.count}`} back right={<SearchButton />} />
      <CategoryHero
        title={leaf.name}
        cn={!latin}
        kicker={`${leaf.section?.name || ''} COLLECTION`}
        meta={`${leaf.count} 件商品${TYPE_EN[leaf.name] ? ` · ${TYPE_EN[leaf.name]}` : ''}`}
        items={items}
      />
      <div className="leaf-toolbar">
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`在${leaf.name}中搜索`} />
      </div>
      {brands.length > 1 ? (
        <div className="brand-chips">
          <button className={`brand-chip${brand === '' ? ' active' : ''}`} onClick={() => setBrand('')}>
            全部 {leaf.count}
          </button>
          {brands.map((b) => (
            <button key={b.name} className={`brand-chip${brand === b.name ? ' active' : ''}`} onClick={() => setBrand(b.name)}>
              {b.name} {b.count}
            </button>
          ))}
        </div>
      ) : null}
      <div className="product-grid">
        {visible.map((item) => <ProductCard key={item.id} item={item} />)}
      </div>
      {visible.length === 0 && !loading ? <div className="empty">没有匹配商品</div> : null}
      {loaded < leaf.chunks.length ? (
        <button className="load-more" onClick={loadMore} disabled={loading}>
          {loading ? '加载中…' : `加载更多（${items.length}/${leaf.count}）`}
        </button>
      ) : null}
    </>
  )
}

function PdpTopBar({ storeName, onContact }) {
  return (
    <header className="pdp-topbar">
      <div className="pdp-top-left">
        <Link className="pdp-topitem" to="/">☰ <span>类别</span></Link>
        <Link className="pdp-topitem" to="/search">⌕ <span>搜索</span></Link>
      </div>
      <div className="pdp-brand">
        <span className="pdp-logo">精</span>
        <span>{storeName || '精选货源'}</span>
      </div>
      <div className="pdp-top-right">
        <span className="pdp-globe">◎</span>
        <button className="pdp-signin" onClick={onContact}>联系</button>
      </div>
    </header>
  )
}

function ProductPage({ manifest, onContact }) {
  const { id } = useParams()
  const { loading, item } = useProduct(id, manifest)
  const [active, setActive] = useState(0)
  const [shared, setShared] = useState(false)

  useEffect(() => { setActive(0) }, [id])

  if (loading) return <div className="loading">加载中…</div>
  if (!item) return <div className="notice">商品不存在</div>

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
      if (navigator.share) await navigator.share({ title: item.title, url })
      else { await navigator.clipboard.writeText(url); setShared(true); setTimeout(() => setShared(false), 1600) }
    } catch { /* user cancelled */ }
  }

  return (
    <div className="pdp-page">
      <PdpTopBar storeName={manifest?.store?.name} onContact={onContact} />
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
        <div className="pdp-seller">{item.source} · 货源直供</div>
        <h1>{item.title}</h1>
        <div className="pdp-actions">
          <ContactButton contact={manifest?.store?.contact} label="咨询费" className="pdp-consult" />
          <button className="pdp-share" onClick={share}>{shared ? '已复制' : '分享'}</button>
        </div>
        <div className="pdp-store">
          <div className="pdp-avatar">{(manifest?.store?.name || '精')[0]}</div>
          <div className="pdp-store-meta">
            <b>{manifest?.store?.name || '精选货源'}</b>
            <span>货源店铺</span>
          </div>
          <Link className="pdp-view-store" to="/">查看商店</Link>
        </div>
        <div className="pdp-stats-row">
          <div><span>新的</span><b>0</b></div>
          <div><span>全部的</span><b>{manifest?.store?.totalItems || 0}</b></div>
          <div><span>人气</span><b>0</b></div>
        </div>
        <div className="pdp-divider"><span>图形细节</span></div>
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
        <p className="pdp-note">货源来自 {item.source}。图片与描述版权归原供应商所有。</p>
      </div>
      <button
        className="pdp-whatsapp"
        aria-label="联系客服"
        onClick={() => {
          const wa = (manifest?.store?.contact?.whatsapp || '').replace(/[^\d]/g, '')
          if (wa) window.open(`https://wa.me/${wa}`, '_blank')
          else onContact()
        }}
      >☏</button>
    </div>
  )
}

function SectionPage({ manifest }) {
  const { sectionId } = useParams()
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

  if (!manifest) return <div className="loading">加载中…</div>
  if (!section) return <div className="notice">分类不存在</div>

  const total = section.leaves.reduce((a, l) => a + l.count, 0)
  const heroItems = items.length
    ? items
    : section.leaves.map((l) => ({ id: l.id, image: l.cover, cleanImage: l.coverClean, title: l.name }))

  return (
    <>
      <TopBar title={section.name} back right={<SearchButton />} />
      <CategoryHero
        title={SECTION_EN[section.id] || section.name}
        kicker={`${section.leaves.length} BRANDS & TYPES`}
        meta={`${total} 件商品`}
        items={heroItems}
      />
      <section className="section section-sub">
        <div className="section-head">
          <h2>分类</h2>
          <span>{section.leaves.length} 个</span>
        </div>
        <div className="leaf-grid">
          {section.leaves.map((leaf) => <LeafTile key={leaf.id} leaf={leaf} />)}
        </div>
      </section>
      <section className="section">
        <div className="section-head">
          <h2>{section.name}</h2>
          <span>{items.length} / {total}</span>
        </div>
        <div className="product-grid">
          {items.map((item) => <ProductCard key={item.id} item={item} />)}
        </div>
        {round < maxChunks ? (
          <button className="load-more" onClick={loadMore} disabled={loading}>
            {loading ? '加载中…' : `加载更多（${items.length}/${total}）`}
          </button>
        ) : null}
      </section>
    </>
  )
}

function SearchPage() {
  const items = useSearchLite()
  const [q, setQ] = useState('')
  const fuse = useMemo(() => new Fuse(items || [], {
    keys: ['title', 'brand', 'leafName'],
    threshold: 0.35,
    ignoreLocation: true,
  }), [items])
  const results = q.trim() ? fuse.search(q).map((r) => r.item) : []
  return (
    <>
      <TopBar title="搜索" back />
      <div className="leaf-toolbar">
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="搜索品牌 / 类型 / 标题" />
      </div>
      {q.trim() && <div className="search-count">{results.length} 个结果</div>}
      <div className="product-grid">
        {results.map((item) => <ProductCard key={item.id} item={item} />)}
      </div>
      {!q.trim() ? <div className="empty">输入关键词开始搜索</div> : null}
    </>
  )
}

function ContactButton({ contact, label = '联系客服', className = 'btn' }) {
  const [open, setOpen] = useState(false)
  const whatsapp = (contact?.whatsapp || '').replace(/[^\d]/g, '')
  const href = whatsapp ? `https://wa.me/${whatsapp}` : ''
  return (
    <>
      <button className={className} onClick={() => { if (href) window.open(href, '_blank'); else setOpen(true) }}>
        {label}
      </button>
      {open ? (
        <div className="modal" onClick={() => setOpen(false)}>
          <div className="sheet" onClick={(e) => e.stopPropagation()}>
            <h3>联系客服</h3>
            <p className="muted">还没有配置联系方式。请在 <code>catalog/manifest.json</code> 的 <code>store.contact</code> 里填写 WhatsApp 或微信号。</p>
            <button className="btn ghost" onClick={() => setOpen(false)}>知道了</button>
          </div>
        </div>
      ) : null}
    </>
  )
}

function BottomNav({ onContact }) {
  const { pathname } = useLocation()
  return (
    <nav className="bottom-nav">
      <Link className={pathname === '/' ? 'active' : ''} to="/">
        <span className="nav-icon">▦</span><span>类别</span>
      </Link>
      <button onClick={onContact}>
        <span className="nav-icon">☏</span><span>联系</span>
      </button>
    </nav>
  )
}

function ContactSheet({ contact, onClose }) {
  const whatsapp = (contact?.whatsapp || '').replace(/[^\d]/g, '')
  return (
    <div className="modal" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <h3>联系客服</h3>
        {whatsapp ? (
          <a className="btn" href={`https://wa.me/${whatsapp}`} target="_blank" rel="noreferrer">WhatsApp</a>
        ) : (
          <p className="muted">请在 <code>catalog/manifest.json</code> 的 <code>store.contact</code> 配置 WhatsApp / 微信。</p>
        )}
        {contact?.wechat ? <p className="muted">微信：{contact.wechat}</p> : null}
        <button className="btn ghost" onClick={onClose}>关闭</button>
      </div>
    </div>
  )
}

export default function App() {
  const manifest = useManifest()
  const [contactOpen, setContactOpen] = useState(false)
  const location = useLocation()
  const hideNav = location.pathname.startsWith('/product/')
  return (
    <div className={`app-shell ${hideNav ? 'pdp-shell' : ''}`}>
      <Routes>
        <Route path="/" element={<Home manifest={manifest} onContact={() => setContactOpen(true)} />} />
        <Route path="/section/:sectionId" element={<SectionPage manifest={manifest} />} />
        <Route path="/leaf/:leafId" element={<LeafPage manifest={manifest} />} />
        <Route path="/product/:id" element={<ProductPage manifest={manifest} onContact={() => setContactOpen(true)} />} />
        <Route path="/search" element={<SearchPage />} />
        <Route path="*" element={<Home manifest={manifest} onContact={() => setContactOpen(true)} />} />
      </Routes>
      {!hideNav ? <BottomNav onContact={() => setContactOpen(true)} /> : null}
      {contactOpen ? <ContactSheet contact={manifest?.store?.contact} onClose={() => setContactOpen(false)} /> : null}
    </div>
  )
}
