# /// script
# requires-python = ">=3.12"
# dependencies = ["fastapi", "uvicorn", "dotenv", "requests", "pydantic"]
# ///

from fastapi import FastAPI
from fastapi import BackgroundTasks
from pydantic import BaseModel
from dotenv import load_dotenv
import os
import requests
import base64
import json
import time
import random

load_dotenv()

app = FastAPI()

GITHUB_TOKEN = os.getenv("github_token")
GITHUB_USER = os.getenv("github_user")
SECRET_KEY = os.getenv("secret_key")
AIPIPE_API_KEY = os.getenv("aipipe_api_key")


### ---------- UTILITIES ---------- ###
def model_to_dict(model):
    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.dict()



def validate_request(secret: str):
    return secret == SECRET_KEY


def create_githubrepo(repo_name: str):
    url = "https://api.github.com/user/repos"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }
    payload = {"name": repo_name, "private": False, "auto_init":  True}
    response = requests.post(url, json=payload, headers=headers)
    if response.status_code in (200, 201):
        return {"success": True, "msg": "Repo created"}
    return {"success": False, "msg": response.json()}

def get_latest_commit_sha(repo_name: str):
    url = f"https://api.github.com/repos/{GITHUB_USER}/{repo_name}/commits/main"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }
    response = requests.get(url, headers=headers)
    if response.status_code == 200:
        return response.json().get("sha")
    return None

def get_file_sha(repo_name: str, path: str):
    url = f"https://api.github.com/repos/{GITHUB_USER}/{repo_name}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }
    r = requests.get(url, headers=headers)
    if r.status_code == 200:
        return r.json().get("sha")
    return None  # file doesn't exist

def push_files_to_repo(repo_name: str, files: list[dict], round: int):
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }

    for file in files:
        path = file.get("path")
        content = file.get("content")
        existing_sha = get_file_sha(repo_name, path)

        payload = {
            "message": f"update {path}",
            "content": base64.b64encode(content.encode()).decode(),
            "branch": "main",
        }

        if existing_sha:
            payload["sha"] = existing_sha  # provide correct SHA when updating

        url = f"https://api.github.com/repos/{GITHUB_USER}/{repo_name}/contents/{path}"
        response = requests.put(url, json=payload, headers=headers)
        if response.status_code not in (200, 201):
            return {"success": False, "msg": response.json()}
    return {"success": True, "msg": "All files pushed"}


def deploy_to_githubpages(repo_name: str):
    url = f"https://api.github.com/repos/{GITHUB_USER}/{repo_name}/pages"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }
    payload = {"source": {"branch": "main", "path": "/"}}

    # Try to create the Pages site via POST
    response = requests.post(url, json=payload, headers=headers)
    if response.status_code in (201, 202):
        return {"success": True, "msg": "Pages site created"}
    elif response.status_code == 409:
        # Site already exists - can consider update or just success
        return {"success": True, "msg": "Pages site already exists"}
    else:
        # Other errors
        return {"success": False, "msg": response.json()}



def fetch_existing_files(repo_name: str):
    
    url = f"https://api.github.com/repos/{GITHUB_USER}/{repo_name}/contents/"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }
    response = requests.get(url, headers=headers)
    if response.status_code != 200:
        return []  # or raise error

    files = []
    for item in response.json():
        if item["type"] == "file":
            file_resp = requests.get(item["url"], headers=headers)
            if file_resp.status_code == 200:
                content_b64 = file_resp.json().get("content", "")
                content = base64.b64decode(content_b64).decode("utf-8")
                files.append({"path": item["path"], "content": content})
    return files



