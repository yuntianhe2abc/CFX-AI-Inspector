from __future__ import annotations

import traceback

from cfx_examiner.utils.llm_util import llm


def main() -> None:
    print("llm:", llm)
    print("model:", getattr(llm, "model_name", None))
    print("openai_api_base:", getattr(llm, "openai_api_base", None))

    try:
        resp = llm.invoke("hello, reply with one short sentence")
        print("\nStatus: OK")
        print("Response:")
        print(resp.content)

    except Exception as e:
        print("\nStatus: FAILED")
        print("Error type:", type(e).__name__)
        print("Error:", e)
        print("\nTraceback:")
        traceback.print_exc()


if __name__ == "__main__":
    main()
