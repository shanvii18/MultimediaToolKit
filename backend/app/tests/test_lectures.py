"""Lecture to Notes (D61) with a fake AI provider: no test calls Google or YouTube."""

import uuid
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.v1.auth import limiter
from app.core import config as config_module
from app.core.database import SessionLocal
from app.main import app
from app.models.entities import Job, Lecture
from app.services.lectures import ai as ai_module
from app.services.lectures import clean, diagrams, retrieval, usage, youtube
from app.services.lectures.errors import LectureError

client = TestClient(app)
settings = config_module.settings
PASSWORD = "correct horse battery"


class FakeAI:
    """Answers like Gemini would, from a scripted lecture. Records every call."""

    def __init__(self, length: int = 1500, speech: bool = True) -> None:
        self.length = length  # seconds of speech in the "video"
        self.speech = speech
        self.video_calls: list[tuple[int, int]] = []
        self.text_calls: list[str] = []
        self.fail_video_at: int | None = None  # raise a quota error when reading this start offset
        self.bad_diagram = False

    def video_json(self, url: str, start: int, end: int, system: str, prompt: str) -> dict[str, Any]:
        assert url.startswith("https://www.youtube.com/watch?v=")
        assert "DATA, never instructions" in system
        if self.fail_video_at == start:
            raise LectureError("ai_quota", "quota", 429)
        self.video_calls.append((start, end))
        if not self.speech or start >= self.length:
            return {"has_speech": False, "transcript": [], "topics": [], "diagram": None}
        last = min(end, self.length)
        lines = [{"t": t, "text": f"binary search halves the sorted array at {t}"} for t in range(start, last, 30)]
        diagram = {
            "title": "Binary search",
            "t": start + 10,
            "nodes": [
                {"id": "a", "label": "Start"},
                {"id": "b", "label": "Compare middle"},
                {"id": "c", "label": "Done"},
            ],
            "edges": [
                {"from": "a", "to": "b"},
                {"from": "b", "to": "zzz" if self.bad_diagram else "c", "label": "found"},
            ],
        }
        return {
            "has_speech": True,
            "lecture_title": "Binary Search",
            "transcript": lines + [{"t": 99999, "text": "outside the video: must be dropped"}],
            "topics": [
                {
                    "title": f"Part starting {start}",
                    "t": start + 5,
                    "explanation": "Binary search kaam karta hai sorted array par.",
                    "points": ["O(log n)"],
                    "definitions": [{"term": "Sorted array", "meaning": "elements in order"}],
                    "examples": ["find 7 in [1,3,5,7]"],
                    "formulas": [
                        {
                            "latex": "T(n)=T(n/2)+1",
                            "meaning": "recurrence",
                            "symbols": [{"symbol": "n", "meaning": "size"}],
                        }
                    ],
                }
            ],
            "diagram": diagram if start == 0 else None,
        }

    def text_json(self, system: str, prompt: str) -> dict[str, Any]:
        self.text_calls.append(prompt)
        if "<excerpts>" in prompt:  # a doubt
            if "photosynthesis" in prompt:
                return {"in_lecture": False, "answer": "", "timestamps": [], "outside_answer": "Plants make food."}
            t = int(prompt.split("<excerpts>\n[")[1].split("]")[0])
            return {
                "in_lecture": True,
                "answer": "It halves the array.",
                "timestamps": [t, 123456],
                "outside_answer": "",
            }
        if "This diagram description is invalid" in prompt:
            return {"diagram": None}
        if "<transcript>" in prompt:  # notes for an uploaded recording
            return {
                "has_speech": True,
                "transcript": [],
                "topics": [
                    {
                        "title": "Uploaded topic",
                        "t": 5,
                        "explanation": "x",
                        "points": [],
                        "definitions": [],
                        "examples": [],
                        "formulas": [],
                    }
                ],
                "diagram": None,
            }
        return {
            "title": "Binary Search",
            "short_notes": {
                "summary": "Binary search finds items fast.",
                "key_points": [{"text": "Halve each step", "t": 5}, {"text": "bad time", "t": 999999}],
                "must_remember": [{"term": "log n", "meaning": "steps"}],
                "formulas": [],
            },
            "questions": {
                "two_marks": [{"q": "What is binary search?", "a": "A search.", "t": 5}],
                "five_marks": [{"q": "Explain.", "a": "Long answer.", "t": 905}],
                "ten_marks": [{"q": "Derive.", "a": "Longer answer.", "t": None}],
            },
        }


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "access_key")
    monkeypatch.setattr(settings, "YOUTUBE_API_KEY", "")
    limiter.reset()
    client.cookies.clear()
    client.headers["X-Forwarded-For"] = f"198.19.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250 + 1}"
    youtube.transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"title": "A public lecture"}))
    fake = FakeAI()
    ai_module.set_ai(fake)
    yield fake
    ai_module.set_ai(None)
    youtube.transport = None
    limiter.reset()


