"""CLI 對話迴圈。用法：python main.py"""
import os
import sys

from dotenv import load_dotenv

from src import db

EXIT_WORDS = {"exit", "quit", "離開", "結束"}


def main() -> int:
    """CLI 進入點：檢查 API key 與資料庫，然後進入對話迴圈；回傳結束代碼。"""
    load_dotenv()
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("找不到 ANTHROPIC_API_KEY。請複製 .env.example 為 .env 並填入金鑰。")
        return 1

    import psycopg

    try:
        problem = db.startup_problem()
    except RuntimeError as exc:
        problem = str(exc)
    except psycopg.OperationalError:
        print("無法連線到資料庫。請先在專案根目錄執行 docker compose up -d，並確認 .env 的 DATABASE_URL。")
        return 1
    if problem:
        print(problem)
        return 1

    import anthropic

    from src.agent import ChatAgent

    conn = db.get_connection()
    agent = ChatAgent(conn)
    print("您好，這裡是信用卡客服助理。輸入 exit 可離開。\n")
    try:
        while True:
            try:
                user_text = input("你：").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not user_text:
                continue
            if user_text.lower() in EXIT_WORDS:
                break
            try:
                print(f"\n客服：{agent.run_turn(user_text)}\n")
            except anthropic.APIError as exc:
                print(f"\n客服：系統暫時無法回應（{type(exc).__name__}），請稍後再試。\n")
    finally:
        agent.close()
        conn.close()
    print("感謝您的來電，再見。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