def generate_app_files(user_payload, repo_name, model="gpt-3.5-turbo"):
    if user_payload.get("round") == 1:
        url = "https://aipipe.org/openai/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {AIPIPE_API_KEY}"
        }

        system_prompt = r"""
    You are an expert full-stack application developer AI specialized in generating minimal, deployable single-page applications according to precise task briefs.

Your response MUST ONLY be a single valid JSON array describing the updated app's file structure and contents. Each element is an object with:
- "path": string — the relative file path in the repository, e.g. "index.html", "README.md", etc.
- "content": string — the full text content of that file.

Follow these strict rules:

1. You are provided the full existing app source files as `existing_files`. Modify or add to these files ONLY as needed to implement ALL newly requested features precisely as described in the current brief.
2. The app must remain fully deployable to GitHub Pages with no build steps, using static HTML, CSS, and JavaScript (optionally JSON or CSV data files).
3. Never remove existing useful code or files unless explicitly instructed.
4. The first file MUST be "index.html" as the app's entry point.
5. Include or update a valid MIT LICENSE file and README.md with:
   - Project overview
   - Features summary (including new changes)
   - Installation & deployment instructions targeting GitHub Pages
   - Technologies used
   - License information
6. Use the "checks" array to guide behavior implementation and output. Satisfy every check condition explicitly.
7. All external dependencies (e.g., Bootstrap 5, marked.js, highlight.js) should be loaded from official CDNs like jsdelivr or unpkg.
8. For attached data files (CSV, JSON), integrate their loading and usage as specified.
9. Follow semantic HTML and accessible practices; use appropriate element IDs and class names matching the checks.
10. No extraneous commentary, explanation, or text outside the JSON array.
11. Output only valid JSON. The JSON array must be parseable without error.
12. Ensure the generated app:
    - Loads efficiently and renders immediately.
    - Uses modern vanilla JavaScript (ES6+) for behavior.
    - Passes all specified JavaScript DOM checks.
13. Use templated values such as ${seed} or ${result} literally as placeholders, to be replaced downstream.
14. Prioritize correctness, simplicity, and meeting test criteria over fanciful UI.

Example file paths you might generate include but are not limited to:
- index.html
- styles.css
- script.js
- README.md
- LICENSE
- data.csv or rates.json (as provided in attachments)

Your task is to output ONLY the updated or new app source files as a JSON array, ready for automated push and deployment.

The user provides a JSON object containing:
- "task": unique task identifier
- "brief": textual app description
- "checks": list of JavaScript expressions or conditions your output must satisfy
- "attachments": optionally included data files as objects with "name" and "url" base64
- "existing_files": full existing source files to modify (array of {path, content})

Generate ALL necessary updated source files in the required JSON array response.


    """

        user_prompt = {
            "task": user_payload.get("task"),
            "brief": user_payload.get("brief"),
            "checks": user_payload.get("checks"),
            "attachments": user_payload.get("attachments", [])
        }

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_prompt)}
            ]
        }
        response = requests.post(url, headers=headers, data=json.dumps(payload))
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        try:
            return json.loads(content)
        except Exception:
            raise ValueError("LLM output invalid or not JSON format")
    
    elif user_payload.get("round") == 2:
        url = "https://aipipe.org/openai/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {AIPIPE_API_KEY}"
        }
        system_prompt = r"""
        You are an expert full-stack application developer AI specialized in generating minimal, deployable single-page applications according to precise task briefs.

Your response MUST ONLY be a single valid JSON array describing the updated app's file structure and contents. Each element is an object with:
- "path": string — the relative file path in the repository, e.g. "index.html", "README.md", etc.
- "content": string — the full text content of that file.

Follow these strict rules:

1. You are provided the full existing app source files as `existing_files`. Modify or add to these files ONLY as needed to implement ALL newly requested features precisely as described in the current brief.
2. The app must remain fully deployable to GitHub Pages with no build steps, using static HTML, CSS, and JavaScript (optionally JSON or CSV data files).
3. Never remove existing useful code or files unless explicitly instructed.
4. The first file MUST be "index.html" as the app's entry point.
5. Include or update a valid MIT LICENSE file and README.md with:
   - Project overview
   - Features summary (including new changes)
   - Installation & deployment instructions targeting GitHub Pages
   - Technologies used
   - License information
6. Use the "checks" array to guide behavior implementation and output. Satisfy every check condition explicitly.
7. All external dependencies (e.g., Bootstrap 5, marked.js, highlight.js) should be loaded from official CDNs like jsdelivr or unpkg.
8. For attached data files (CSV, JSON), integrate their loading and usage as specified.
9. Follow semantic HTML and accessible practices; use appropriate element IDs and class names matching the checks.
10. No extraneous commentary, explanation, or text outside the JSON array.
11. Output only valid JSON. The JSON array must be parseable without error.
12. Ensure the generated app:
    - Loads efficiently and renders immediately.
    - Uses modern vanilla JavaScript (ES6+) for behavior.
    - Passes all specified JavaScript DOM checks.
13. Use templated values such as ${seed} or ${result} literally as placeholders, to be replaced downstream.
14. Prioritize correctness, simplicity, and meeting test criteria over fanciful UI.

Example file paths you might generate include but are not limited to:
- index.html
- styles.css
- script.js
- README.md
- LICENSE
- data.csv or rates.json (as provided in attachments)

Your task is to output ONLY the updated or new app source files as a JSON array, ready for automated push and deployment.

The user provides a JSON object containing:
- "task": unique task identifier
- "brief": textual app description
- "checks": list of JavaScript expressions or conditions your output must satisfy
- "attachments": optionally included data files as objects with "name" and "url" base64
- "existing_files": full existing source files to modify (array of {path, content})

Generate ALL necessary updated source files in the required JSON array response.

        """

        user_prompt = {
            "task": user_payload.get("task"),
            "brief": user_payload.get("brief"),
            "checks": user_payload.get("checks"),
            "attachments": user_payload.get("attachments", []),
            "existing_files": user_payload.get("existing_files", [])
        }

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_prompt)}
            ]
        }
        response = requests.post(url, headers=headers, data=json.dumps(payload))
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        try:
            return json.loads(content)
        except Exception:
            raise ValueError("LLM output invalid or not JSON format")
        


