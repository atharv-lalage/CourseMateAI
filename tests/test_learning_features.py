import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.schemas import Flashcard, Quiz, QuizQuestion, Summary
from app.services.flashcard_service import FlashcardService
from app.services.quiz_service import QuizService
from app.services.summary_service import SummaryService


class FakeClient:
    def __init__(self, payload: str) -> None:
        self.prompts: list[str] = []
        self.model = RunnableLambda(self._respond)
        self.payload = payload

    def _respond(self, prompt: Any, **kwargs: Any) -> AIMessage:
        self.prompts.append(prompt.to_string())
        return AIMessage(content=self.payload)

    def invoke_chain(self, chain: RunnableLambda, values: dict[str, object], *, name: str) -> object:
        return chain.invoke(values)


def test_summary_output_is_pydantic_validated() -> None:
    client = FakeClient(
        '{"title":"Systems","summary":"A review","key_topics":["Processes"],'
        '"difficulty":"beginner","study_tips":["Review scheduling"],'
        '"concepts":[{"title":"Process","explanation":"A running program.",'
        '"source_pages":[99,2,2]}],'
        '"self_check":[{"question":"What is a process?","answer":"A running program."}]}'
    )
    result = SummaryService(client).generate(["[Document page 2]\nProcess notes\n[Document page 99]"])

    assert isinstance(result, Summary)
    assert result.title == "Systems"
    assert result.concepts[0].source_pages == [2]
    assert result.self_check[0].answer == "A running program."
    assert len(client.prompts) == 1
    assert result.difficulty == "beginner"
    assert "Follow these output-format instructions exactly:" in client.prompts[0]
    assert "key_topics" in client.prompts[0]


def test_malformed_summary_output_raises_clear_validation_error() -> None:
    with pytest.raises(ValueError, match="Generated Summary failed validation"):
        SummaryService(FakeClient("not valid JSON")).generate(["notes"])


def test_flashcards_include_difficulty_and_source_pages() -> None:
    result = FlashcardService(
        FakeClient(
            '{"flashcards":[{"question":"What is a process?","answer":"A program in execution",'
            '"explanation":"Execution makes it active.","hint":"Think about running code.",'
            '"difficulty":"easy","source_pages":[2,2,99]}]}'
        )
    ).generate(["[Document page 2]\nA process is a running program.\n[Document page 99]"], 1)

    assert isinstance(result[0], Flashcard)
    assert result[0].difficulty == "easy"
    assert result[0].source_pages == [2]
    assert result[0].hint == "Think about running code."
    assert result[0].explanation == "Execution makes it active."


def test_flashcards_reject_wrong_generated_count() -> None:
    with pytest.raises(ValueError, match="exactly 2 cards"):
        FlashcardService(
            FakeClient(
                '{"flashcards":[{"question":"What is a process?","answer":"A program",'
                '"difficulty":"easy","explanation":"It runs.","source_pages":[2]}]}'
            )
        ).generate(["[Document page 2]\nNotes"], 2)


def test_flashcard_quality_checks():
    card = ('{"question":"What is the speed?","answer":"9 km/h","explanation":"18 divided by 2.",'
            '"hint":"It is 9 km/h.","source_pages":[2]}')
    client = FakeClient('{"flashcards":[' + card + ']}')
    service = FlashcardService(client)
    notes = ["[Document page 2]\n18 km in two hours"]
    assert service.generate(notes, 1)[0].hint is None
    assert len(client.prompts) == 1
    with pytest.raises(ValueError, match="no valid source"):
        service.generate(["[Document page 1]\nNotes"], 1)
    client.payload = '{"flashcards":[' + card + ',' + card.replace("What", "WHAT") + ']}'
    with pytest.raises(ValueError, match="duplicate"):
        service.generate(notes, 2)


def test_quiz_generation_returns_validated_quiz() -> None:
    quiz = QuizService(
        FakeClient(
            '{"questions":[{"question":"Which option?","question_type":"multiple_choice",'
            '"options":["A","B"],"correct_answer":"A","explanation":"A is supported.",'
            '"difficulty":"easy","source_pages":[1]}]}'
        )
    ).generate(["[Document page 1]\nNotes"], 1)

    assert isinstance(quiz, Quiz)
    assert quiz.questions[0].correct_answer == "A"
    assert quiz.questions[0].source_pages == [1]


