from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from .assistant import answer_question

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")
app = FastAPI(title="Industrial Knowledge Assistant", version="0.2.0")


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/chat")
async def chat(request: ChatRequest) -> dict:
    return await answer_question(request.question.strip())


@app.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse(url="/prototype.html")


app.mount("/", StaticFiles(directory=PROJECT_ROOT, html=True), name="project-files")
