# K-GAFFER · AI 감독 페르소나 챗봇

> 2024 K리그1 전술 분석 대시보드 **K-GAFFER**에서, 경기 데이터를 보며 **그 경기 당시의 실제 감독 말투로** 대화할 수 있는 챗봇 기능만 따로 정리한 저장소입니다.
>
> 원본 프로젝트(대시보드 전체): https://github.com/Miasanmia1213/kleague_visualize

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 무엇을 | 사용자가 대시보드에서 고른 경기에 대해, 그 팀 감독 페르소나가 경기 데이터를 근거로 답하는 챗봇 |
| 왜 | 슈팅맵, xG 그래프만으로는 "그래서 왜 졌는데?"라는 질문에 답하기 어렵다. 숫자를 **사람의 말**로 풀어 주는 인터페이스가 필요했다. |
| 핵심 설계 | ① 경기 날짜별 감독 자동 전환 ② 감독 12명(기본값 포함)의 말투 프로필 ③ 실제 경기 기록 주입 ④ 캐릭터 이탈 방지 규칙 |
| 기술 | Python, Dash, Plotly, pandas, Google Gemini (gemini-2.0-flash) |

## 동작 흐름

```text
사용자: 팀 · 경기 선택 → 'Talk' 탭에서 질문
          │
          ▼
① 경기 날짜 확인 ──▶ MANAGER_HISTORY 조회 ──▶ 그 날짜의 감독 (예: 전북 3월=단 페트레스쿠, 6월=김두현)
          │
          ▼
② 감독 말투 프로필 로드 (말투 / 관점 / 자주 쓰는 표현 / 금지 표현)
          │
          ▼
③ 경기 데이터 요약 (점수, xG, 슈팅 수 → 승·무·패에 따른 감정 가이드)
          │
          ▼
④ 프롬프트 조립 [ROLE] + [MATCH DATA] + [SPEECH RULES] + [STRICT] + 최근 대화 5턴
          │
          ▼
Gemini 응답 → 감독 사진과 함께 채팅 말풍선으로 표시
```

## 문서

| 문서 | 내용 |
| --- | --- |
| [`persona/manager-profiles.md`](persona/manager-profiles.md) | 감독 12개 프로필(기본값 포함) 전체와 시즌 중 감독 교체 이력 |
| [`prompt/prompt-structure.md`](prompt/prompt-structure.md) | 프롬프트 4개 블록이 각각 어떤 문제를 막기 위해 들어갔는지 |
| [`docs/design-notes.md`](docs/design-notes.md) | 만들면서 부딪힌 문제와 해결, 한계와 개선 방향 |
| [`src/manager_chat.py`](src/manager_chat.py) | 대시보드에서 챗봇 로직만 떼어 낸 단독 실행 코드 |

## 이 프로젝트에서 보여 주고 싶은 것

1. **페르소나를 "구조"로 설계하기** — "○○ 감독처럼 말해"라는 한 줄 대신, 말투·관점·시그니처 표현·금지 표현 4축으로 나눠 모델이 지키기 쉬운 형태로 만들었다.
2. **세계관(시점) 고정** — 같은 팀이라도 경기 날짜에 따라 다른 감독이 말한다. 캐릭터가 "언제, 어디에" 있는지까지 고정해야 몰입이 깨지지 않는다.
3. **데이터가 감정을 결정하는 구조** — 결과와 xG에 따라 칭찬/분석/아쉬움의 톤을 정해, 같은 감독이라도 경기마다 다른 감정으로 말한다.

## 실행

```bash
pip install pandas google-generativeai python-dotenv
echo "GEMINI_API_KEY=발급받은_키" > api.env
cd k-gaffer && python src/manager_chat.py --team 전북 --game-id 126284 --data raw_data.csv
```

전체 대시보드는 원본 저장소의 `app.py`로 실행합니다.

## 참고

- 감독 프로필은 공개 인터뷰에서 드러나는 화법을 바탕으로 만든 팬 프로젝트용 설정이며, 실제 인물의 발언이 아닙니다.
- 데이터: 2024 K리그1 경기 기록
