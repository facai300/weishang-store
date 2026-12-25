import { useEffect, useState } from 'react'

export const LANGS = [
  { code: 'zh', label: '中文', rtl: false },
  { code: 'en', label: 'English', rtl: false },
  { code: 'ja', label: '日本語', rtl: false },
  { code: 'ko', label: '한국어', rtl: false },
  { code: 'es', label: 'Español', rtl: false },
  { code: 'fr', label: 'Français', rtl: false },
  { code: 'de', label: 'Deutsch', rtl: false },
  { code: 'ru', label: 'Русский', rtl: false },
  { code: 'ar', label: 'العربية', rtl: true },
]

const DICT = {
  zh: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'WhatsApp 聊天', copyNumber: '复制号码',
    loading: '加载中…', manifestError: '目录加载失败', storeName: '精选货源', openApp: '打开APP',
    viewAll: '查看全部', items: '件', goods: '件商品', search: '搜索', category: '类别',
    contact: '联系', back: '返回', share: '分享', copied: '已复制', consult: '咨询费',
    loadMore: '加载更多', noMatch: '没有匹配商品', missingLeaf: '分类不存在',
    missingProduct: '商品不存在', searchIn: '在中搜索', all: '全部', results: '个结果',
    searchPlaceholder: '搜索品牌 / 类型 / 标题', searchHint: '输入关键词开始搜索',
    feedEmpty: '暂无内容', newItems: '新的', totalItems: '全部的', popularity: '人气',
    details: '图形细节', sourceDirect: '货源直供', store: '货源店铺', viewStore: '查看商店',
    contactService: '联系客服', noContact: '还没有配置联系方式。', gotIt: '知道了',
    wechat: '微信', close: '关闭', sourceNote: '图片与描述版权归原供应商所有。',
    language: '语言', video: '视频', photos: '图集', collection: '系列',
    reviewBanner: '📣 滑动查看 ➡ 真实全球买家订单 · 每日更新',
  },
  en: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'Chat on WhatsApp', copyNumber: 'Copy number',
    loading: 'Loading…', manifestError: 'Catalog failed to load', storeName: 'Selected Supply', openApp: 'Open App',
    viewAll: 'View all', items: 'items', goods: 'items', search: 'Search', category: 'Categories',
    contact: 'Contact', back: 'Back', share: 'Share', copied: 'Copied', consult: 'Inquiry',
    loadMore: 'Load more', noMatch: 'No matching items', missingLeaf: 'Category not found',
    missingProduct: 'Item not found', searchIn: 'Search in', all: 'All', results: 'results',
    searchPlaceholder: 'Search brand / type / title', searchHint: 'Type a keyword to search',
    feedEmpty: 'Nothing here yet', newItems: 'New', totalItems: 'Total', popularity: 'Popular',
    details: 'Details', sourceDirect: 'Direct from supplier', store: 'Supplier store', viewStore: 'View store',
    contactService: 'Contact us', noContact: 'No contact configured yet.', gotIt: 'Got it',
    wechat: 'WeChat', close: 'Close', sourceNote: 'Images and descriptions belong to the original supplier.',
    language: 'Language', video: 'Videos', photos: 'Photos', collection: 'Collection',
    reviewBanner: '📣 Swipe to view ➡ Real global buyer orders · Updated daily',
  },
  ja: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'WhatsAppでチャット', copyNumber: '番号をコピー',
    loading: '読み込み中…', manifestError: 'カタログの読み込みに失敗しました', storeName: 'セレクト仕入れ',
    openApp: 'アプリを開く', viewAll: 'すべて見る', items: '点', goods: '点の商品', search: '検索',
    category: 'カテゴリ', contact: 'お問い合わせ', back: '戻る', share: '共有', copied: 'コピーしました',
    consult: 'お問い合わせ', loadMore: 'もっと見る', noMatch: '該当する商品がありません',
    missingLeaf: 'カテゴリが見つかりません', missingProduct: '商品が見つかりません', searchIn: '検索：',
    all: 'すべて', results: '件', searchPlaceholder: 'ブランド / 種類 / タイトルで検索',
    searchHint: 'キーワードを入力してください', feedEmpty: 'コンテンツがありません',
    newItems: '新着', totalItems: '全商品', popularity: '人気', details: 'ディテール',
    sourceDirect: '仕入れ先直送', store: '仕入れ先ストア', viewStore: 'ストアを見る',
    contactService: 'お問い合わせ', noContact: '連絡先が設定されていません。', gotIt: '了解',
    wechat: 'WeChat', close: '閉じる', sourceNote: '画像と説明の著作権は仕入れ先に帰属します。',
    language: '言語', video: '動画', photos: '写真', collection: 'コレクション',
    reviewBanner: '📣 スワイプして見る ➡ 世界中の実際の購入者レビュー · 毎日更新',
  },
  ko: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'WhatsApp 채팅', copyNumber: '번호 복사',
    loading: '불러오는 중…', manifestError: '카탈로그를 불러오지 못했습니다', storeName: '선별 공급',
    openApp: '앱 열기', viewAll: '전체 보기', items: '개', goods: '개 상품', search: '검색',
    category: '카테고리', contact: '문의', back: '뒤로', share: '공유', copied: '복사됨',
    consult: '문의', loadMore: '더 보기', noMatch: '일치하는 상품이 없습니다',
    missingLeaf: '카테고리를 찾을 수 없습니다', missingProduct: '상품을 찾을 수 없습니다',
    searchIn: '검색:', all: '전체', results: '개 결과', searchPlaceholder: '브랜드 / 유형 / 제목 검색',
    searchHint: '키워드를 입력하세요', feedEmpty: '콘텐츠가 없습니다', newItems: '신상품',
    totalItems: '전체', popularity: '인기', details: '디테일', sourceDirect: '공급처 직배송',
    store: '공급처 스토어', viewStore: '스토어 보기', contactService: '문의하기',
    noContact: '연락처가 설정되지 않았습니다.', gotIt: '확인', wechat: '위챗', close: '닫기',
    sourceNote: '이미지와 설명의 저작권은 공급처에 있습니다.', language: '언어', video: '동영상',
    photos: '사진', collection: '컬렉션',
    reviewBanner: '📣 옆으로 넘겨 보기 ➡ 실제 해외 구매자 후기 · 매일 업데이트',
  },
  es: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'Chatear por WhatsApp', copyNumber: 'Copiar número',
    loading: 'Cargando…', manifestError: 'No se pudo cargar el catálogo', storeName: 'Proveedor seleccionado',
    openApp: 'Abrir app', viewAll: 'Ver todo', items: 'artículos', goods: 'artículos', search: 'Buscar',
    category: 'Categorías', contact: 'Contacto', back: 'Atrás', share: 'Compartir', copied: 'Copiado',
    consult: 'Consulta', loadMore: 'Cargar más', noMatch: 'Sin resultados', missingLeaf: 'Categoría no encontrada',
    missingProduct: 'Artículo no encontrado', searchIn: 'Buscar en', all: 'Todos', results: 'resultados',
    searchPlaceholder: 'Buscar marca / tipo / título', searchHint: 'Escribe para buscar',
    feedEmpty: 'Sin contenido', newItems: 'Nuevo', totalItems: 'Total', popularity: 'Popular',
    details: 'Detalles', sourceDirect: 'Directo del proveedor', store: 'Tienda del proveedor',
    viewStore: 'Ver tienda', contactService: 'Contactar', noContact: 'Sin contacto configurado.',
    gotIt: 'Entendido', wechat: 'WeChat', close: 'Cerrar',
    sourceNote: 'Las imágenes y descripciones pertenecen al proveedor original.', language: 'Idioma',
    video: 'Vídeos', photos: 'Fotos', collection: 'Colección',
    reviewBanner: '📣 Desliza para ver ➡ Pedidos reales de compradores globales · Actualizado a diario',
  },
  fr: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'Discuter sur WhatsApp', copyNumber: 'Copier le numéro',
    loading: 'Chargement…', manifestError: 'Échec du chargement du catalogue', storeName: 'Fournisseur sélectionné',
    openApp: 'Ouvrir l’app', viewAll: 'Tout voir', items: 'articles', goods: 'articles', search: 'Rechercher',
    category: 'Catégories', contact: 'Contact', back: 'Retour', share: 'Partager', copied: 'Copié',
    consult: 'Demande', loadMore: 'Voir plus', noMatch: 'Aucun article', missingLeaf: 'Catégorie introuvable',
    missingProduct: 'Article introuvable', searchIn: 'Rechercher dans', all: 'Tout', results: 'résultats',
    searchPlaceholder: 'Marque / type / titre', searchHint: 'Saisissez un mot-clé',
    feedEmpty: 'Aucun contenu', newItems: 'Nouveau', totalItems: 'Total', popularity: 'Populaire',
    details: 'Détails', sourceDirect: 'Direct fournisseur', store: 'Boutique fournisseur',
    viewStore: 'Voir la boutique', contactService: 'Nous contacter', noContact: 'Aucun contact configuré.',
    gotIt: 'Compris', wechat: 'WeChat', close: 'Fermer',
    sourceNote: 'Les images et descriptions appartiennent au fournisseur.', language: 'Langue',
    video: 'Vidéos', photos: 'Photos', collection: 'Collection',
    reviewBanner: '📣 Glissez pour voir ➡ Commandes réelles d’acheteurs · Mis à jour chaque jour',
  },
  de: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'Per WhatsApp chatten', copyNumber: 'Nummer kopieren',
    loading: 'Wird geladen…', manifestError: 'Katalog konnte nicht geladen werden', storeName: 'Ausgewählte Ware',
    openApp: 'App öffnen', viewAll: 'Alle ansehen', items: 'Artikel', goods: 'Artikel', search: 'Suchen',
    category: 'Kategorien', contact: 'Kontakt', back: 'Zurück', share: 'Teilen', copied: 'Kopiert',
    consult: 'Anfrage', loadMore: 'Mehr laden', noMatch: 'Keine Treffer', missingLeaf: 'Kategorie fehlt',
    missingProduct: 'Artikel fehlt', searchIn: 'Suchen in', all: 'Alle', results: 'Ergebnisse',
    searchPlaceholder: 'Marke / Typ / Titel', searchHint: 'Suchbegriff eingeben',
    feedEmpty: 'Keine Inhalte', newItems: 'Neu', totalItems: 'Gesamt', popularity: 'Beliebt',
    details: 'Details', sourceDirect: 'Direkt vom Lieferanten', store: 'Lieferanten-Shop',
    viewStore: 'Shop ansehen', contactService: 'Kontakt', noContact: 'Kein Kontakt hinterlegt.',
    gotIt: 'Verstanden', wechat: 'WeChat', close: 'Schließen',
    sourceNote: 'Bilder und Beschreibungen gehören dem Lieferanten.', language: 'Sprache',
    video: 'Videos', photos: 'Fotos', collection: 'Kollektion',
    reviewBanner: '📣 Wischen zum Ansehen ➡ Echte Bestellungen weltweiter Kunden · Täglich aktualisiert',
  },
  ru: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'Написать в WhatsApp', copyNumber: 'Скопировать номер',
    loading: 'Загрузка…', manifestError: 'Не удалось загрузить каталог', storeName: 'Отобранный товар',
    openApp: 'Открыть приложение', viewAll: 'Смотреть все', items: 'товаров', goods: 'товаров',
    search: 'Поиск', category: 'Категории', contact: 'Связаться', back: 'Назад', share: 'Поделиться',
    copied: 'Скопировано', consult: 'Запрос', loadMore: 'Показать ещё', noMatch: 'Ничего не найдено',
    missingLeaf: 'Категория не найдена', missingProduct: 'Товар не найден', searchIn: 'Искать в',
    all: 'Все', results: 'результатов', searchPlaceholder: 'Бренд / тип / название',
    searchHint: 'Введите запрос', feedEmpty: 'Пока пусто', newItems: 'Новые', totalItems: 'Всего',
    popularity: 'Популярные', details: 'Детали', sourceDirect: 'Напрямую от поставщика',
    store: 'Магазин поставщика', viewStore: 'Смотреть магазин', contactService: 'Связаться',
    noContact: 'Контакты не настроены.', gotIt: 'Понятно', wechat: 'WeChat', close: 'Закрыть',
    sourceNote: 'Изображения и описания принадлежат поставщику.', language: 'Язык',
    video: 'Видео', photos: 'Фото', collection: 'Коллекция',
    reviewBanner: '📣 Листайте ➡ Реальные заказы покупателей со всего мира · Обновляется ежедневно',
  },
  ar: {
    whatsapp: 'WhatsApp', chatOnWhatsApp: 'دردشة عبر واتساب', copyNumber: 'نسخ الرقم',
    loading: 'جارٍ التحميل…', manifestError: 'تعذّر تحميل الكتالوج', storeName: 'مورد مختار',
    openApp: 'فتح التطبيق', viewAll: 'عرض الكل', items: 'منتج', goods: 'منتج', search: 'بحث',
    category: 'الفئات', contact: 'تواصل', back: 'رجوع', share: 'مشاركة', copied: 'تم النسخ',
    consult: 'استفسار', loadMore: 'عرض المزيد', noMatch: 'لا توجد نتائج', missingLeaf: 'الفئة غير موجودة',
    missingProduct: 'المنتج غير موجود', searchIn: 'ابحث في', all: 'الكل', results: 'نتيجة',
    searchPlaceholder: 'ابحث بالعلامة / النوع / العنوان', searchHint: 'اكتب كلمة للبحث',
    feedEmpty: 'لا يوجد محتوى', newItems: 'جديد', totalItems: 'الإجمالي', popularity: 'الأكثر رواجًا',
    details: 'التفاصيل', sourceDirect: 'مباشرة من المورّد', store: 'متجر المورّد',
    viewStore: 'عرض المتجر', contactService: 'تواصل معنا', noContact: 'لم تُضبط وسيلة تواصل.',
    gotIt: 'حسنًا', wechat: 'ويتشات', close: 'إغلاق',
    sourceNote: 'الصور والأوصاف ملك للمورّد الأصلي.', language: 'اللغة', video: 'فيديو',
    photos: 'صور', collection: 'مجموعة',
    reviewBanner: '📣 اسحب للمشاهدة ➡ طلبات مشترين حقيقيين حول العالم · تحديث يومي',
  },
}

