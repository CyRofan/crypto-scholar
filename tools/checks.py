"""Backward-compatible facade re-exporting deterministic checks from tools/crypto_checks."""

from crypto_checks import *  # noqa: F401, F403
from crypto_checks import (  # noqa: F401
    _check_game_hop,
    _check_game_sweep,
    _extract_braced,
    _format_prob,
    _is_prime,
    _log2_ratio,
    _nonneg_float,
    _parse_concrete_num,
    _parse_poly,
    _parse_prob,
    _poly_add,
    _poly_deficit,
    _poly_format,
    _poly_mul,
    _pos_float,
    _pos_int_expr,
    _strip_formal_comments,
    _strip_tex_comments,
    _try_concrete_or_poly,
    _two_adicity,
)
