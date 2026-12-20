// 🏆 한국형 실시간 티어 메이커 — 주제별 공유 카드 페이지 (/t/:id 또는 /t/:slug)
// SNS 크롤러에는 주제별 OG 메타를, 사람에게는 /?t=<id> 로의 즉시 이동을 제공한다.

const SITE_URL = 'https://rank.1yeol.com';

function esc(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function htmlResponse(body, status = 200) {
  return new Response(body, {
    status,
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': 'public, max-age=300',
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
    },
  });
}

function notFoundPage() {
  return htmlResponse("<!doctype html><html lang='ko'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>주제를 찾을 수 없어요 | 티어메이커</title><body style='font-family:sans-serif;padding:40px;text-align:center'><h1>주제를 찾을 수 없어요</h1><p><a href='/'>티어메이커 홈으로</a></p></body></html>", 404);
}

export async function onRequest(context) {
  const { env, params, request } = context;
  const url = new URL(request.url);
  const raw = Array.isArray(params.id) ? params.id[0] : params.id;
  const key = decodeURIComponent(String(raw || (url.pathname.match(/\/t\/([^/]+)/) || [])[1] || '')).trim();
  if (!key || !/^[A-Za-z0-9_-]{1,48}$/.test(key)) return notFoundPage();
  if (!env.DB) {
    return htmlResponse("<!doctype html><meta charset='utf-8'><title>준비 중 | 티어메이커</title><p>서비스 준비 중이에요.</p>", 503);
  }
  let row = null;
  try {
    if (/^\d+$/.test(key)) {
      row = await env.DB.prepare(
        `SELECT t.*,
           (SELECT COUNT(*) FROM items i WHERE i.topic_id = t.id) AS item_count,
           (SELECT COUNT(*) FROM tier_submissions s WHERE s.topic_id = t.id) AS submission_count
         FROM topics t WHERE t.id = ? AND t.status = 'active'`,
      ).bind(Number(key)).first();
    } else {
      row = await env.DB.prepare(
        `SELECT t.*,
           (SELECT COUNT(*) FROM items i WHERE i.topic_id = t.id) AS item_count,
           (SELECT COUNT(*) FROM tier_submissions s WHERE s.topic_id = t.id) AS submission_count
         FROM topics t WHERE t.slug = ? AND t.status = 'active'`,
      ).bind(key).first();
    }
  } catch (err) {
    console.error('share page db error', err);
  }
  if (!row) return notFoundPage();

  const topicId = Number(row.id);
  const title = `${row.title} 티어표 — 한국형 실시간 티어 메이커`;
  const desc = `${row.description || `${row.title} 항목 ${Number(row.item_count || 0)}개를 S부터 D까지 골라 배치하세요.`} 지금 ${Number(row.submission_count || 0)}명이 참여했어요. 내 티어표를 저장·공유하고 전체 평균 티어와 비교해 보세요!`;
  const canonical = `${SITE_URL}/t/${topicId}`;
  const langRaw = (url.searchParams.get('lang') || '').trim().toLowerCase();
  const lang = (langRaw === 'en' || langRaw === 'ko') ? langRaw : '';
  const target = `/?t=${topicId}${lang ? `&lang=${lang}` : ''}`;
  const page = `<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(title)} | 티어메이커</title>
<meta name="description" content="${esc(desc)}">
<link rel="canonical" href="${esc(canonical)}">
<link rel="alternate" hreflang="ko" href="${esc(canonical)}">
<link rel="alternate" hreflang="en" href="${esc(canonical)}?lang=en">
<link rel="alternate" hreflang="x-default" href="${esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="티어메이커">
<meta property="og:locale" content="ko_KR">
<meta property="og:title" content="${esc(title)}">
<meta property="og:description" content="${esc(desc)}">
<meta property="og:url" content="${esc(canonical)}">
<meta property="og:image" content="${SITE_URL}/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="${esc(title)}">
<meta name="twitter:description" content="${esc(desc)}">
<meta name="twitter:image" content="${SITE_URL}/og-image.png">
<meta http-equiv="refresh" content="0;url=${esc(target)}">
<script>location.replace(${JSON.stringify(target)});</script>
</head><body style="font-family:sans-serif;padding:40px;text-align:center">
<h1>${esc(row.title)} 티어표</h1>
<p><a href="${esc(target)}">티어메이커에서 내 티어표 만들기 →</a></p>
</body></html>`;
  return htmlResponse(page, 200);
}
