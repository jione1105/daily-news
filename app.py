"""국제곡물 일일시황 아카이브 (Streamlit)

매 영업일 07:17 Claude 예약 작업이 Supabase(리포트 보관 DB)에 저장한 일일시황리포트를
정식 리포트 형태로 보여준다. 금요일에는 그 주 일일리포트를 요약한 주간시황리포트(보고팀)도 보여준다.
이 앱은 읽기만 한다.
"""

from __future__ import annotations

import datetime as dt
import html
import re

import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="국제곡물 일일시황 아카이브", page_icon="🌾", layout="wide")

st.markdown(
    """
    <style>
        .block-container { padding-top: 2.0rem !important; padding-left: 2.0rem !important; padding-right: 2.0rem !important; }
        section[data-testid="stSidebar"] .block-container { padding-top: 2.0rem !important; padding-left: 2.0rem !important; padding-right: 2.0rem !important; }
        section[data-testid="stSidebar"] hr { margin-left: 0rem !important; margin-right: 0rem !important; }
        div.stButton > button[kind="primary"] {
            background-color: #E2EBF5 !important; color: #1E3E62 !important;
            border: 1px solid #B0C4DE !important; font-weight: bold !important;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

# ── Supabase (리포트 보관 DB) ─────────────────────────────────────────
# publishable 키는 공개용 읽기 키다. DB 쪽에서 '읽기만' 허용돼 있어 이 키로는 쓰기·삭제가 안 된다.
# secret 키는 절대 여기에 넣지 않는다. Streamlit Secrets에 값이 있으면 그것을 우선 쓴다.
def _secret(key: str, default: str) -> str:
  try:
    return st.secrets.get(key, default)
  except Exception:  # secrets 파일이 없으면 기본값
    return default


SUPABASE_URL = _secret("SUPABASE_URL", "https://ytvzockkuwyebxisaljv.supabase.co")
SUPABASE_KEY = _secret("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_L1Nn1hZwImiJT1Ht5LBzkw_Ic1rRFtG")
HEADERS = {"apikey": SUPABASE_KEY}
WD = ["월", "화", "수", "목", "금", "토", "일"]


def _get(table: str, params: dict) -> list:
  r = requests.get(f"{SUPABASE_URL}/rest/v1/{table}", params=params, headers=HEADERS, timeout=20)
  r.raise_for_status()
  return r.json()


@st.cache_data(ttl=300, show_spinner=False)
def fetch_days() -> list:
  return _get(
      "daily_reports",
      {"select": "report_date,title,summary", "status": "eq.published", "order": "report_date.desc", "limit": "400"},
  )


@st.cache_data(ttl=300, show_spinner=False)
def fetch_report(report_date: str) -> dict | None:
  rows = _get(
      "daily_reports",
      {
          "select": "report_date,summary,body_md,"
          "report_articles(article_no,title,source_name,url,published_on),"
          "report_events(id,occurred,country,items,description,article_nos)",
          "report_date": f"eq.{report_date}",
      },
  )
  if not rows:
    return None
  rep = rows[0]
  rep["report_articles"] = sorted(rep.get("report_articles") or [], key=lambda a: a.get("article_no") or 0)
  rep["report_events"] = sorted(rep.get("report_events") or [], key=lambda e: e.get("id") or 0)
  return rep


@st.cache_data(ttl=300, show_spinner=False)
def fetch_weeks() -> list:
  return _get(
      "weekly_reports",
      {
          "select": "week_start,week_end,title,summary,body_md,daily_dates,missing_dates",
          "status": "eq.published",
          "order": "week_start.desc",
          "limit": "200",
      },
  )


# ── 정식 리포트 만들기 ───────────────────────────────────────────────
# DB 본문에서 정식 리포트 부분(분야별 시황, 최근 3일 흐름)만 골라내고,
# 수집 건수·미달 사유·반려 기사·검수 결과 같은 내부 기록은 버린다.

def esc(v) -> str:
  return html.escape("" if v is None else str(v), quote=True)


def safe_url(u) -> str:
  return u if isinstance(u, str) and u.startswith("https://") else ""


def cite_btn(n) -> str:
  n = int(n)
  return f'<button type="button" class="cite" data-n="{n}" title="참고 기사 {n}">{n}</button>'


def inline(t: str) -> str:
  h = esc(t)
  h = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", h)
  h = re.sub(
      r"\[([^\]]+)\]\((https://[^)\s]+)\)",
      lambda m: f'<a href="{m.group(2)}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>',
      h,
  )
  h = re.sub(r"\[(\d{1,3})\]", lambda m: cite_btn(m.group(1)), h)
  # 인용 번호 묶음과 뒤 마침표가 줄바꿈으로 갈라지지 않게 묶는다.
  h = re.sub(r'((?:<button type="button" class="cite"[^>]*>\d+</button>)+)([.,)]?)', r'<span class="cg">\1\2</span>', h)
  return h


INTERNAL = re.compile(r"기준일 내|수집|판단 불가|기사(는|가) (없|미확인)")


def drop_internal(text: str) -> str:
  """수집 과정 메모 문장은 빼고, 그 문장의 인용 번호는 앞 문장 끝으로 옮긴다."""
  keep, carried = [], []
  for p in re.split(r"(?<=\.)\s+", text):
    if INTERNAL.search(p):
      carried += re.findall(r"\[\d{1,3}\]", p)
    else:
      keep.append(p)
  if not keep:
    return ""
  if carried:
    last = re.sub(r"\.\s*$", "", keep.pop())
    keep.append(f"{last} {''.join(carried)}.")
  return " ".join(keep)


def sections(body: str | None) -> list:
  out, cur = [], None
  for line in (body or "").splitlines():
    if line.startswith("## "):
      cur = {"title": line[3:].strip(), "lines": []}
      out.append(cur)
    elif cur is not None:
      cur["lines"].append(line)
  return out


def cells(line: str) -> list:
  return [c.strip() for c in line.strip().strip("|").split("|")]


def table_rows(lines: list) -> list:
  rows = [l for l in lines if l.startswith("|")][1:]
  return [cells(l) for l in rows if not re.match(r"^\|\s*-", l)]


def field_name(h: str) -> str:
  h = re.sub(r"\s*[—–-]\s*수집.*$", "", h)
  return re.sub(r"\s*\(.*\)\s*$", "", h).strip()


def clean_cell(c: str) -> str:
  return "—" if re.match(r"^-?\s*\(.*\)\s*$", c) or c == "-" else c


def render_body(body, events, articles) -> str:
  secs = sections(body)
  out = ["<h2>1. 분야별 시황</h2>"]
  market = next((s for s in secs if "분야별" in s["title"]), None)
  if market:
    is_open = False
    for l in market["lines"]:
      if l.startswith("### "):
        if is_open:
          out.append("</ul>")
        out.append(f"<h3>{esc(field_name(l[4:]))}</h3><ul>")
        is_open = True
      elif re.match(r"^\s*- ", l) and is_open:
        t = drop_internal(re.sub(r"^\s*- ", "", l))
        if t:
          out.append(f"<li>{inline(t)}</li>")
    if is_open:
      out.append("</ul>")
  else:
    out.append('<p class="none">—</p>')

  out.append("<h2>2. 주요 이벤트</h2>")
  if events:
    rows = "".join(
        f'<tr><td class="nw">{esc(e.get("occurred"))}</td><td>{esc(e.get("country"))}</td>'
        f'<td>{esc(e.get("items"))}</td><td>{esc(e.get("description"))}</td>'
        f'<td><span class="cg">{"".join(cite_btn(n) for n in (e.get("article_nos") or []))}</span></td></tr>'
        for e in events
    )
    out.append(f"<table><thead><tr><th>발생일</th><th>국가</th><th>품목</th><th>내용</th><th>출처</th></tr></thead><tbody>{rows}</tbody></table>")
  else:
    out.append('<p class="none">해당 없음</p>')

  flow = next((s for s in secs if "흐름" in s["title"]), None)
  rows = table_rows(flow["lines"]) if flow else []
  if rows:
    out.append("<h2>3. 최근 3일 흐름</h2>")
    body_rows = "".join(
        f'<tr><td class="nw">{esc(r[0])}</td><td>{inline(drop_internal(clean_cell(r[1] if len(r) > 1 else "")) or "—")}</td></tr>'
        for r in rows
    )
    out.append(f"<table class='flow'><thead><tr><th>분야</th><th>흐름</th></tr></thead><tbody>{body_rows}</tbody></table>")

  if articles:
    out.append('<h2>참고 기사</h2><ol class="refs">')
    for a in articles:
      u = safe_url(a.get("url"))
      t = f'<a href="{esc(u)}" target="_blank" rel="noopener noreferrer">{esc(a.get("title"))}</a>' if u else esc(a.get("title"))
      out.append(
          f'<li id="ref-{int(a.get("article_no") or 0)}"><span class="rn">[{int(a.get("article_no") or 0)}]</span> {t}'
          f'<span class="src"> · {esc(a.get("source_name"))} · {esc(a.get("published_on"))}</span></li>'
      )
    out.append("</ol>")
  return "".join(out)


def long_date(d: str) -> str:
  y, m, dd = (int(x) for x in d.split("-"))
  return f"{y}년 {m}월 {dd}일 ({WD[dt.date(y, m, dd).weekday()]})"


REPORT_CSS = """
body { margin: 0; padding: 0; background: transparent; color: #10213a;
  font-family: 'Malgun Gothic', 'Apple SD Gothic Neo', 'Noto Sans KR', Arial, sans-serif; line-height: 1.7; font-size: 15px; }
.paper { max-width: 900px; margin: 0 auto 24px; background: #fff; border: 1px solid #d9e5f3; border-radius: 6px; padding: 36px 44px; }
.mast { display: flex; justify-content: space-between; font-size: 13px; color: #52657f; border-bottom: 2px solid #1E3E62; padding-bottom: 8px; }
h1 { font-size: 26px; line-height: 1.3; margin: 20px 0 4px; color: #243642; }
.issuer { margin: 0 0 22px; font-size: 13px; color: #52657f; }
.summary { background: #F0F4F8; border-left: 5px solid #1E3E62; border-radius: 4px; padding: 14px 20px 6px; }
.summary h2 { font-size: 16px; margin: 0 0 8px; color: #1E3E62; background: none; border: 0; padding: 0; }
.summary ol { margin: 0; padding-left: 1.3em; }
.summary li { margin: 0 0 8px; }
h2 { font-size: 18px; margin: 30px 0 10px; padding: 8px 12px; background: #F0F4F8; border-left: 5px solid #1E3E62; }
h3 { font-size: 15px; margin: 18px 0 4px; color: #1E3E62; }
ul { margin: 0; padding-left: 1.2em; } li { margin: 3px 0; }
.none { color: #52657f; }
.cg { white-space: nowrap; }
.cite { border: 0; background: #E2EBF5; color: #1E3E62; font-size: 11px; line-height: 1.5; padding: 0 5px; border-radius: 4px; cursor: pointer; vertical-align: 2px; margin: 0 1px; font-family: inherit; }
table { width: 100%; border-collapse: collapse; font-size: 13.5px; margin: 6px 0; }
th { background: #243642; color: #fff; padding: 7px 8px; font-size: 13px; text-align: left; white-space: nowrap; }
td { padding: 7px 8px; border: 1px solid #D0D0D0; vertical-align: top; }
td.nw { white-space: nowrap; }
ol.refs { list-style: none; padding: 0; margin: 0; font-size: 13.5px; }
ol.refs li { padding: 5px 8px; border-bottom: 1px dashed #d9e5f3; border-radius: 4px; }
ol.refs li.hit { background: #E2EBF5; }
ol.refs .rn { color: #1E3E62; font-weight: 700; margin-right: 4px; }
ol.refs .src { color: #52657f; }
a { color: #1f5fa8; }
@media (max-width: 640px) { .paper { padding: 20px 16px; } td.nw { white-space: normal; } }
"""

REPORT_JS = """
document.addEventListener('click', function (e) {
  var b = e.target.closest('.cite'); if (!b) return; e.preventDefault();
  var li = document.getElementById('ref-' + b.dataset.n); if (!li) return;
  li.scrollIntoView({ block: 'center', behavior: 'smooth' });
  li.classList.add('hit'); setTimeout(function () { li.classList.remove('hit'); }, 1800);
});
"""


def report_html(rep: dict) -> str:
  d = rep["report_date"]
  summary = "".join(f"<li>{inline(s)}</li>" for s in (rep.get("summary") or []))
  body = render_body(rep.get("body_md"), rep["report_events"], rep["report_articles"])
  return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{REPORT_CSS}</style></head><body>
<article class="paper">
  <div class="mast"><span>국제곡물 AI 리서치실 · 일일시황</span><span>{esc(long_date(d))}</span></div>
  <h1>{esc(long_date(d))} 국제곡물 시황</h1>
  <p class="issuer">국제곡물 AI 리서치실 · 매 영업일 오전 발간</p>
  <section class="summary"><h2>오늘의 요약</h2><ol>{summary}</ol></section>
  {body}
</article><script>{REPORT_JS}</script></body></html>"""


# ── 주간시황리포트 (보고팀) ─────────────────────────────────────────

def inline_weekly(t: str) -> str:
  h = esc(t)
  h = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", h)
  h = re.sub(
      r"\[([^\]]+)\]\((https://[^)\s]+)\)",
      lambda m: f'<a href="{m.group(2)}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>',
      h,
  )
  # 근거 일일리포트 날짜 [12/01] → 작은 날짜 표시
  h = re.sub(r"\[(\d{1,2}/\d{1,2})\]", r'<span class="dtag">\1</span>', h)
  h = re.sub(r'((?:<span class="dtag">[^<]+</span>)+)([.,)]?)', r'<span class="cg">\1\2</span>', h)
  return h


def render_weekly_body(body: str | None) -> str:
  """주간 본문 마크다운을 그린다. 내부 기록(검수) 절은 건너뛴다."""
  out, lines, i = [], (body or "").splitlines(), 0
  skip = False
  while i < len(lines):
    l = lines[i]
    if l.startswith("# "):
      i += 1
      continue
    if l.startswith("## "):
      skip = "검수" in l
      if not skip:
        out.append(f"<h2>{esc(l[3:].strip())}</h2>")
      i += 1
      continue
    if skip:
      i += 1
      continue
    if l.startswith("### "):
      out.append(f"<h3>{esc(l[4:].strip())}</h3>")
      i += 1
      continue
    if l.startswith("|"):
      block = []
      while i < len(lines) and lines[i].startswith("|"):
        block.append(lines[i])
        i += 1
      head = cells(block[0])
      rows = [cells(b) for b in block[1:] if not re.match(r"^\|\s*-", b)]
      th = "".join(f"<th>{esc(h)}</th>" for h in head)
      trs = "".join("<tr>" + "".join(f"<td>{inline_weekly(c)}</td>" for c in row) + "</tr>" for row in rows)
      out.append(f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>")
      continue
    if re.match(r"^\s*- ", l):
      items = []
      while i < len(lines) and re.match(r"^\s*- ", lines[i]):
        text = re.sub(r"^\s*- ", "", lines[i])
        items.append(f"<li>{inline_weekly(text)}</li>")
        i += 1
      out.append(f"<ul>{''.join(items)}</ul>")
      continue
    if l.strip():
      out.append(f"<p>{inline_weekly(l)}</p>")
    i += 1
  return "".join(out)


def md_short(d: str) -> str:
  y, m, dd = (int(x) for x in d.split("-"))
  return f"{m:02d}/{dd:02d}({WD[dt.date(y, m, dd).weekday()]})"


def week_label(w: dict) -> str:
  m = re.search(r"(\d{1,2}월 \d주차)", w.get("title") or "")
  name = m.group(1) if m else w["week_start"]
  return f"{name} ({w['week_start'][5:].replace('-', '/')}~{w['week_end'][5:].replace('-', '/')})"


def weekly_html(w: dict) -> str:
  summary = "".join(f"<li>{inline_weekly(s)}</li>" for s in (w.get("summary") or []))
  used = sorted(w.get("daily_dates") or [])
  missing = sorted(w.get("missing_dates") or [])
  scope = f"대상: {md_short(w['week_start'])} ~ {md_short(w['week_end'])} 일일시황리포트 {len(used)}건"
  if missing:
    scope += " · 휴간 " + ", ".join(md_short(d) for d in missing)
  return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{REPORT_CSS}
.dtag {{ display: inline-block; font-size: 11px; line-height: 1.5; padding: 0 5px; margin: 0 1px; border-radius: 4px; background: #E2EBF5; color: #1E3E62; vertical-align: 2px; }}
</style></head><body>
<article class="paper">
  <div class="mast"><span>국제곡물 AI 리서치실 · 주간시황</span><span>{esc(w['week_start'])} ~ {esc(w['week_end'])}</span></div>
  <h1>{esc(w.get('title'))}</h1>
  <p class="issuer">{esc(scope)} · 매주 금요일 발간</p>
  <section class="summary"><h2>이번 주 요약</h2><ol>{summary}</ol></section>
  {render_weekly_body(w.get('body_md'))}
</article></body></html>"""


# ── 화면 ─────────────────────────────────────────────────────────────
if "nav_mode" not in st.session_state:
  st.session_state.nav_mode = "Daily"
if "selected_date" not in st.session_state:
  st.session_state.selected_date = st.query_params.get("date")
if "selected_week" not in st.session_state:
  st.session_state.selected_week = st.query_params.get("week")
  if st.session_state.selected_week:
    st.session_state.nav_mode = "Weekly"

st.sidebar.title("📅 리포트 아카이브")
col1, col2 = st.sidebar.columns(2)
with col1:
  if st.button("Daily", type="primary" if st.session_state.nav_mode == "Daily" else "secondary", use_container_width=True):
    st.session_state.nav_mode = "Daily"
    st.rerun()
with col2:
  if st.button("Weekly", type="primary" if st.session_state.nav_mode == "Weekly" else "secondary", use_container_width=True):
    st.session_state.nav_mode = "Weekly"
    st.rerun()
st.sidebar.markdown("---")

if st.session_state.nav_mode == "Weekly":
  try:
    weeks = fetch_weeks()
  except Exception:
    st.title("🌾 국제곡물 주간시황")
    st.error("주간 리포트 목록을 불러오지 못했습니다. 잠시 뒤 새로고침해 주세요.")
    st.stop()
  if not weeks:
    st.sidebar.warning("등록된 주간 리포트가 없습니다.")
    st.title("🌾 국제곡물 주간시황")
    st.info("아직 발간된 주간시황리포트가 없습니다. 매주 금요일 오전, 그 주 일일리포트를 요약해 올라옵니다.")
    st.stop()
  week_keys = [w["week_start"] for w in weeks]
  if st.session_state.selected_week not in week_keys:
    st.session_state.selected_week = week_keys[0]
  st.sidebar.markdown("<div style='margin-top: 10px;'></div>", unsafe_allow_html=True)
  for w in weeks:
    k = w["week_start"]
    if st.sidebar.button(f"📌  {week_label(w)}", key=f"btn_weekly_{k}", type="primary" if k == st.session_state.selected_week else "secondary", use_container_width=True):
      st.session_state.selected_week = k
      st.query_params["week"] = k
      st.rerun()
  cur_w = next(w for w in weeks if w["week_start"] == st.session_state.selected_week)
  components.html(weekly_html(cur_w), height=1400, scrolling=True)
  st.stop()

try:
  days = fetch_days()
except Exception:
  st.title("🌾 국제곡물 일일시황")
  st.error("리포트 목록을 불러오지 못했습니다. 잠시 뒤 새로고침해 주세요.")
  st.stop()

if not days:
  st.sidebar.warning("등록된 리포트가 없습니다.")
  st.title("🌾 국제곡물 일일시황")
  st.info("아직 발간된 리포트가 없습니다. 매 영업일 오전에 새 리포트가 들어옵니다.")
  st.stop()

date_list = [d["report_date"] for d in days]
if st.session_state.selected_date not in date_list:
  st.session_state.selected_date = date_list[0]
current = st.session_state.selected_date

st.sidebar.markdown("<div style='margin-top: 10px;'></div>", unsafe_allow_html=True)
for d in date_list:
  if st.sidebar.button(f"📌  {d}", key=f"btn_daily_{d}", type="primary" if d == current else "secondary", use_container_width=True):
    st.session_state.selected_date = d
    st.query_params["date"] = d
    st.rerun()

try:
  rep = fetch_report(current)
except Exception:
  rep = None
if not rep:
  st.error("이 날짜의 리포트를 불러오지 못했습니다.")
  st.stop()

components.html(report_html(rep), height=1400, scrolling=True)
