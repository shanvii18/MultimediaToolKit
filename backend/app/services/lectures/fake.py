"""A scripted stand-in for Gemini, for the browser tests only (LECTURE_FAKE_AI=true, never in production).

It returns the same JSON shapes Gemini is asked for, about a short "binary search" lecture, so the whole
/study flow (progress, notes, diagrams, timestamps, doubts) can be tested without a key or any quota.
"""

from __future__ import annotations

from typing import Any

LENGTH = 600  # a 10-minute "lecture"


class DemoLectureAI:
    def video_json(self, url: str, start: int, end: int, system: str, prompt: str) -> dict[str, Any]:
        if start >= LENGTH:
            return {"has_speech": False, "transcript": [], "topics": [], "diagram": None}
        stop = min(end, LENGTH)
        return {
            "has_speech": True,
            "lecture_title": "Binary Search",
            "transcript": [
                {"t": t, "text": f"Binary search splits a sorted array in half (minute {t // 60})."}
                for t in range(start, stop, 30)
            ],
            "topics": [
                {
                    "title": "Binary search kya hai",
                    "t": 15,
                    "explanation": "Binary search sorted array mein element dhoondhta hai, har step par half karke.",
                    "points": ["Array sorted hona chahiye", "Time complexity O(log n)"],
                    "definitions": [{"term": "Sorted array", "meaning": "Elements badhte order mein"}],
                    "examples": ["[1, 3, 5, 7, 9] mein 7 dhoondhna"],
                    "formulas": [
                        {
                            "latex": "T(n) = T\\left(\\frac{n}{2}\\right) + 1",
                            "meaning": "Har step par problem aadhi ho jaati hai",
                            "symbols": [
                                {"symbol": "T(n)", "meaning": "n elements ka time"},
                                {"symbol": "n", "meaning": "array size"},
                            ],
                        }
                    ],
                },
                {
                    "title": "Mid kaise nikaalein",
                    "t": 300,
                    "explanation": "mid = low + (high - low) / 2 se overflow nahi hota.",
                    "points": ["low aur high ko update karo"],
                    "definitions": [],
                    "examples": [],
                    "formulas": [],
                },
            ],
            "diagram": {
                "title": "Binary search steps",
                "t": 120,
                "direction": "TD",
                "nodes": [
                    {"id": "s", "label": "low = 0, high = n - 1"},
                    {"id": "m", "label": "mid nikaalo"},
                    {"id": "c", "label": "a[mid] == key?"},
                    {"id": "f", "label": "Mil gaya"},
                    {"id": "u", "label": "low ya high update"},
                ],
                "edges": [
                    {"from": "s", "to": "m"},
                    {"from": "m", "to": "c"},
                    {"from": "c", "to": "f", "label": "haan"},
                    {"from": "c", "to": "u", "label": "nahi"},
                    {"from": "u", "to": "m"},
                ],
            },
        }

    def text_json(self, system: str, prompt: str) -> dict[str, Any]:
        if "<excerpts>" in prompt:
            if "photosynthesis" in prompt.lower():
                return {
                    "in_lecture": False,
                    "answer": "",
                    "timestamps": [],
                    "outside_answer": "Plants make food from light.",
                }
            first = int(prompt.split("<excerpts>\n[")[1].split("]")[0]) if "<excerpts>\n[" in prompt else 0
            return {
                "in_lecture": True,
                "answer": "Har step par array aadha hota hai.",
                "timestamps": [first],
                "outside_answer": "",
            }
        return {
            "title": "Binary Search",
            "short_notes": {
                "summary": "Binary search sorted array mein O(log n) time mein element dhoondhta hai.",
                "key_points": [
                    {"text": "Array sorted hona chahiye", "t": 15},
                    {"text": "mid = low + (high - low) / 2", "t": 300},
                ],
                "must_remember": [{"term": "O(log n)", "meaning": "har step par half"}],
                "formulas": [],
            },
            "mind_map": {
                "center": "Binary Search",
                "branches": [
                    {"label": "Conditions", "t": 15, "children": ["Sorted array", "Random access"]},
                    {"label": "Steps", "t": 120, "children": ["Find mid", "Compare", "Drop one half"]},
                    {"label": "Complexity", "t": 300, "children": ["O(log n) time", "O(1) space"]},
                ],
            },
            "flowcharts": [
                {
                    "title": "Search loop",
                    "t": 120,
                    "direction": "TD",
                    "nodes": [
                        {"id": "s", "label": "low <= high?"},
                        {"id": "m", "label": "Find mid"},
                        {"id": "e", "label": "Return index"},
                    ],
                    "edges": [{"from": "s", "to": "m", "label": "yes"}, {"from": "m", "to": "e"}],
                }
            ],
            "memory_tricks": [{"trick": "Half karo, phir half karo", "helps_with": "har step par search space aadha"}],
            "questions": {
                "two_marks": [{"q": "Binary search kya hai?", "a": "Sorted array mein half karke search.", "t": 15}],
                "five_marks": [{"q": "Binary search ke steps likho.", "a": "low, high, mid ...", "t": 120}],
                "ten_marks": [{"q": "Binary search ki complexity derive karo.", "a": "T(n) = T(n/2) + 1 ...", "t": 15}],
            },
        }