export const LANG_CODES = LANGS.map((l) => l.code)

export function detectLang() {
  try {
    const param = new URLSearchParams(window.location.search).get('lang')
    if (param && LANG_CODES.includes(param)) {
      localStorage.setItem('lang', param)
      return param
    }
    const saved = localStorage.getItem('lang')
    if (saved && LANG_CODES.includes(saved)) return saved
  } catch { /* ignore */ }
  const nav = (navigator.languages || [navigator.language || 'zh'])
  for (const raw of nav) {
    const code = String(raw).toLowerCase().split('-')[0]
    if (LANG_CODES.includes(code)) return code
  }
  return 'zh'
}

export function useLang() {
  const [lang, setLang] = useState(detectLang)
  useEffect(() => {
    try { localStorage.setItem('lang', lang) } catch { /* ignore */ }
    const meta = LANGS.find((l) => l.code === lang)
    document.documentElement.lang = lang
    document.documentElement.dir = meta?.rtl ? 'rtl' : 'ltr'
  }, [lang])
  return [lang, setLang]
}

export const t = (lang, key) => (DICT[lang] || DICT.zh)[key] ?? DICT.zh[key] ?? key

export const leafLabel = (leaf, lang) =>
  (leaf?.names && (leaf.names[lang] || leaf.names.zh)) || leaf?.name || ''

export const sectionLabel = (section, lang) =>
  (section?.names && (section.names[lang] || section.names.zh)) || section?.name || ''