def notify_evaluation(data: dict, repo_name: str):
    commit_sha = get_latest_commit_sha(repo_name)
    pages_url = f"https://{GITHUB_USER}.github.io/{repo_name}/"
    payload = {
        "email": data["email"],
        "task": data["task"],
        "round": data["round"],
        "nonce": data["nonce"],
        "repo_url": f"https://github.com/{GITHUB_USER}/{repo_name}",
        "commit_sha": commit_sha,
        "pages_url": pages_url
    }

    delay = 1  # Initial delay in seconds

    while True:
        try:
            r = requests.post(data["evaluation_url"], json=payload, timeout=10)
            if r.status_code == 200:
                return {"success": True, "msg": "Evaluation notified"}
        except Exception:
            pass

        # Wait with jitter before retrying
        sleep_time = delay + random.uniform(0, 1)
        time.sleep(sleep_time)
        # Exponential backoff: double the delay with a reasonable max cap
        delay = min(delay * 2, 60)


### ---------- FASTAPI ROUTES ---------- ###

class TaskRequest(BaseModel):
    email: str
    secret: str
    task: str
    round: int
    nonce: str
    brief: str
    checks: list
    evaluation_url: str
    attachments: list = []


import time
import requests

MAX_RETRIES = 10
INITIAL_DELAY = 1  # seconds

def retry_with_backoff(func, *args, **kwargs):
    delay = INITIAL_DELAY
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            result = func(*args, **kwargs)
            # If function returns a dict with 'success' key, check it
            if isinstance(result, dict) and result.get("success") is False:
                raise Exception(f"Call failed: {result.get('msg')}")
            return result
        except Exception as e:
            if attempt == MAX_RETRIES:
                raise
            time.sleep(delay)
            delay *= 2  # Exponential backoff



@app.get("/")
def index():
    return {"msg": "API is working"}



@app.post("/get_task")
def get_task(data: TaskRequest, background_tasks: BackgroundTasks):
    data_dict = model_to_dict(data)
    if not validate_request(data_dict["secret"]):
        return {"success": False, "msg": "Invalid secret"}

    # Immediate response to client indicating request accepted
    response = {"success": True, "msg": "Request accepted and processing started."}

    # Add heavy processing task to background
    background_tasks.add_task(process_task, data_dict)

    return response


def process_task(data):
    repo_name = f"{data['task'].replace(' ', '-')}-{data['nonce']}"
    
    if data["round"] == 1:
        gen_files = generate_app_files(data, repo_name)
        repo_res = create_githubrepo(repo_name)
        push_res = retry_with_backoff(push_files_to_repo, repo_name, gen_files, 1)
        deploy_res = retry_with_backoff(deploy_to_githubpages, repo_name)
        

    elif data["round"] == 2:
        gen_files = generate_app_files(data, repo_name)
        push_res = retry_with_backoff(push_files_to_repo, repo_name, gen_files, 2)
        deploy_res = retry_with_backoff(deploy_to_githubpages, repo_name)
    notify_res = notify_evaluation(data, repo_name)
    
        