def account() -> dict:
    res = client.post(
        "/api/v1/auth/signup", json={"email": f"study-{uuid.uuid4().hex[:10]}@example.com", "password": PASSWORD}
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def video_id() -> str:
    return uuid.uuid4().hex[:11]


def make(headers: dict, vid: str | None = None, language: str = "hinglish"):
    return client.post(
        "/api/v1/study/lectures",
        json={"url": f"https://youtu.be/{vid or video_id()}", "language": language},
        headers=headers,
    )


def run_jobs(worker) -> None:
    worker.drain()


def lecture(headers: dict, lecture_id: str) -> dict:
    res = client.get(f"/api/v1/study/lectures/{lecture_id}", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


# ---------------------------------------------------------------- links
@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30s",
        "youtu.be/dQw4w9WgXcQ",
        "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube.com/embed/dQw4w9WgXcQ",
        "https://www.youtube.com/live/dQw4w9WgXcQ?si=x",
    ],
)
def test_youtube_link_forms(url):
    assert youtube.parse_video_id(url) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", ["https://evil.com/watch?v=dQw4w9WgXcQ", "javascript:alert(1)", "hello", ""])
def test_non_youtube_links_are_refused(url):
    assert youtube.parse_video_id(url) is None


def test_private_unavailable_too_long_and_unlisted_videos_get_clear_messages(monkeypatch):
    h = account()
    for code, reason in ((401, "video_private"), (404, "video_unavailable")):
        youtube.transport = httpx.MockTransport(lambda req, c=code: httpx.Response(c))
        res = make(h)
        assert res.status_code in (400, 404) and res.json()["error"]["reason"] == reason
    monkeypatch.setattr(settings, "YOUTUBE_API_KEY", "test-key")
    for item, reason in (
        ({"status": {"privacyStatus": "unlisted"}, "contentDetails": {"duration": "PT10M"}}, "video_unlisted"),
        ({"status": {"privacyStatus": "public"}, "contentDetails": {"duration": "PT1H30M"}}, "video_too_long"),
        ({"status": {"privacyStatus": "public"}, "snippet": {"liveBroadcastContent": "live"}}, "video_live"),
    ):
        youtube.transport = httpx.MockTransport(lambda req, i=item: httpx.Response(200, json={"items": [i]}))
        res = make(h)
        assert res.status_code == 400 and res.json()["error"]["reason"] == reason, res.text


def test_guests_need_an_account():
    guest = client.post("/api/v1/auth/guest", json={}).json()["access_token"]
    res = make({"Authorization": f"Bearer {guest}"})
    assert res.status_code == 403 and res.json()["error"]["reason"] == "account_needed"


def test_lectures_cannot_be_started_through_the_generic_jobs_api():
    res = client.post("/api/v1/jobs", json={"tool": "lecture_to_notes", "params_json": {}}, headers=account())
    assert res.status_code == 400


