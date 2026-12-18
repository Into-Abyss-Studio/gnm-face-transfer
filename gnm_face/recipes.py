"""Editable expression recipes. Names correspond to the GNM v4 OpenXR model."""

import json
import math


def parse_pose(raw, order, supported):
    """Accept a single mapper output vector or named channels. Never evaluate code."""

    def no_duplicates(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("The pose contains duplicate channel names.")
        return dict(pairs)

    try:
        pose = json.loads(raw, object_pairs_hook=no_duplicates)
    except (json.JSONDecodeError, RecursionError) as err:
        raise ValueError(
            "Paste a JSON object of channel weights or one array of 68 values."
        ) from err
    if isinstance(pose, list):
        if len(pose) != len(order):
            raise ValueError("Expected exactly 68 GNM v4 OpenXR values, one frame.")
        pose = dict(zip(order, pose))
    if not isinstance(pose, dict):
        raise ValueError("Expected a named object or an array of 68 numbers.")
    result = {}
    ignored = []
    for name, value in pose.items():
        if name not in order:
            raise ValueError("Unknown GNM channel " + name[:50])
        if type(value) not in (float, int) or not 0 <= value <= 1 or not math.isfinite(value):
            raise ValueError("Expected a number between 0 and 1 for " + name)
        if value and name in supported:
            result[name] = value
        elif value:
            ignored.append(name)
    if not result:
        raise ValueError("No active skin channels. Gaze and tongue are not transferred.")
    return result, ignored


def pair(name, weight):
    return {name + "_l": weight, name + "_r": weight}


PRESETS = {
    "Smile": {**pair("lip_corner_puller", 0.83), **pair("cheek_raiser", 0.33)},
    "Smirk.L": {"lip_corner_puller_l": 0.88, "dimpler_l": 0.35, "outer_brow_raiser_l": 0.55},
    "Smirk.R": {"lip_corner_puller_r": 0.88, "dimpler_r": 0.35, "outer_brow_raiser_r": 0.55},
    "Frown": {
        **pair("lip_corner_depressor", 0.88),
        **pair("inner_brow_raiser", 0.7),
        "chin_raiser_b": 0.23,
    },
    "Surprise": {
        **pair("outer_brow_raiser", 0.89),
        **pair("inner_brow_raiser", 0.65),
        **pair("upper_lid_raiser", 0.48),
        "jaw_drop": 0.68,
    },
    "Focus": {
        **pair("brow_lowerer", 0.92),
        **pair("lid_tightener", 0.34),
        **pair("lip_pressor", 0.32),
    },
    "Pucker": {**pair("lip_pucker", 0.8), **pair("lip_tightener", 0.18)},
    "Blink": pair("eyes_closed", 1.0),
    "Jaw open": {"jaw_drop": 0.83},
    "Cheek puff": pair("cheek_puff", 0.9),
}
STARTER = (
    "eyes_closed_l",
    "eyes_closed_r",
    "inner_brow_raiser_l",
    "inner_brow_raiser_r",
    "outer_brow_raiser_l",
    "outer_brow_raiser_r",
    "brow_lowerer_l",
    "brow_lowerer_r",
    "jaw_drop",
    "lip_corner_puller_l",
    "lip_corner_puller_r",
    "lip_corner_depressor_l",
    "lip_corner_depressor_r",
    "lip_pucker_l",
    "lip_pucker_r",
)


def recipes(pack, single, names):
    if pack == "ONE":
        if single in PRESETS:
            return {single: PRESETS[single]}
        if single not in names:
            raise ValueError("Choose an expression.")
        return {single: {single: 1.0}}
    result = dict(PRESETS) if pack in ("POSES", "ALL") else {}
    if pack in ("CONTROLS", "ALL", "STARTER"):
        for name in STARTER if pack == "STARTER" else names:
            result[name] = {name: 1.0}
    if not result:
        raise ValueError("Select a key set.")
    return result
