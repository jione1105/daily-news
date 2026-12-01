# daily-news — 국제곡물 일일시황 아카이브

국제곡물 AI 리서치실이 매 영업일 오전에 발간하는 일일시황리포트를 날짜별로 보는 Streamlit 앱.

- 리포트는 매 영업일 07:17(한국시간) 자동 작성되어 리포트 보관 DB(Supabase)에 저장된다.
- 이 앱은 DB에서 리포트를 읽어 정식 리포트 형태로 보여주기만 한다.
- 사이드바: Daily / Weekly, 날짜 버튼. 처음 열면 가장 최신 리포트가 열린다.
- 특정 날짜 바로가기: 주소 끝에 `?date=2026-12-01`

실행: `pip install -r requirements.txt` → `streamlit run app.py`