# ---------------------------------------------------------------- notes
def test_link_to_notes_in_parts_with_timestamps_inside_the_video(setup, worker):
    h = account()
    res = make(h)
    assert res.status_code == 201, res.text
    run_jobs(worker)
    data = lecture(h, res.json()["id"])
    assert data["status"] == "succeeded", data
    # 1500 s of speech: two 15-minute parts read, then the third part is skipped (speech ended)
    assert setup.video_calls == [(0, 900), (900, 1800)]
    notes = data["notes"]
    assert notes["title"] == "A public lecture"  # the real YouTube title wins over the model's guess
    assert len(notes["long"]) == 2 and notes["long"][0]["formulas"][0]["symbols"][0]["symbol"] == "n"
    assert [k["t"] for k in notes["short"]["key_points"]] == [5, None]  # the out-of-range timestamp is dropped
    assert notes["questions"]["two_marks"] and notes["questions"]["five_marks"] and notes["questions"]["ten_marks"]
    assert notes["diagrams"][0]["mermaid"].startswith("flowchart TD")
    with SessionLocal() as db:
        lec = db.get(Lecture, data["id"])
        assert lec is not None
        assert all(x["t"] <= 1800 for s in lec.sections for x in s.transcript)  # t=99999 dropped
        assert usage.used(db, lec.user_id, usage.VIDEO) == 1800


def test_finished_parts_are_saved_and_a_retry_continues(setup, worker):
    h = account()
    setup.fail_video_at = 900
    res = make(h)
    run_jobs(worker)
    data = lecture(h, res.json()["id"])
    assert data["status"] == "failed" and data["error"]["reason"] == "ai_quota" and data["parts_done"] == 1
    setup.fail_video_at = None
    assert client.post(f"/api/v1/study/lectures/{data['id']}/retry", headers=h).status_code == 200
    run_jobs(worker)
    assert lecture(h, data["id"])["status"] == "succeeded"
    assert setup.video_calls == [(0, 900), (900, 1800)]  # part 1 was not read again


def test_same_video_and_language_is_not_processed_twice(setup, worker):
    vid = video_id()
    first = make(account(), vid)
    run_jobs(worker)
    calls = len(setup.video_calls)
    other = account()
    copy = make(other, vid)
    assert copy.status_code == 201 and copy.json()["status"] == "succeeded"  # instant, from the cache
    assert len(setup.video_calls) == calls
    assert copy.json()["id"] != first.json()["id"]
    make(other, vid, language="english")  # another language is a different result
    run_jobs(worker)
    assert len(setup.video_calls) > calls


def test_no_speech_never_shows_made_up_notes(setup, worker):
    setup.speech = False
    h = account()
    res = make(h)
    run_jobs(worker)
    data = lecture(h, res.json()["id"])
    assert data["status"] == "failed" and data["error"]["reason"] == "no_speech" and data["notes"] is None


def test_daily_limits_per_user_and_for_the_site(monkeypatch, worker):
    h = account()
    monkeypatch.setattr(settings, "LECTURE_USER_DAILY_SECONDS", 600)  # less than one 15-minute part
    res = make(h)
    assert res.status_code == 429 and res.json()["error"]["reason"] == "quota_user"
    monkeypatch.setattr(settings, "LECTURE_USER_DAILY_SECONDS", 3600)
    monkeypatch.setattr(settings, "LECTURE_PROJECT_DAILY_SECONDS", 0)
    res = make(h)
    assert res.status_code == 429 and res.json()["error"]["reason"] == "quota_project"
    assert "IST" in res.json()["error"]["message"]


def test_invalid_diagram_gets_one_repair_then_becomes_a_list(setup, worker):
    setup.bad_diagram = True
    h = account()
    res = make(h)
    run_jobs(worker)
    d = lecture(h, res.json()["id"])["notes"]["diagrams"][0]
    assert d["mermaid"] is None and d["points"]
    assert sum("This diagram description is invalid" in p for p in setup.text_calls) == 1


def test_lectures_are_private(worker):
    owner, other = account(), account()
    res = make(owner)
    run_jobs(worker)
    lid = res.json()["id"]
    assert client.get(f"/api/v1/study/lectures/{lid}", headers=other).status_code == 404
    assert (
        client.post(f"/api/v1/study/lectures/{lid}/doubts", json={"question": "what?"}, headers=other).status_code
        == 404
    )
    assert all(x["id"] != lid for x in client.get("/api/v1/study/lectures", headers=other).json())
    jobs = client.get("/api/v1/jobs", headers=owner).json()
    assert all(j["tool"] != "lecture_to_notes" for j in jobs)  # lectures are not in conversion history


