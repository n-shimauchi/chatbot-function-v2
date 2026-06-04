import warnings
warnings.filterwarnings("ignore")

import logging
logging.getLogger("pypdf").setLevel(logging.CRITICAL)
logging.getLogger("pdfminer").setLevel(logging.CRITICAL)

import requests
import csv
from io import StringIO, BytesIO
import pandas as pd
from pypdf import PdfReader
from docx import Document
from pptx import Presentation
import zipfile
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from dotenv import load_dotenv
load_dotenv()

# ================================
# ✅ 設定
# ================================

tenant_id = "c7723c5b-9c2d-4e94-b989-63f25af62929"
client_id = "20220580-6299-44b4-ada6-bbd7f26b1493"
client_secret = os.getenv("CLIENT_SECRET")

site_id = "hatsuho01.sharepoint.com,d99d41e6-c53c-44cb-a3d0-249fd6080c4e,e8dc368f-a557-4864-ad0e-9b2054c36b72"
drive_id = "b!5kGd2TzFy0Sj0CSf1ggMTo823OhXpWRIrQ6bIFTDa3I2FzkOBjEeRJVG3I4vEsit"

search_url = "https://chatbot-ai-search2.search.windows.net/indexes/chatbot-index/docs/index?api-version=2021-04-30-Preview"
search_key = os.getenv("SEARCH_KEY")

GRAPH = "https://graph.microsoft.com/v1.0"

USE_ATTACHMENT = True

start_time = time.time()

# ================================
# ✅ トークン取得
# ================================

token_url = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"

token_res = requests.post(token_url, data={
    "grant_type": "client_credentials",
    "client_id": client_id,
    "client_secret": client_secret,
    "scope": "https://graph.microsoft.com/.default"
})

access_token = token_res.json()["access_token"]

headers = {
    "Authorization": f"Bearer {access_token}"
}

print("✅ トークンOK")

# ================================
# ✅ CSV取得
# ================================

def get_csv(path):
    url = f"{GRAPH}/sites/{site_id}/drives/{drive_id}/root:/{path}:/content"
    return requests.get(url, headers=headers).text

info_rows = list(csv.DictReader(StringIO(get_csv("1.moto/01_info.csv"))))
file_rows = list(csv.DictReader(StringIO(get_csv("1.moto/01_infoFile.csv"))))

print(f"✅ 1.info記事件数: {len(info_rows)}")
print(f"✅ 1.info添付ファイル件数: {len(file_rows)}")

# ================================
# ✅ chunk分割
# ================================

def split_text(text, size=800):
    return [text[i:i+size] for i in range(0, len(text), size)]

# ================================
# ✅ 添付ファイルダウンロード
# ================================
def download_file(original_link, source_type):

    if source_type not in ["info", "library"]:
        return None

    if source_type == "info":
        path = original_link.replace(
            "collaboration/hatsuho/information",
            "1.moto/info"
        )
    else:
        path = original_link.replace(
            "collaboration/hatsuho/library",
            "1.moto/library"
        )

    path = re.sub(r"dir_\d+/", "", path)

    url = f"{GRAPH}/sites/{site_id}/drives/{drive_id}/root:/{path}:/content"

    for _ in range(3):
        try:
            res = requests.get(url, headers=headers, timeout=30)
            if res.status_code == 200:
                return res.content
        except:
            continue

    return None

# ================================
# ✅ 添付ファイルからテキスト抽出
# ================================

def extract_text(file_bytes, file_name):

    name = file_name.lower()

    try:
        if name.endswith(".xlsx"):
            return pd.read_excel(BytesIO(file_bytes), engine="openpyxl").to_string()

        elif name.endswith(".xls"):
            return pd.read_excel(BytesIO(file_bytes), engine="xlrd").to_string()

        elif name.endswith(".pdf"):
            reader = PdfReader(BytesIO(file_bytes))
            return "\n".join([p.extract_text() or "" for p in reader.pages])

        elif name.endswith(".docx"):
            doc = Document(BytesIO(file_bytes))
            return "\n".join([p.text for p in doc.paragraphs])

        elif name.endswith(".pptx"):
            prs = Presentation(BytesIO(file_bytes))
            return "\n".join([
                shape.text for slide in prs.slides
                for shape in slide.shapes if hasattr(shape, "text")
            ])

        elif name.endswith(".txt"):
            try:
                return file_bytes.decode("utf-8")
            except:
                return file_bytes.decode("shift_jis", errors="ignore")

        elif name.endswith(".zip"):
            text = ""
            with zipfile.ZipFile(BytesIO(file_bytes)) as z:
                for fname in z.namelist():
                    if fname.endswith("/"):
                        continue
                    inner = extract_text(z.read(fname), fname)
                    if inner:
                        text += f"\n[ZIP:{fname}]\n{inner}"
            return text

        return ""

    except:
        return ""

