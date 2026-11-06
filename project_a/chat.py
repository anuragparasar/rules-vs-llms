"""Interactive CLI:  python -m project_a.chat [--fy 2024-25] [--llm-explain]"""
import argparse
import uuid

from .parser.graph import TaxAssistant


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fy", default="2024-25")
    ap.add_argument("--llm-explain", action="store_true")
    a = ap.parse_args()
    bot = TaxAssistant(fy=a.fy, llm_explain=a.llm_explain)
    tid = str(uuid.uuid4())
    out = bot.start(tid, input("Describe your salary and deductions:\n> "))
    while out["status"] == "need_info":
        for q in out["questions"]:
            print("?", q)
        out = bot.answer(tid, input("> "))
    print(out["reply"])


if __name__ == "__main__":
    main()
