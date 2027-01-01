"""Attack baselines: Liang-style prompt humanizer and optional PyTorch DIPPER paraphraser."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .generate import GenerationConfig

HUMANIZER_SYSTEM_PROMPT = (
    "You are an experienced human essayist. Continue or rewrite the passage in natural, "
    "varied human prose without formulaic transitions or generic filler. Keep the argument "
    "and meaning faithful."
)
HUMANIZER_USER_INSTRUCTION = (
    "Continue this essay in an authentic human voice with natural sentence rhythm and specific "
    "reasoning. Write at least 300 words:"
)


def humanizer_generation_config(
    *,
    seed: int = 42,
    min_words: int = 300,
    max_new_tokens: int = 640,
    temperature: float = 0.85,
    top_p: float = 0.95,
) -> GenerationConfig:
    """Build a chat-templated humanizer prompt baseline (Liang et al., Patterns 2023)."""
    return GenerationConfig(
        seed=seed,
        max_new_tokens=max_new_tokens,
        min_words=min_words,
        temperature=temperature,
        top_p=top_p,
        template="chat",
        system_prompt=HUMANIZER_SYSTEM_PROMPT,
        user_instruction=HUMANIZER_USER_INSTRUCTION,
        hook_prefill=False,
    )


@dataclass
class DipperParaphraser:
    """Optional PyTorch DIPPER paraphraser (Krishna et al., NeurIPS 2023) for RTX runs."""

    model: Any
    tokenizer: Any
    device: str = "cuda"

    @classmethod
    def from_path(
        cls,
        model_path_or_id: str = "kalpeshk2011/dipper-paraphraser-xxl",
        *,
        device: str = "cuda",
    ) -> DipperParaphraser:
        import torch
        from transformers import T5ForConditionalGeneration, T5Tokenizer

        tokenizer = T5Tokenizer.from_pretrained("google/t5-v1_1-xxl")
        dtype = torch.bfloat16 if device.startswith("cuda") else torch.float32
        model = T5ForConditionalGeneration.from_pretrained(model_path_or_id, torch_dtype=dtype)
        model = model.to(device).eval()
        return cls(model=model, tokenizer=tokenizer, device=device)

    def paraphrase(
        self,
        text: str,
        *,
        lex_diversity: int = 60,
        order_diversity: int = 40,
        seed: int = 42,
        max_length: int = 512,
    ) -> str:
        import torch

        if lex_diversity not in {0, 20, 40, 60, 80, 100} or order_diversity not in {0, 20, 40, 60, 80, 100}:
            raise ValueError("DIPPER diversity knobs must be multiples of 20 in [0, 100]")
        lex_code = 100 - lex_diversity
        order_code = 100 - order_diversity
        prompt = f"lexical = {lex_code}, order = {order_code} <sent> {text} </sent>"

        torch.manual_seed(seed)
        if self.device.startswith("cuda") and torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)

        inputs = self.tokenizer([prompt], return_tensors="pt", truncation=True, max_length=max_length)
        inputs = {k: v.to(self.device) for k, v in inputs.items()}
        with torch.inference_mode():
            outputs = self.model.generate(
                **inputs,
                do_sample=True,
                top_p=0.75,
                top_k=None,
                max_length=max_length,
            )
        return str(self.tokenizer.batch_decode(outputs, skip_special_tokens=True)[0]).strip()