# ================================
# ✅ 添付ファイルダウンロード＋テキスト抽出＋chunk分割 並列処理
# ================================
def process_attachment(article_id, f, idx, full_link):

    file_name = f.get("title", "")
    original_link = f.get("originalLink", "")
    source_type = f.get("sourceType", "")

    # 添付ファイルダウンロード
    file_bytes = download_file(original_link, source_type)
    if not file_bytes:
        return []

    # 添付ファイルからテキスト抽出
    text = extract_text(file_bytes, file_name)

    if not text or not text.strip():
        return []

    # chunk分割
    chunks = split_text(text)

    result = []

    for j, chunk in enumerate(chunks):
        result.append({
            "@search.action": "upload",
            "id": f"{article_id}_file_{idx}_{j}",
            "sourceType": "info",
            "accessScope": "ALL",
            "allowedPublicGroups": [],
            "allowedPositions": [],
            "allowedOrgGroups":: [],
            "createdDate": None,
            "lastModified" None,
            "originalLink": full_link,
            "changeType": None,    
            "title": file_name,
            "content": chunk,
            "isDeleted": False,
            "embeddingText": text                 
        })

    return result

# ================================
# ✅ docs(JSON)作成
# ================================
docs = []
attachment_count = 0
attachment_time_start = time.time()

for row in info_rows:

    article_id = row["id"]
    article_text = row.get("content", "")

    full_link = f"http://192.168.1.212/imart/collaboration/information/user/article/show/{article_id}?imui-theme-builder-module=headwithcontainer"

    # info記事 chunk分割
    for i, chunk in enumerate(split_text(article_text)):
        docs.append({
            "@search.action": "upload",
            "id": f"{article_id}_{i}",
            "sourceType": row.get("sourceType", "" ),
            "accessScope": row.get("accessScope", "" ),
            "allowedPublicGroups": row.get("allowedPublicGroups", "" ),
            "allowedPositions": row.get("allowedPositions", "" ),
            "allowedOrgGroups": row.get("allowedOrgGroups", "" ),
            "createdDate": row.get("createdDate"),
            "lastModified": row.get("lastModified"),
            "originalLink": full_link,
            "changeType": None,    
            "title": row.get("title", ""),
            "content": chunk,
            "isDeleted": False,
            "embeddingText": article_text
        })

    # 添付ファイル処理（並列）
    if USE_ATTACHMENT:

        attachments = [f for f in file_rows if f["id"] == article_id]
        attachment_count += len(attachments)

        # 並列実行
        with ThreadPoolExecutor(max_workers=10) as executor:

            futures = [
                # 添付ファイルダウンロード＋テキスト抽出＋chunk分割 並列処理
                executor.submit(process_attachment, article_id, f, idx, full_link)
                for idx, f in enumerate(attachments)
            ]

            for future in as_completed(futures):
                try:
                    docs.extend(future.result())
                except Exception as e:
                    print("⚠ 添付エラー:", e)

attachment_time = time.time() - attachment_time_start

print(f"✅ 1.docs(JSON)作成件数: {len(docs)}")
print(f"✅ 1.添付紐付け件数: {attachment_count}")
print(f"　  1.平均添付数: {attachment_count / len(info_rows):.2f}")

# ================================
# ✅ AI Search登録
# ================================
headers_search = {
    "Content-Type": "application/json",
    "api-key": search_key
}

batch_size = 200
total_success = 0
total_fail = 0

for i in range(0, len(docs), batch_size):
    batch = docs[i:i+batch_size]

    res = requests.post(
        search_url,
        json={"value": batch},
        headers=headers_search
    )

    print(f"batch {i} status:", res.status_code)

    if res.status_code != 200:
        print("❌ request error:", res.text[:500])
        total_fail += len(batch)
        continue

    result = res.json()

    success = sum(1 for r in result.get("value", []) if r.get("status"))
    fail = len(result.get("value", [])) - success

    total_success += success
    total_fail += fail

print(f"✅ 1.AI Search登録成功: {total_success}")
print(f"❌ AI Search登録失敗: {total_fail}")

# ================================
# ✅ 時間
# ================================

print(f"⏱️ 1.info添付取得時間: {attachment_time:.2f} 秒")
print(f"✅ 全体処理時間: {time.time() - start_time:.2f} 秒")