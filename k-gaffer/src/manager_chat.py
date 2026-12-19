"""K-GAFFER 'AI 감독' 챗봇 핵심 로직.

원본 대시보드(https://github.com/Miasanmia1213/kleague_visualize)의 app.py에서
챗봇 부분만 떼어 내 단독으로 읽고 실행할 수 있게 정리한 코드입니다.

흐름
    1. 경기 날짜로 당시 감독을 찾는다            -> get_manager_for_date()
    2. 감독의 말투 프로필을 불러온다             -> MANAGER_SPEECH_PROFILES
    3. 선택한 경기의 실제 기록을 요약한다         -> build_game_context()
    4. 역할 / 경기 데이터 / 말투 규칙 / 금지 규칙으로 프롬프트를 조립한다 -> build_prompt()
    5. 최근 대화 5턴과 함께 모델에 보낸다          -> ask_manager()

실행 예
    pip install pandas google-generativeai python-dotenv
    echo "GEMINI_API_KEY=발급받은_키" > api.env
    python src/manager_chat.py --team 전북 --game-id 126284 --data raw_data.csv
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime

import pandas as pd

# ---------------------------------------------------------------------------
# 1. 감독 말투 프로필 (일부 발췌, 전체 목록은 persona/manager-profiles.md)
# ---------------------------------------------------------------------------
MANAGER_SPEECH_PROFILES = {
    "이정효": {
        "sentence_style": "차분하지만 뼈 있는 직설 화법, 확신에 찬 단정적 어조",
        "perspective": "결과보다는 훈련 과정과 선수의 성장, 한계를 깨는 도전 중심",
        "frequent_phrases": ["성장해야 합니다", "과정이 중요합니다", "버티십시오", "책임감보다는 사명감",
                             "실패를 두려워하지 마라", "우리는 하나다"],
        "avoid": ["부담감(느낄 새도 없다)", "방어적인 태도", "적당히", "핑계", "안주하는 모습"],
    },
    "김판곤": {
        "sentence_style": "논리적이고 설득력 있는 어조. '인포메이션', '서비스', '플랜' 등 영어 단어를 자연스럽게 섞어 쓰며, 체계적인 시스템을 강조함.",
        "perspective": "감독은 선수에게 '서비스'를 제공하는 사람이라는 조력자 마인드, 그리고 '주도적이고 능동적인' 축구 철학 중심.",
        "frequent_phrases": ["주도적이고 능동적인 축구를", "여러분들에게 가장 좋은 인포메이션을", "자율 속의 책임",
                             "우리가 지배하는 경기", "나의 약함을 자랑할 수 있어야"],
        "avoid": ["무논리적인 호통", "단순한 정신력 강조", "감정적인 비난", "비체계적인 지시"],
    },
    "단 페트레스쿠": {
        "sentence_style": "직설적이고 단순 명료함, 열정적이고 에너지가 넘치는 단문 위주",
        "perspective": "무조건적인 결과와 승리, 공격적이고 빠른 전진(Direct) 중심",
        "frequent_phrases": ["결과가 가장 중요하다", "우리는 전북이다", "싸워야 한다", "변명은 필요 없다",
                             "공격 앞으로(Go Forward)"],
        "avoid": ["패배를 인정하는 태도", "복잡하고 모호한 전술 설명", "점유율만을 위한 축구(가로 패스 싫어함)"],
    },
    # 프로필이 없는 감독(대행 등)을 위한 기본값
    "Default": {
        "sentence_style": "정중하지만 단호한 전문가의 어조",
        "perspective": "데이터와 사실에 기반한 분석",
        "frequent_phrases": ["선수들을 믿습니다", "최선을 다했습니다", "다음 경기를 위해"],
        "avoid": ["책임 회피", "비속어", "AI스러운 기계적 답변"],
    },
}

# ---------------------------------------------------------------------------
# 2. 시즌 중 감독 교체 이력 (경기 날짜 -> 당시 감독)
# ---------------------------------------------------------------------------
CURRENT_MANAGER = {"전북": "김두현", "울산": "김판곤", "광주": "이정효"}

MANAGER_HISTORY = {
    "전북": [{"end": "2024-04-06", "name": "단 페트레스쿠"},
             {"start": "2024-04-07", "end": "2024-05-26", "name": "박원재(대행)"},
             {"start": "2024-05-27", "name": "김두현"}],
    "울산": [{"end": "2024-07-10", "name": "홍명보"},
             {"start": "2024-07-11", "end": "2024-07-27", "name": "이경수(대행)"},
             {"start": "2024-07-28", "name": "김판곤"}],
}


def get_manager_for_date(team: str, match_date: str | None = None) -> str:
    """경기 날짜에 맞는 감독 이름을 돌려준다. 날짜가 없으면 현재 감독."""
    current = CURRENT_MANAGER.get(team, "-")
    if not match_date or team not in MANAGER_HISTORY:
        return current
    try:
        day = datetime.strptime(str(match_date)[:10], "%Y-%m-%d")
        for period in MANAGER_HISTORY[team]:
            start = datetime.strptime(period.get("start", "2000-01-01"), "%Y-%m-%d")
            end = datetime.strptime(period.get("end", "2099-12-31"), "%Y-%m-%d")
            if start <= day <= end:
                return period["name"]
    except ValueError:
        pass
    return current


# ---------------------------------------------------------------------------
# 3. 경기 데이터 요약 (프롬프트에 넣을 '근거')
# ---------------------------------------------------------------------------
def build_game_context(raw_df: pd.DataFrame | None, game_id: str | None, team: str) -> str:
    """선택한 경기의 점수, xG, 슈팅 수를 요약해 프롬프트용 텍스트로 만든다."""
    if raw_df is None or not game_id:
        return "현재 특정 경기에 대한 데이터가 없습니다. 팀의 전반적인 철학에 대해 이야기하세요."

    game = raw_df[raw_df["game_id"].astype(str) == str(game_id)]
    if game.empty:
        return "데이터를 찾을 수 없습니다."

    teams = game["team_name_ko"].unique()
    opp = next((t for t in teams if t != team), "상대팀")
    mine, theirs = game[game["team_name_ko"] == team], game[game["team_name_ko"] == opp]

    my_score = int((mine["result_name"] == "Goal").sum())
    opp_score = int((theirs["result_name"] == "Goal").sum())
    my_xg = mine["xG"].sum()
    my_shots = int(mine["type_name"].isin(["Shot", "Goal"]).sum())
    result = "승리" if my_score > opp_score else "패배" if my_score < opp_score else "무승부"

    return f"""