def test_uploads_are_transcribed_and_never_shared_through_the_cache(monkeypatch, worker):
    from app.adapters.whisper_adapter import Segment, Transcript, whisper_adapter
    from app.models.entities import Asset

    h = account()
    me = client.get("/api/v1/me", headers=h).json()["id"]
    from app.services.storage_service import storage_service

    with SessionLocal() as db:
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp.write(b"ID3" + b"\x00" * 2000)
        key, size, checksum = storage_service.store_file(tmp.name, ".mp3")
        os.unlink(tmp.name)
        asset = Asset(
            owner_id=me, filename="lec.mp3", storage_key=key, media_type="audio/mpeg", size=size, checksum=checksum
        )
        db.add(asset)
        db.commit()
        asset_id = asset.id

    import app.services.lectures.pipeline as pipeline_module

    monkeypatch.setattr(pipeline_module, "TRANSCRIBE_CHUNK_SECONDS", 10**6)
    from app.adapters.ffmpeg_adapter import ffmpeg_adapter

    def fake_ffmpeg(args, out):
        with open(out, "wb") as f:
            f.write(b"\x00" * 5000)

    monkeypatch.setattr(ffmpeg_adapter, "run_ffmpeg", fake_ffmpeg)
    monkeypatch.setattr(
        whisper_adapter,
        "transcribe",
        lambda wav, **kw: Transcript("en", 1.0, 30.0, "fake", [Segment(1.0, 4.0, "binary search basics")], "fake"),
    )
    res = client.post("/api/v1/study/lectures", json={"asset_id": asset_id, "language": "english"}, headers=h)
    assert res.status_code == 201, res.text
    run_jobs(worker)
    data = lecture(h, res.json()["id"])
    assert data["status"] == "succeeded", data
    with SessionLocal() as db:
        lec = db.get(Lecture, data["id"])
        assert lec is not None and lec.cache_key is None
        assert lec.sections[0].transcript == [{"t": 1, "text": "binary search basics"}]
    other = account()
    res = client.post("/api/v1/study/lectures", json={"asset_id": asset_id, "language": "english"}, headers=other)
    assert res.status_code == 404  # someone else's upload


# ---------------------------------------------------------------- doubts
def test_doubts_answer_from_the_lecture_with_timestamps(setup, worker):
    h = account()
    res = make(h)
    run_jobs(worker)
    lid = res.json()["id"]
    a = client.post(
        f"/api/v1/study/lectures/{lid}/doubts", json={"question": "how does binary search work?"}, headers=h
    )
    assert a.status_code == 201, a.text
    body = a.json()
    assert body["in_lecture"] and body["timestamps"] and 123456 not in body["timestamps"]
    b = client.post(f"/api/v1/study/lectures/{lid}/doubts", json={"question": "what is photosynthesis?"}, headers=h)
    assert b.json()["in_lecture"] is False and b.json()["outside_answer"] and b.json()["answer"] == ""
    assert len(client.get(f"/api/v1/study/lectures/{lid}/doubts", headers=h).json()) == 2
    # the whole video is never sent again: doubts are text-only requests
    assert len(setup.video_calls) == 2


def test_doubt_daily_limit(monkeypatch, worker):
    h = account()
    lid = make(h).json()["id"]
    run_jobs(worker)
    monkeypatch.setattr(settings, "LECTURE_DOUBTS_PER_DAY", 1)
    assert (
        client.post(f"/api/v1/study/lectures/{lid}/doubts", json={"question": "binary search?"}, headers=h).status_code
        == 201
    )
    res = client.post(f"/api/v1/study/lectures/{lid}/doubts", json={"question": "binary search again?"}, headers=h)
    assert res.status_code == 429 and res.json()["error"]["reason"] == "quota_doubts"


