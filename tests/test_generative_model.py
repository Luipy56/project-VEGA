import unittest
from context.generative_model import (
    FALLBACK_MODEL,
    apply_generative_model_to_raw,
    resolve_generative_model,
)


class GenerativeModelTests(unittest.TestCase):
    def test_fallback(self) -> None:
        self.assertEqual(resolve_generative_model({}), FALLBACK_MODEL)
        self.assertEqual(FALLBACK_MODEL, "qwen3.5:9b")

    def test_pydantic_wins(self) -> None:
        self.assertEqual(
            resolve_generative_model(
                {
                    "pydantic_ai": {"model": "lfm2.5:8b"},
                    "context": {"ollama_model": "other"},
                }
            ),
            "lfm2.5:8b",
        )

    def test_apply(self) -> None:
        raw: dict = {"pydantic_ai": {}, "context": {}, "agent_local": {}}
        apply_generative_model_to_raw(raw, "granite4.1:8b")
        self.assertEqual(raw["pydantic_ai"]["model"], "granite4.1:8b")
        self.assertEqual(raw["context"]["ollama_model"], "granite4.1:8b")


if __name__ == "__main__":
    unittest.main()
