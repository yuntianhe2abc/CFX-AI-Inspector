import requests
import yaml

DEFAULT_TIMEOUT = 20


class DocumentApi:
    def __init__(
        self,
        doc_config="./settings/document-api-config.yaml",
    ):
        self.config = self._load_config(doc_config)
        self.base_url = self.config["BASE_URL"]
        self.chatbot_id = self.config["CHATBOT_ID"]
        self.thread_id = self.config["THREAD_ID"]
        self.project_id = self.config["PROJECT_ID"]
        self.collection_id = self.config["COLLECTION_ID"]
        self.token = self._authenticate()

    def _load_config(self, doc_config):
        with open(doc_config, encoding="utf-8") as file:
            return yaml.safe_load(file)

    def _authenticate(self):
        response = requests.post(
            f"{self.base_url}/user/signin",
            json={
                "email": self.config["USERNAME"],
                "password": self.config["PASSWORD"],
            },
            timeout=DEFAULT_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()["tokens"]["access_token"]

    def _post_request(self, endpoint, data, stream=False):
        response = requests.post(
            f"{self.base_url}{endpoint}",
            json=data,
            headers={"Authorization": f"Bearer {self.token}"},
            stream=stream,
            timeout=DEFAULT_TIMEOUT,
        )
        response.raise_for_status()
        if stream:
            return response
        return response.json()

    def _get_request(self, endpoint, params=None, return_content=False):
        response = requests.get(
            f"{self.base_url}{endpoint}",
            headers={"Authorization": f"Bearer {self.token}"},
            params=params,
            timeout=DEFAULT_TIMEOUT,
        )
        response.raise_for_status()
        return response.content if return_content else response.json()

    def _delete_request(self, endpoint, data=None):
        response = requests.delete(
            f"{self.base_url}{endpoint}",
            headers={"Authorization": f"Bearer {self.token}"},
            json=data,
            timeout=DEFAULT_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()

    def custom_chat(
        self,
        user_query,
        standalone_query=None,
        collections=None,
        retrieved_documents=None,
        custom_prompt=None,
        stream=False,
    ):
        return self._post_request(
            "/thread/record/custom_chat",
            {
                "user_query": user_query,
                "standalone_query": standalone_query,
                "thread_id": self.thread_id,
                "collections": collections,
                "retrieved_documents": retrieved_documents,
                "custom_prompt": custom_prompt,
                "stream": stream,
            },
            stream=stream,
        )

    def retrieve(self, query, collections=None, fetchK=10):
        params = {
            "question": query,
            "chatbot_id": self.chatbot_id,
            "fetchK": fetchK,
            "collections": collections,
        }
        return self._get_request(f"/chatbot/retriever/{self.chatbot_id}", params=params)

    def upload_files(
        self,
        file_paths,
        collection_id=None,
        image_desc=True,
        private_vlm=False,
        do_ocr=True,
        force_full_page_ocr=False,
        image_desc_prompt=None,
        use_detailed_description=False,
        include_text_context=False,
    ):
        """
        Upload multiple files to the specified project.
        """
        import os

        collection_id = collection_id or self.collection_id
        endpoint = f"/file/uploadfiles/{self.project_id}"

        params = {
            "image_desc": str(image_desc).lower(),
            "private_vlm": str(private_vlm).lower(),
            "do_ocr": str(do_ocr).lower(),
            "force_full_page_ocr": str(force_full_page_ocr).lower(),
            "use_detailed_description": str(use_detailed_description).lower(),
            "include_text_context": str(include_text_context).lower(),
        }

        if collection_id:
            params["collection_id"] = str(collection_id)
        if image_desc_prompt:
            params["image_desc_prompt"] = image_desc_prompt

        files = []
        file_objs = []
        try:
            for file_path in file_paths:
                f = open(file_path, "rb")
                file_objs.append(f)
                files.append(("files", (os.path.basename(file_path), f)))

            response = requests.post(
                f"{self.base_url}{endpoint}",
                headers={"Authorization": f"Bearer {self.token}"},
                params=params,
                files=files,
                timeout=DEFAULT_TIMEOUT,
            )
            response.raise_for_status()
            return response.json()
        finally:
            for f in file_objs:
                f.close()
