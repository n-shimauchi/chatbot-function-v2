// ===== Azure Functions SDK =====
const { app } = require('@azure/functions');

// ===== HTTP通信用 =====
const axios = require("axios");

// ===== SQL接続用 =====
const sql = require('mssql');


//
// ==========================================
// ✅ ① Chat API（RAG処理：検索＋AI回答）
// ==========================================
//
app.http('chat', {
  methods: ['POST'],
  authLevel: 'anonymous',
  handler: async (request, context) => {

    try {
      // ===== ① リクエスト受信 =====
      const raw = await request.text();
      const body = JSON.parse(raw);

      const message = body.message;

      // ✅ ★ ログ：入力
      context.log("[INPUT]", message);
      context.log("[TIME]", new Date().toISOString());

      // ===== ② AI Search =====
      const searchUrl =
        `${process.env.AZURE_SEARCH_ENDPOINT}/indexes/${process.env.AZURE_SEARCH_INDEX}/docs/search?api-version=2021-04-30-Preview`;

      const searchResponse = await axios.post(
        searchUrl,
        {
          search: message,
          top: 5,
          filter: "isDeleted ne true"
        },
        {
          headers: {
            "Content-Type": "application/json",
            "api-key": process.env.AZURE_SEARCH_KEY
          }
        }
      );

      const docs = searchResponse.data.value || [];

      // ===== ③ コンテキスト作成 =====
      const contextText = docs.map(d =>
        `【${d.title}】\n${d.content}`
      ).join("\n\n");

      // ===== ④ OpenAI =====
      const openaiUrl =
        `${process.env.AZURE_OPENAI_ENDPOINT}/openai/deployments/${process.env.AZURE_OPENAI_DEPLOYMENT}/chat/completions?api-version=2024-02-15-preview`;

      const openaiResponse = await axios.post(
        openaiUrl,
        {
          messages: [
            {
              role: "system",
              content: "あなたは社内ナレッジを回答するアシスタントです。"
            },
            {
              role: "user",
              content: `
以下の情報を元に回答してください：

${contextText}

質問：${message}
`
            }
          ],
          temperature: 0.2
        },
        {
          headers: {
            "Content-Type": "application/json",
            "api-key": process.env.AZURE_OPENAI_KEY
          }
        }
      );

      const answer =
        openaiResponse.data?.choices?.[0]?.message?.content || "回答なし";

      // ✅ ★ ログ：出力
      context.log("[OUTPUT]", answer);

      // ===== ⑤ レスポンス =====
      return {
        status: 200,
        headers: {
          "Content-Type": "application/json; charset=utf-8"
        },
        jsonBody: {
          answer: answer,
          sources: docs.map(d => ({
            title: d.title,
            link: d.link
          })),
          searchResults: docs.map(d => ({
            docId: d.id,
            score: d["@search.score"]
          }))
        }
      };

    } catch (err) {
      // ✅ ★ エラーログ
      context.log.error("[ERROR]", err);

      return {
        status: 200,
        jsonBody: {
          answer: "エラーが発生しました"
        }
      };
    }
  }
});


//
// ==========================================
// ✅ ② Feedback API（ユーザー評価保存）
// ==========================================
//
app.http('feedback', {
  methods: ['POST'],
  authLevel: 'anonymous',
  handler: async (request, context) => {

    try {
      const raw = await request.text();
      const body = JSON.parse(raw);

      const {
        question,
        answer,
        rating,
        comment,
        userId
      } = body;

      // ✅ ★ ログ：フィードバック
      context.log("[FEEDBACK]", {
        question,
        rating,
        comment,
        userId
      });

      const config = {
        user: process.env.SQL_USER,
        password: process.env.SQL_PASSWORD,
        server: process.env.SQL_SERVER,
        database: process.env.SQL_DATABASE,
        options: {
          encrypt: true
        }
      };

      // 接続（多重防止）
      if (!sql.connected) {
        await sql.connect(config);
      }

      await sql.query`
        INSERT INTO chatbot_feedback
        (question, answer, rating, comment, user_id)
        VALUES (
          ${question},
          ${answer},
          ${rating},
          ${comment},
          ${userId}
        )
      `;

      return {
        status: 200,
        jsonBody: {
          status: "saved"
        }
      };

    } catch (err) {
      context.log.error("[ERROR_FEEDBACK]", err);

      return {
        status: 500,
        jsonBody: {
          error: "save error"
        }
      };
    }
  }
});