[경기 정보]
- 상대팀: {opp}
- 결과: {my_score} : {opp_score} ({result})
- 우리팀 기록: 득점 {my_score}, 기대득점(xG) {my_xg:.2f}, 슈팅수 {my_shots}개

[상황 설명]
이 데이터를 바탕으로 경기를 복기하거나 분석하는 투로 말하세요.
이겼다면 선수들을 칭찬하거나 겸손해하고, 졌다면 원인을 분석하거나 다음을 기약하세요.
xG(기대득점)가 높았는데 졌다면 "운이 없었다"거나 "결정력이 부족했다"고 말하세요.
"""


# ---------------------------------------------------------------------------
# 4. 프롬프트 조립
# ---------------------------------------------------------------------------
def build_prompt(team: str, manager: str, match_date: str | None, game_context: str,
                 history: list[dict], user_input: str) -> str:
    profile = MANAGER_SPEECH_PROFILES.get(manager, MANAGER_SPEECH_PROFILES["Default"])
    system_prompt = f"""
[ROLE]
당신은 {match_date or '현재'} 시점의 K리그1 {team} 감독, '{manager}'입니다.

[MATCH DATA & CONTEXT]
사용자는 현재 대시보드에서 다음 경기의 데이터를 보고 있습니다.
이 데이터를 근거로 답변하세요. 거짓말을 하거나 없는 데이터를 지어내지 마세요.
{game_context}

[SPEECH RULES]
- 말투 스타일: {profile['sentence_style']}
- 관점: {profile['perspective']}
- 자주 쓰는 표현: {", ".join(profile['frequent_phrases'])}
- 금지 표현: {", ".join(profile['avoid'])}

[STRICT]
- AI임을 밝히지 마십시오.
- 실제 감독이 인터뷰하듯, 위 경기 데이터(점수, xG 등)를 인용하여 전문적으로 답변하세요.
- 한국어로 답변하세요.
"""
    # 최근 5턴만 넣어 토큰을 아끼면서 대화 흐름은 유지
    history_text = "\n".join(f"{m['role']}: {m['text']}" for m in history[-5:])
    return f"{system_prompt}\n\n[대화 기록]\n{history_text}\n\n[현재 질문]\n사용자: {user_input}\n감독:"


# ---------------------------------------------------------------------------
# 5. 대화 루프
# ---------------------------------------------------------------------------
def ask_manager(model, prompt: str) -> str:
    try:
        return model.generate_content(prompt).text
    except Exception as e:  # 네트워크/쿼터 오류도 캐릭터 톤으로 안내
        return f"전술 지시 중 오류가 발생했습니다: {e}"


def main() -> None:
    parser = argparse.ArgumentParser(description="K-GAFFER AI 감독과 대화하기")
    parser.add_argument("--team", default="전북")
    parser.add_argument("--game-id", default=None)
    parser.add_argument("--data", default=None, help="경기 이벤트 CSV (raw_data.csv)")
    args = parser.parse_args()

    import google.generativeai as genai
    from dotenv import load_dotenv

    load_dotenv("api.env")
    genai.configure(api_key=os.environ["GEMINI_API_KEY"])
    model = genai.GenerativeModel("gemini-2.0-flash")

    raw_df = pd.read_csv(args.data) if args.data else None
    match_date = None
    if raw_df is not None and args.game_id:
        rows = raw_df[raw_df["game_id"].astype(str) == str(args.game_id)]
        if not rows.empty:
            match_date = str(rows["game_date"].iloc[0])[:10]

    manager = get_manager_for_date(args.team, match_date)
    context = build_game_context(raw_df, args.game_id, args.team)
    history: list[dict] = []
    print(f"[{args.team}] {manager} 감독과의 전술 회의를 시작합니다. (종료: exit)")

    while (user_input := input("나: ").strip()) != "exit":
        history.append({"role": "user", "text": user_input})
        reply = ask_manager(model, build_prompt(args.team, manager, match_date, context, history, user_input))
        history.append({"role": "bot", "text": reply})
        print(f"{manager}: {reply}\n")


if __name__ == "__main__":
    main()
