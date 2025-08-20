# lotto7_checker.py  (회차 선택 지원판)
# -*- coding: utf-8 -*-

import argparse
import re
import sys
from dataclasses import dataclass
from typing import List, Optional, Tuple, Dict
import requests

try:
    from bs4 import BeautifulSoup  # pip install beautifulsoup4
except Exception:
    print(
        "BeautifulSoup4가 필요합니다. 설치: pip install beautifulsoup4", file=sys.stderr
    )
    raise

RKT_URL = "https://takarakuji.rakuten.co.jp/backnumber/loto7/"


@dataclass
class Loto7Result:
    draw_no: int  # 회차
    draw_date: str  # YYYY/MM/DD
    main_numbers: List[int]  # 본숫자 7개
    bonus_numbers: List[int]  # 보너스 2개
    prize_amounts: Dict[str, Optional[int]]  # '1等'..'6等' → 금액 또는 None


def _normalize_int_list(xs: List[int]) -> List[int]:
    return sorted(set(xs))


def _find_blocks(text: str) -> List[Tuple[int, int]]:
    """
    전체 텍스트에서 각 회차 블록의 시작/끝 인덱스를 반환.
    블록 시작은 '回号 第' 문자열의 등장 위치.
    끝은 다음 '回号 第' 등장 직전까지.
    """
    starts = [m.start() for m in re.finditer(r"回号\s*第", text)]
    blocks = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(text)
        blocks.append((s, e))
    return blocks


def _parse_block(block: str) -> Loto7Result:
    # 회차
    m_draw = re.search(r"回号\s*第\s*(\d+)\s*回", block)
    if not m_draw:
        raise ValueError("회차(回号) 캡처 실패")
    draw_no = int(m_draw.group(1))

    # 추첨일
    m_date = re.search(r"抽せん日\s*([0-9]{4}/[0-9]{2}/[0-9]{2})", block)
    if not m_date:
        raise ValueError(f"[{draw_no}] 추첨일(抽せん日) 캡처 실패")
    draw_date = m_date.group(1)

    # 본숫자: 정확히 7개 정수
    m_main = re.search(r"本数字\s*((?:\d+\s+){6}\d+)", block)
    if not m_main:
        raise ValueError(f"[{draw_no}] 본숫자(本数字) 캡처 실패")
    main_numbers = _normalize_int_list([int(s) for s in m_main.group(1).split()])
    if len(main_numbers) != 7:
        raise ValueError(f"[{draw_no}] 본숫자 개수가 7이 아님: {main_numbers}")

    # 보너스: 괄호형/공백형 모두 허용
    m_bonus = re.search(
        r"ボーナス数字\s*(?:\((\d+)\)\s*\((\d+)\)|(\d+)\s+(\d+))", block
    )
    if not m_bonus:
        raise ValueError(f"[{draw_no}] 보너스(ボーナス数字) 캡처 실패")
    b1 = m_bonus.group(1) or m_bonus.group(3)
    b2 = m_bonus.group(2) or m_bonus.group(4)
    bonus_numbers = _normalize_int_list([int(b1), int(b2)])

    # 등수별 금액(있으면 파싱)
    prize_amounts: Dict[str, Optional[int]] = {f"{i}等": None for i in range(1, 7)}
    for grade in range(1, 7):
        pat = rf"{grade}等\s+(?:(\d+)口\s+([\d,]+)円|該当なし\s+該当なし)"
        m = re.search(pat, block)
        if m and m.group(1) and m.group(2):
            prize_amounts[f"{grade}等"] = int(m.group(2).replace(",", ""))

    return Loto7Result(
        draw_no=draw_no,
        draw_date=draw_date,
        main_numbers=main_numbers,
        bonus_numbers=bonus_numbers,
        prize_amounts=prize_amounts,
    )


def parse_rakuten(html: str, draw_no: Optional[int] = None) -> Loto7Result:
    """
    draw_no가 None이면 최신(첫 블록),
    지정되면 해당 회차 블록을 찾아 파싱.
    """
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text("\n", strip=True)

    blocks = _find_blocks(text)
    if not blocks:
        raise ValueError("라쿠텐 페이지에서 회차 블록을 찾지 못했습니다.")

    if draw_no is None:
        s, e = blocks[0]
        return _parse_block(text[s:e])
    else:
        # 해당 회차가 포함된 블록을 탐색
        for s, e in blocks:
            sub = text[s:e]
            m = re.search(r"回号\s*第\s*(\d+)\s*回", sub)
            if m and int(m.group(1)) == draw_no:
                return _parse_block(sub)
        raise ValueError(f"요청한 회차({draw_no}) 블록을 찾지 못했습니다.")