def test_quiz_balances_choices_and_checks_questions_and_pages():
    items = [dict(question=f"Calculate {i} + 1", question_type="multiple_choice",
                  options=[str(i + n) for n in range(1, 5)], correct_answer=str(i + 1),
                  explanation="Count one step.", source_pages=[1, 99]) for i in range(4)]
    passages = ["[Document page 1]\nAddition\n[Document page 99]"]

    def generate():
        return QuizService(FakeClient(json.dumps({"questions": items}))).generate(passages, 4)

    quiz = generate()
    assert {q.options.index(q.correct_answer) for q in quiz.questions} == set(range(4))
    assert all(q.source_pages == [1] for q in quiz.questions)
    assert QuizService.score(quiz, {i: str(i + 1) for i in range(4)}).score == 4
    items[0]["source_pages"] = [99]
    with pytest.raises(ValueError, match="source page"):
        generate()
    items[0]["source_pages"] = [1]
    items[0]["question"] = items[1]["question"].upper() + "?"
    with pytest.raises(ValueError, match="duplicate"):
        generate()
    items[0]["question"] = "Another question"
    items[0]["options"] = ["1", " 1 ", "2", "3"]
    with pytest.raises(ValueError, match="valid options"):
        generate()


def test_short_answers_allow_only_listed_equivalents():
    quiz = Quiz(questions=[QuizQuestion(
        question="Speed with units?", question_type="short_answer", correct_answer="9 km/h",
        accepted_answers=["9 kilometres per hour", "9km/h"], explanation="18 divided by 2.",
        source_pages=[1],
    )])
    for answer in ["9 km/h.", "9km/h", " 9  Kilometres per hour "]:
        assert QuizService.score(quiz, {0: answer}).score == 1
    for answer in ["", "9", "-9 km/h", "9 m/s", "maybe 9 km/h"]:
        assert QuizService.score(quiz, {0: answer}).score == 0


def test_quiz_validates_answers_and_calculates_score() -> None:
    quiz = Quiz(
        questions=[
            QuizQuestion(
                question="Which option?",
                question_type="multiple_choice",
                options=["A", "B"],
                correct_answer="A",
                explanation="A is correct.",
                source_pages=[1],
            ),
            QuizQuestion(
                question="Name it.",
                question_type="short_answer",
                correct_answer="virtual memory",
                explanation="It manages memory.",
                source_pages=[3],
            ),
        ]
    )

    score = QuizService.score(quiz, {0: "A", 1: "Virtual   Memory"})

    assert score.score == 2
    assert score.total == 2
    assert score.percentage == 100
    assert score.correct_answers == [0, 1]


def test_quiz_rejects_invalid_multiple_choice_output() -> None:
    with pytest.raises(ValueError, match="valid options"):
        QuizService(
            FakeClient(
                '{"questions":[{"question":"Q","question_type":"multiple_choice",'
                '"options":["A","B"],"correct_answer":"C","explanation":"E",'
                '"difficulty":"easy","source_pages":[1]}]}'
            )
        ).generate(["[Document page 1]\nNotes"], 1)


def test_quiz_rejects_wrong_question_count() -> None:
    with pytest.raises(ValueError, match="exactly 2 questions"):
        QuizService(
            FakeClient(
                '{"questions":[{"question":"Q","question_type":"short_answer",'
                '"options":[],"correct_answer":"A","explanation":"E",'
                '"difficulty":"easy","source_pages":[1]}]}'
            )
        ).generate(["[Document page 1]\nNotes"], 2)


def test_quiz_rejects_options_for_short_answer() -> None:
    with pytest.raises(ValueError, match="must not include options"):
        QuizService(
            FakeClient(
                '{"questions":[{"question":"Q","question_type":"short_answer",'
                '"options":["A"],"correct_answer":"A","explanation":"E",'
                '"difficulty":"easy","source_pages":[1]}]}'
            )
        ).generate(["[Document page 1]\nNotes"], 1)
