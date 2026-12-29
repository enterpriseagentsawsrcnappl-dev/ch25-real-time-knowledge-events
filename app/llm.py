"""Answer-composition adapter. OfflineComposer is deterministic and needs no model; the agent only uses it
to phrase the answer from cited rules. BedrockComposer calls Amazon Bedrock (Converse) when
EVENTS_MODEL_PROVIDER=bedrock. The Bedrock branch is not exercised by the tests (no AWS credentials in CI)."""

from __future__ import annotations

from typing import Protocol

from app.config import Settings


class Composer(Protocol):
    name: str

    def phrase(self, question: str, rule_title: str, rule_excerpt: str) -> str: ...


class OfflineComposer:
    name = "offline-template-v1"

    def phrase(self, question: str, rule_title: str, rule_excerpt: str) -> str:
        return f"{rule_title}: {rule_excerpt}"


class BedrockComposer:  # pragma: no cover (needs AWS credentials)
    name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_model_id

    def phrase(self, question: str, rule_title: str, rule_excerpt: str) -> str:
        resp = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text": (
                "Answer the question using only this rule. Do not add facts.\n"
                f"Rule: {rule_title}: {rule_excerpt}\nQuestion: {question}")}]}],
            inferenceConfig={"maxTokens": 200, "temperature": 0},
        )
        return resp["output"]["message"]["content"][0]["text"].strip()


def build_composer(settings: Settings) -> Composer:
    return BedrockComposer(settings) if settings.model_provider == "bedrock" else OfflineComposer()
