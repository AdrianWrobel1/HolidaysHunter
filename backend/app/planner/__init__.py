"""AI Trip Planner.

Flow: natural-language wish -> structured, validated criteria (Gemini, with a
rule-based fallback) -> deterministic selection and ranking of real offers
from the database -> explanation (Gemini, guarded against invented numbers,
with a deterministic fallback).

The model never picks offers and never produces prices: it only translates the
wish into filters and puts already-computed facts into words.
"""