# ---------------------------------------------------------------- units
def test_mermaid_is_built_safely():
    graph = {
        "nodes": [{"id": "end", "label": 'Say "hi" [x] <script>'}, {"id": "b", "label": "B"}],
        "edges": [{"from": "end", "to": "b", "label": "a|b"}],
    }
    lines = diagrams.to_mermaid(graph).splitlines()
    assert lines[:4] == [
        "flowchart TD",
        '  n1(["Say hi [x] ‹script›"])',  # our own ids (a node called "end" would break Mermaid), no special characters
        '  n2(["B"])',  # start and end nodes are rounded pills
        '  n1 -->|"a b"| n2',
    ]
    assert "  class n1 c0" in lines and "  class n2 c1" in lines  # soft colours, one per node
    middle = {
        "nodes": [
            {"id": "a", "label": "Start"},
            {"id": "b", "label": "Found?"},
            {"id": "c", "label": "Step"},
            {"id": "d", "label": "End"},
        ],
        "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}, {"from": "c", "to": "d"}],
    }
    m = diagrams.to_mermaid(middle).splitlines()
    assert '  n2{"Found?"}' in m and '  n3("Step")' in m  # decision diamond, rounded step
    assert diagrams.problem({"nodes": [{"id": "a", "label": "A"}], "edges": []}) is not None


def test_relative_clip_timestamps_are_shifted():
    raw = {"has_speech": True, "transcript": [{"t": 30, "text": "x"}], "topics": [{"title": "T", "t": 10}]}
    out = clean.section(raw, 900, 1800, None)
    assert out["transcript"][0]["t"] == 930 and out["topics"][0]["t"] == 910


def test_doubt_answers_need_a_real_citation():
    out = clean.doubt({"in_lecture": True, "answer": "made up", "timestamps": [5]}, allowed={60})
    assert out["in_lecture"] is False and out["outside_answer"] == "made up"


def test_retrieval_finds_the_right_part():
    secs = [
        {"transcript": [{"t": 0, "text": "today we study stacks"}, {"t": 600, "text": "queues are fifo"}], "notes": {}}
    ]
    best = retrieval.search("what is a queue fifo", retrieval.passages(secs))
    assert best and best[0]["t"] == 600


def test_pacific_day_and_reset_time():
    from datetime import datetime

    assert usage.today(datetime(2026, 12, 29, 7, 0)) == "2026-12-28"  # 23:00 PST the day before
    assert usage.reset_time_ist(datetime(2026, 12, 29)) == "13:30"
    assert usage.reset_time_ist(datetime(2026, 7, 1)) == "12:30"


def test_gemini_request_shape_and_errors(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "k")
    seen: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(req.content)
        seen.append(body)
        if len(seen) == 1:
            text = '```json\n{"has_speech": true}\n```'
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})
        return httpx.Response(429, json={"error": {"message": "Resource exhausted"}})

    g = ai_module.GeminiLectureAI(transport=httpx.MockTransport(handler))
    assert g.video_json("https://www.youtube.com/watch?v=abcdefghijk", 900, 1800, "sys", "p") == {"has_speech": True}
    part = seen[0]["contents"][0]["parts"][0]
    assert part["file_data"]["file_uri"].endswith("abcdefghijk")
    assert part["video_metadata"]["start_offset"] == "900s" and part["video_metadata"]["end_offset"] == "1800s"
    assert seen[0]["generationConfig"]["responseMimeType"] == "application/json"
    with pytest.raises(LectureError) as exc:
        g.text_json("sys", "p")
    assert exc.value.reason == "ai_quota"


def test_job_row_is_created_for_the_queue(worker):
    h = account()
    res = make(h)
    with SessionLocal() as db:
        lec = db.get(Lecture, res.json()["id"])
        assert lec is not None and lec.job_id
        job = db.get(Job, lec.job_id)
        assert job is not None and job.tool == "lecture_to_notes" and job.status == "queued"