def fetch_rakuten(draw_no: Optional[int] = None, timeout: float = 10.0) -> Loto7Result:
    resp = requests.get(RKT_URL, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
    resp.raise_for_status()
    return parse_rakuten(resp.text, draw_no=draw_no)


def parse_ticket_line(line: str) -> List[int]:
    # 공백/콤마/탭 (필요시 -,| 허용하려면 정규식 확장)
    parts = re.split(r"[,\s]+", line.strip())
    nums = [int(p) for p in parts if p]
    uniq_sorted = _normalize_int_list(nums)
    if len(nums) != 7:
        raise ValueError(f"숫자 7개를 입력해야 합니다. 입력: {line.strip()}")
    if len(uniq_sorted) != 7:
        raise ValueError(f"중복 없는 7개여야 합니다. 입력: {line.strip()}")
    if not all(1 <= x <= 37 for x in uniq_sorted):
        raise ValueError(f"모든 숫자는 1~37 범위여야 합니다. 입력: {line.strip()}")
    return uniq_sorted


def judge_loto7(ticket: List[int], result: Loto7Result) -> Tuple[str, int, int]:
    s_ticket = set(ticket)
    s_main = set(result.main_numbers)
    s_bonus = set(result.bonus_numbers)

    match_main = len(s_ticket & s_main)
    match_bonus = len(s_ticket & s_bonus)

    grade = "낙첨"
    if match_main == 7:
        grade = "1등"
    elif match_main == 6 and match_bonus >= 1:
        grade = "2등"
    elif match_main == 6:
        grade = "3등"
    elif match_main == 5:
        grade = "4등"
    elif match_main == 4:
        grade = "5등"
    elif match_main == 3 and match_bonus >= 1:
        grade = "6등"
    return grade, match_main, match_bonus


def format_ticket(nums: List[int]) -> str:
    return " ".join(f"{n:02d}" for n in nums)


def list_recent_draws(html: str, limit: int = 10) -> List[int]:
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text("\n", strip=True)
    draws = [int(m.group(1)) for m in re.finditer(r"回号\s*第\s*(\d+)\s*回", text)]
    # 페이지 상단이 최신 → 중복 제거 후 상위 limit
    seen, out = set(), []
    for d in draws:
        if d not in seen:
            out.append(d)
            seen.add(d)
        if len(out) >= limit:
            break
    return out


def main():
    ap = argparse.ArgumentParser(description="일본 로또7 당첨 확인기 (회차 선택 지원)")
    ap.add_argument(
        "--tickets",
        nargs="+",
        help='티켓 번호 7개씩 공백/콤마로 입력. 예) --tickets "1 6 18 19 35 36 37" "3,7,11,22,28,30,35"',
    )
    ap.add_argument("--file", help="티켓 파일 경로(줄당 7개 숫자, 공백/콤마 구분)")
    ap.add_argument(
        "--no-amount",
        dest="no_amount",
        action="store_true",
        help="등수만 출력하고 금액은 생략",
    )
    ap.add_argument(
        "--draw",
        type=int,
        default=None,
        help="확인할 회차 번호(예: 639). 미지정 시 최신 회차",
    )
    ap.add_argument(
        "--list",
        action="store_true",
        help="페이지에 노출되는 최근 회차 번호들을 출력 후 종료",
    )
    args = ap.parse_args()

    # 티켓 수집
    tickets: List[List[int]] = []
    if args.tickets:
        for t in args.tickets:
            tickets.append(parse_ticket_line(t))
    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    tickets.append(parse_ticket_line(line))
    if not tickets and not args.list:
        print(
            "티켓이 없습니다. --tickets 또는 --file 옵션을 사용하세요. (혹은 --list)",
            file=sys.stderr,
        )

    # 라쿠텐 페이지 가져오기(공통)
    try:
        resp = requests.get(
            RKT_URL, timeout=10.0, headers={"User-Agent": "Mozilla/5.0"}
        )
        resp.raise_for_status()
    except Exception as e:
        print(f"[오류] 페이지 조회 실패: {e}", file=sys.stderr)
        if args.list:
            sys.exit(1)
        # 수동 모드
        print(
            "→ 수동 모드로 전환합니다. 본숫자 7개와 보너스 2개를 직접 입력하세요.",
            file=sys.stderr,
        )
        print("예) 본숫자: 5 9 12 15 30 31 34  |  보너스: 13 29", file=sys.stderr)
        try:
            main_line = input("본숫자 7개: ").strip()
            bonus_line = input("보너스 2개: ").strip()
            main_numbers = _normalize_int_list(
                [int(x) for x in re.split(r"[,\s]+", main_line) if x]
            )
            bonus_numbers = _normalize_int_list(
                [int(x) for x in re.split(r"[,\s]+", bonus_line) if x]
            )
            if len(main_numbers) != 7 or len(bonus_numbers) != 2:
                raise ValueError("본숫자 7개, 보너스 2개가 필요합니다.")
            result = Loto7Result(
                draw_no=-1,
                draw_date="(수동입력)",
                main_numbers=main_numbers,
                bonus_numbers=bonus_numbers,
                prize_amounts={f"{i}等": None for i in range(1, 7)},
            )
        except Exception as e2:
            print(f"[종료] 수동 입력 실패: {e2}", file=sys.stderr)
            sys.exit(1)
    else:
        if args.list:
            # 최근 회차 몇 개 보여주고 종료
            draws = list_recent_draws(resp.text, limit=15)
            print("페이지에 표시된 최근 회차(최신→):")
            print(", ".join(map(str, draws)))
            sys.exit(0)
        # 정상 파싱 (최신/특정 회차)
        try:
            result = parse_rakuten(resp.text, draw_no=args.draw)
        except Exception as e:
            print(f"[오류] 회차 파싱 실패: {e}", file=sys.stderr)
            print(
                "→ 수동 모드로 전환합니다. 본숫자 7개와 보너스 2개를 직접 입력하세요.",
                file=sys.stderr,
            )
            print("예) 본숫자: 5 9 12 15 30 31 34  |  보너스: 13 29", file=sys.stderr)
            try:
                main_line = input("본숫자 7개: ").strip()
                bonus_line = input("보너스 2개: ").strip()
                main_numbers = _normalize_int_list(
                    [int(x) for x in re.split(r"[,\s]+", main_line) if x]
                )
                bonus_numbers = _normalize_int_list(
                    [int(x) for x in re.split(r"[,\s]+", bonus_line) if x]
                )
                if len(main_numbers) != 7 or len(bonus_numbers) != 2:
                    raise ValueError("본숫자 7개, 보너스 2개가 필요합니다.")
                result = Loto7Result(
                    draw_no=args.draw or -1,
                    draw_date="(수동입력)",
                    main_numbers=main_numbers,
                    bonus_numbers=bonus_numbers,
                    prize_amounts={f"{i}等": None for i in range(1, 7)},
                )
            except Exception as e2:
                print(f"[종료] 수동 입력 실패: {e2}", file=sys.stderr)
                sys.exit(1)

    # 출력
    print("=" * 68)
    print(f"로또7 회차: 제 {result.draw_no} 회 | 추첨일: {result.draw_date}")
    print(
        f"본숫자: {format_ticket(result.main_numbers)}  |  보너스: {format_ticket(result.bonus_numbers)}"
    )
    print("=" * 68)

    if tickets:
        total_win = 0
        any_win = False
        for idx, t in enumerate(tickets, start=1):
            grade, m_main, m_bonus = judge_loto7(t, result)
            amount_str = ""
            if not args.no_amount and grade.endswith("등"):
                jp_grade = grade.replace("등", "等")
                yen = (
                    result.prize_amounts.get(jp_grade) if result.prize_amounts else None
                )
                if yen:
                    amount_str = f" | 예상 당첨금: ¥{yen:,}"
            print(
                f"[티켓 {idx:02d}] {format_ticket(t)}  →  {grade} (본숫자 {m_main}개, 보너스 {m_bonus}개 일치){amount_str}"
            )
            if grade.endswith("등"):
                any_win = True
                jp_grade = grade.replace("등", "等")
                yen = (
                    result.prize_amounts.get(jp_grade) if result.prize_amounts else None
                )
                if yen:
                    total_win += yen

        print("-" * 68)
        if any_win:
            if total_win > 0:
                print(
                    f"합산 예상 당첨금: ¥{total_win:,}  (※ 실제 수령액은 회차별 공식 고시금액 기준)"
                )
            else:
                print(
                    "당첨: 있음 (금액 정보는 소스 페이지에 따라 제공되지 않을 수 있음)"
                )
        else:
            print("모든 티켓이 낙첨입니다.")

    print("\n※ 최종 확인은 반드시 미즈호은행 공식 고시 결과로 확인하세요.")
    print("   (페이지 구조 변경 시 오동작할 수 있습니다.)")


if __name__ == "__main__":
    main()
