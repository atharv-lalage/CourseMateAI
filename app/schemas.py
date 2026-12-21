"""Shared data contracts used across application layers."""

from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints


@dataclass(frozen=True)
class SearchResult:
    text: str
    score: float
    chunk_id: str = ""
    page_number: int = 0
    document_id: str = ""
    document_version_id: str = ""
    document_name: str = ""
    version_number: int = 0
    citation: str = ""


@dataclass
class ChatResponse:
    content: str
    sources: list[SearchResult] = field(default_factory=list)


StudyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Flashcard(BaseModel):
    question: StudyText
    answer: StudyText
    explanation: StudyText
    hint: StudyText | None = None
    from_excerpt: bool = False
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    source_pages: list[int] = Field(min_length=1)


class Summary(BaseModel):
    title: StudyText
    summary: StudyText
    key_topics: list[StudyText] = Field(min_length=1)
    difficulty: Literal["beginner", "intermediate", "advanced"] = "intermediate"
    study_tips: list[StudyText] = Field(min_length=1)


class Concept(BaseModel):
    title: StudyText
    explanation: StudyText
    example: StudyText | None = None
    source_pages: list[int] = Field(default_factory=list)


class RecallQuestion(BaseModel):
    question: StudyText
    answer: StudyText


class StudyGuide(Summary):
    concepts: list[Concept] = Field(min_length=1, max_length=6)
    self_check: list[RecallQuestion] = Field(min_length=1, max_length=4)


class QuizQuestion(BaseModel):
    question: StudyText
    question_type: Literal["multiple_choice", "short_answer"]
    options: list[StudyText] = Field(default_factory=list)
    correct_answer: StudyText
    explanation: StudyText
    topic: StudyText | None = None
    common_mistake: StudyText | None = None
    accepted_answers: list[StudyText] = Field(default_factory=list, max_length=5)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    source_pages: list[int] = Field(default_factory=list, min_length=1)


class Quiz(BaseModel):
    questions: list[QuizQuestion] = Field(min_length=1)


class QuizSubmission(BaseModel):
    answers: dict[int, str]


class QuizScore(BaseModel):
    score: int = Field(ge=0)
    total: int = Field(ge=0)
    percentage: float = Field(ge=0, le=100)
    correct_answers: list[int]


JsonObject = dict[str, Any]
