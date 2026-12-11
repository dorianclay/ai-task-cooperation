"""Enforce a request-wide reasoning budget across Inkling's typed blocks."""

import torch
import triton
import triton.language as tl
from vllm.tokenizers import cached_tokenizer_from_config
from vllm.v1.worker.gpu.sample.logits_processor.interface import LogitsProcessor


@triton.jit
def _later_marker(left, right):
    return tl.maximum(left, right)


@triton.jit
def _limit_reasoning(
    logits, slots, budgets, tokens, prompt_lengths, total_lengths,
    logit_stride: tl.constexpr, token_stride: tl.constexpr, block: tl.constexpr,
    thinking_id: tl.constexpr, end_id: tl.constexpr, stop_id: tl.constexpr,
):
    row = tl.program_id(0)
    slot = tl.load(slots + row)
    budget = tl.load(budgets + slot)
    if budget < 0:
        return

    prompt_len = tl.load(prompt_lengths + slot)
    generated_len = tl.load(total_lengths + slot) - prompt_len
    positions = tl.arange(0, block)
    valid = positions < generated_len
    output = tl.load(tokens + slot * token_stride + prompt_len + positions, valid, -1)
    starts = output == thinking_id
    ends = (output == end_id) | (output == stop_id)
    # Number markers by position, then use the low bit to indicate a thinking block.
    markers = tl.where(starts | ends, 2 * (positions + 1) + starts.to(tl.int32), 0)
    latest = tl.associative_scan(markers, 0, _later_marker)
    spent = tl.sum((valid & ((latest & 1) != 0) & ~starts).to(tl.int32), 0)
    if spent >= budget:
        tl.store(logits + row * logit_stride + thinking_id, -float("inf"))
        if (tl.max(markers, 0) & 1) != 0:
            tl.store(logits + row * logit_stride + end_id, 1.0e9)


class InklingReasoningBudget(LogitsProcessor):
    def __init__(self, vllm_config, req_states):
        if vllm_config.speculative_config is not None:
            raise ValueError("The Inkling reasoning cap requires committed tokens without speculative decoding")
        self.state = req_states
        self.budgets = torch.full((req_states.max_num_reqs,), -1, dtype=torch.int32, device=req_states.device)
        self.block = triton.next_power_of_2(vllm_config.model_config.max_model_len)
        vocab = cached_tokenizer_from_config(vllm_config.model_config).get_vocab()
        self.thinking_id = vocab["<|content_thinking|>"]
        self.end_id = vocab["<|end_message|>"]
        self.stop_id = vocab["<|content_model_end_sampling|>"]

    def add_request(self, req_idx, sampling_params):
        budget = sampling_params.thinking_token_budget
        self.budgets[req_idx] = -1 if budget is None else budget
        return budget is not None

    def apply(self, logits, ctx):
        tokens = self.state.all_token_ids.gpu
        _limit_reasoning[(logits.shape[0],)](
            logits, ctx.expanded_idx_mapping, self.budgets, tokens,
            self.state.prompt_len.gpu, self.state.total_len.gpu,
            logits.stride(0), tokens.stride(0), self.block,
            self.thinking_id, self.end_id, self.stop_id,
        )
        return logits
