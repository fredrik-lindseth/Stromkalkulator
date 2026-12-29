"""Satsene for 2026, til tester som regner etter dem.

Integrasjonen har bare oppslag på dato. Testene her er fra 2026 og trenger ett
fast tall å regne videre med. Terskelen står som tall med vilje, så den også
kontrollerer oppslaget.
"""

from __future__ import annotations

from datetime import date

from custom_components.stromkalkulator import const

DATO_2026 = date(2026, 1, 1)
STROMSTOTTE_LEVEL = 0.9625  # 77 øre eks. mva x 1,25


def compute_energiledd_inkl_mva(energiledd_eks_mva: float, avgiftssone: str) -> float:
    return const.compute_energiledd_inkl_mva_ved(energiledd_eks_mva, avgiftssone, DATO_2026)


def get_norgespris_inkl_mva(avgiftssone: str) -> float | None:
    return const.get_norgespris_inkl_mva_ved(avgiftssone, DATO_2026)


def get_stromstotte_terskel(avgiftssone: str) -> float:
    return const.get_stromstotte_terskel_ved(avgiftssone, DATO_2026)
