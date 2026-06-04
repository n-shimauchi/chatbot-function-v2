import logging
import json
import time
import azure.functions as func

def main(req: func.HttpRequest) -> func.HttpResponse:

    start_time = time.time()
    logging.info("=== Chat API START ===")

    try:
        # -----------------------------
        # ① リクエスト取得
        # -----------------------------
        body = req.get_json()

        question = body.get("question", "")
        userId = body.get("userId", "unknown")

        logging.info(f"[USER] {userId}")
        logging.info(f"[INPUT] question: {question}")

        if not question:
            logging.warning("[WARN] question is empty")
            return func.HttpResponse(
                json.dumps({"error": "question is required"}),
                status_code=400,
                mimetype="application/json"
            )

        # -----------------------------
        # ② 処理（仮）
        # -----------------------------
        logging.info("[PROCESS] calling OpenAI...")

        # 仮回答（ここに後でOpenAI処理入れる）
        answer = f"仮回答：{question}"

        logging.info("[PROCESS] OpenAI success")

        # -----------------------------
        # ③ 出力ログ（重要）
        # -----------------------------
        logging.info(f"[OUTPUT] answer_length: {len(answer)}")

        # -----------------------------
        # ④ レスポンス
        # -----------------------------
        response_body = {
            "answer": answer,
            "sources": [],
            "searchResults": []
        }

        elapsed = time.time() - start_time
        logging.info(f"[TIME] {elapsed:.3f} sec")
        logging.info("=== Chat API END SUCCESS ===")

        return func.HttpResponse(
            json.dumps(response_body, ensure_ascii=False),
            status_code=200,
            mimetype="application/json"
        )

    except Exception as e:
        # -----------------------------
        # エラー処理（超重要）
        # -----------------------------
        logging.exception("=== Chat API ERROR ===")

        return func.HttpResponse(
            json.dumps({
                "status": "error",
                "message": "Internal Server Error"
            }),
            status_code=500,
            mimetype="application/json"
        )