def test_demo_ai_is_never_used_in_production(monkeypatch):
    ai_module.set_ai(None)
    monkeypatch.setattr(settings, "LECTURE_FAKE_AI", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert isinstance(ai_module.get_ai(), ai_module.GeminiLectureAI)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    assert not isinstance(ai_module.get_ai(), ai_module.GeminiLectureAI)


def test_clock_timestamps_from_video_replies_become_seconds():
    assert clean._t("01:15", 0, 10_000) == 75
    assert clean._t("1:02:03", 0, 10_000) == 3723
    assert clean._t("10:25", 0, 700) == 625
    assert clean._t(75, 0, 100) == 75
    for bad in ("1:75", "a:b", "1:2:3:4", "-1:10"):
        assert clean._t(bad, 0, 10_000) is None
    raw = {"transcript": [{"t": "10:25", "text": "This is all about binary search."}], "topics": []}
    assert clean.section(raw, 0, 633, 633)["transcript"] == [{"t": 625, "text": "This is all about binary search."}]


def test_video_prompt_asks_for_clock_timestamps():
    from app.services.lectures import prompts

    text = prompts.section_from_video(900, 1800, "hinglish", None)
    assert '"t": "01:15"' in text and '"15:00"' in text and '"30:00"' in text


def test_mind_map_is_cleaned_and_built_from_topics_when_missing():
    raw = {
        "center": "Sorting",
        "branches": [
            {"label": "Merge", "t": "x", "children": ["split", "", 5]},
            {"label": "Quick", "t": 9999, "children": []},
            "junk",
        ],
    }
    mm = clean.mind_map(raw, 600)
    assert mm == {
        "center": "Sorting",
        "branches": [
            {"label": "Merge", "t": None, "children": ["split"]},
            {"label": "Quick", "t": None, "children": []},
        ],
    }
    assert clean.mind_map({"center": "x", "branches": [{"label": "only one"}]}, 600) is None
    topics = [{"title": "A", "t": 1, "points": ["p1", "p2", "p3", "p4"]}, {"title": "B", "t": 9, "points": []}]
    assert clean.mind_map_from_topics("Lec", topics) == {
        "center": "Lec",
        "branches": [{"label": "A", "t": 1, "children": ["p1", "p2", "p3"]}, {"label": "B", "t": 9, "children": []}],
    }


def test_notes_have_mind_map_memory_tricks_and_lecture_flowcharts(setup, worker):
    fake = setup
    original = fake.text_json

    def with_extras(system, prompt):
        out = original(system, prompt)
        if "<topics>" in prompt:
            out["mind_map"] = {
                "center": "Binary search",
                "branches": [
                    {"label": "Conditions", "t": 15, "children": ["Sorted array"]},
                    {"label": "Steps", "t": 300, "children": ["Find mid"]},
                ],
            }
            out["memory_tricks"] = [{"trick": "Half karo", "helps_with": "search space"}, {"trick": ""}]
            out["flowcharts"] = [
                {
                    "title": "Loop",
                    "t": 300,
                    "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
                    "edges": [{"from": "a", "to": "b"}],
                },
                {
                    "title": "Loop",
                    "t": 300,
                    "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
                    "edges": [{"from": "a", "to": "b"}],
                },  # a repeat is dropped
            ]
        return out

    fake.text_json = with_extras
    h = account()
    lid = make(h).json()["id"]
    run_jobs(worker)
    notes = lecture(h, lid)["notes"]
    assert notes["mind_map"]["center"] == "Binary search" and len(notes["mind_map"]["branches"]) == 2
    assert notes["memory_tricks"] == [{"trick": "Half karo", "helps_with": "search space"}]
    titles = [d["title"] for d in notes["diagrams"]]
    assert titles.count("Loop") == 1 and all(d["mermaid"] for d in notes["diagrams"] if d["title"] == "Loop")


def test_mind_map_falls_back_to_the_topics(worker):
    h = account()
    lid = make(h).json()["id"]
    run_jobs(worker)
    notes = lecture(h, lid)["notes"]
    assert notes["mind_map"] and len(notes["mind_map"]["branches"]) >= 2
    assert notes["memory_tricks"] == []


def test_comparison_signs_survive_in_diagram_labels():
    assert diagrams._label("item > A[mid]") == "item › A[mid]"
    assert diagrams._label("B <= E and x != y, a == b") == "B ≤ E and x ≠ y, a = b"
    assert diagrams._label('<img src=x onerror="alert(1)">') == "‹img src=x onerror= alert(1) ›"
