import argparse
import json
import time
from loguru import logger
from cfx_examiner.check_rag.doc_api import DocumentApi

_API_CACHE: dict[str, DocumentApi] = {}


def test_upload(api, test_filepath):
    logger.info("\n" + "=" * 50)
    logger.info("🚀 Testing `upload_files` API...")

    try:
        upload_response = api.upload_files(
            file_paths=test_filepath, image_desc=True, do_ocr=False
        )
        logger.info("✅ Upload Files Response:")
        logger.info(json.dumps(upload_response, indent=2, ensure_ascii=False))
    except Exception as e:
        logger.error("❌ Upload Files failed:", e)

    time.sleep(5)


# def test_retrieve(api, query_text, fetchK=6):
#     print("\n" + "=" * 50)
#     print("🚀 Testing `retrieve` API...")
#     retrieved_docs = []

#     try:
#         retrieve_response = api.retrieve(query=query_text, fetchK=fetchK)
#         print("✅ Retrieve done")
#         rerank_content = retrieve_response.get("rerank", [])
#         retrieved_docs.extend(rerank_content)
#         for i in range(len(retrieved_docs)):
#             print(retrieved_docs[i]["metadata"]["source"].split("/").pop())
#         # print(retrieved_docs)
#     except Exception as e:
#         print("❌ Retrieve failed:", e)

#     return retrieved_docs


def retrieve(api, query_text, fetchK=6):
    retrieved_docs = []

    last_error = None
    for attempt in range(3):
        try:
            retrieve_response = api.retrieve(
                query=query_text,
                collections=[api.collection_id],
                fetchK=fetchK,
            )
            rerank_content = retrieve_response.get("rerank", [])
            retrieved_docs.extend(rerank_content)
            return retrieved_docs
        except Exception as e:
            last_error = e
            logger.warning(
                "❌ Retrieve attempt {}/3 failed for query={!r}: {}",
                attempt + 1,
                query_text,
                repr(e),
            )
            if attempt < 2:
                time.sleep(1.0 * (attempt + 1))

    logger.exception("❌ Retrieve failed after retries for query={!r}", query_text)

    return retrieved_docs


def to_rag_docs(retrieved_docs):
    docs = []

    for i, r in enumerate(retrieved_docs):
        metadata = r.get("metadata", {})
        content = r.get("page_content", "")

        docs.append(
            {
                "id": str(r.get("id") or i),
                "score": float(metadata.get("score", 0.0)),
                "source": metadata.get("source", ""),
                "content": content[:4000],
                # Retain raw result metadata for traceability.
                "payload": {
                    "pages": metadata.get("pages", []),
                    "headers": metadata.get("headers", []),
                    "collection": metadata.get("collection_name", ""),
                    "file_language": metadata.get("file_language", ""),
                },
            }
        )

    return docs


def test_chat(api, query_text, retrieved_docs=None):
    logger.info("\n" + "=" * 50)
    logger.info("🚀 Testing `custom_chat` API...")

    try:
        custom_chat_response = api.custom_chat(
            user_query=query_text,
            standalone_query=query_text,
            retrieved_documents=retrieved_docs,
            custom_prompt=None,
            stream=False,
        )
        logger.info("✅ Custom Chat Response:")
        answer_text = custom_chat_response["answer"]
        logger.info(answer_text)
        return answer_text
    except Exception as e:
        logger.error("❌ Custom Chat failed:", e)


import os


def get_all_files(folder_path):
    files = []
    for root, _, filenames in os.walk(folder_path):
        for f in filenames:
            files.append(os.path.join(root, f))
    return files


def _build_source_page_id(source: str, page: str) -> str:
    normalized_source = source or "unknown_source"
    normalized_page = page or "unknown"
    return f"{normalized_source}::page={normalized_page}"


def _normalize_pages(meta: dict) -> str:
    pages = meta.get("pages", [])

    if isinstance(pages, list):
        normalized_pages = [str(page).strip() for page in pages if str(page).strip()]
        if normalized_pages:
            return ",".join(normalized_pages)

    return "unknown"


def normalize_docs(fetched_docs):
    docs = []
    if not fetched_docs:
        # logger.info("normalize_docs received 0 docs")
        return docs

    # first_meta = fetched_docs[0].get("metadata", {})
    # logger.info(
    #     "normalize_docs first metadata:\n{}",
    #     json.dumps(first_meta, ensure_ascii=False, indent=2),
    # )

    for i, r in enumerate(fetched_docs):
        meta = r.get("metadata", {})
        source = meta.get("source", "")
        page = _normalize_pages(meta)
        chunk_id = _build_source_page_id(source=source, page=page)
        page_content = (r.get("page_content", "") or "")[:4000]
        locator = f"[source={source or 'unknown_source'} | page={page}]"

        # logger.info(
        #     "normalize_docs doc[{}]: id='{}', source='{}', page='{}'",
        #     i,
        #     chunk_id,
        #     source,
        #     page,
        # )

        docs.append(
            {
                "id": chunk_id,
                "score": float(meta.get("score", 0)),
                "source": source,
                "page": page,
                "content": f"{locator}\n{page_content}" if page_content else locator,
                "payload": meta,
            }
        )

    return docs


def retrieve_cfx_docs(query, fetchK=12):
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    CONFIG_PATH = os.getenv("CFX_DOCUMENT_CONFIG") or os.path.join(
        BASE_DIR, "document-api-config-cfx.yaml"
    )

    # logger.info(f"CONFIG_PATH: {CONFIG_PATH}")

    if not os.path.exists(CONFIG_PATH):
        logger.error(f"❌ Config file not found: {CONFIG_PATH}")
        raise FileNotFoundError(f"Config file not found: {CONFIG_PATH}")

    try:
        api = _API_CACHE.get(CONFIG_PATH)
        if api is None:
            api = DocumentApi(CONFIG_PATH)
            _API_CACHE[CONFIG_PATH] = api
        fetched_docs = retrieve(api, query, fetchK)
        normalized_docs = normalize_docs(fetched_docs=fetched_docs)
        # print(
        #     f"CHECK normalized | input_chunks={len(fetched_docs)} | normalized_chunks={len(normalized_docs)}",
        #     flush=True,
        # )
        return normalized_docs
    except Exception as e:
        _API_CACHE.pop(CONFIG_PATH, None)
        logger.error(f"❌ retrieve_CFX_docs failed: {e}")
        raise


def main():
    # Example parameters for manual retrieval.
    CONFIG_PATH = os.getenv("CFX_DOCUMENT_CONFIG", "./document-api-config.yaml")
    FOLDER_PATH = "./files"
    QUERY = "WorkStarted TransactionID"
    FETCH_K = 6
    MODE = "retrieve"  # upload / retrieve / chat / retrieve_and_chat

    try:
        api = DocumentApi(CONFIG_PATH)
    except Exception as e:
        logger.info(f"Document client initialization failed: {e}")
        return

    file_list = get_all_files(FOLDER_PATH)

    logger.info("📂 files to upload:")
    for f in file_list:
        logger.info(f)

    if MODE == "upload":
        test_upload(api, file_list)

    elif MODE == "retrieve":
        retrieve(api, QUERY, FETCH_K)

    elif MODE == "chat":
        test_chat(api, QUERY)

    elif MODE == "retrieve_and_chat":
        retrieved_docs = retrieve(api, QUERY, FETCH_K)
        test_chat(api, QUERY, retrieved_docs)


# if __name__ == "__main__":
#     main()
