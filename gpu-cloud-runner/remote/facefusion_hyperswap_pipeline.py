#!/usr/bin/env python3
"""Standalone FaceFusion 3.x HyperSwap 256 face restoration worker for GPU cloud."""

import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import minimax_h3_installer as installer

emit_progress = installer.emit_progress

FACEFUSION_REPO_URL = "https://github.com/facefusion/facefusion.git"
DEFAULT_FACEFUSION_DIR = "/workspace/facefusion"

SWAPPER_MODELS = ("hyperswap_1a_256", "hyperswap_1b_256", "hyperswap_1c_256")
PIXEL_BOOSTS = ("256x256", "512x512", "768x768", "1024x1024")
ENHANCER_MODELS = ("none", "gfpgan_1.4", "gpen_bfr_512", "gpen_bfr_1024", "codeformer", "restoreformer_plus_plus")
OCCLUDER_MODELS = ("none", "xseg_1", "xseg_2", "xseg_3")
IDENTITY_MODES = ("auto", "multi", "single")
FACE_SELECTOR_ORDER = "left-right"
MAX_SOURCE_IMAGES = 9
DEFAULT_MATCH_THRESHOLD = 0.72
DEFAULT_SAME_PERSON_THRESHOLD = 0.28
DEFAULT_VIDEO_CLUSTER_THRESHOLD = 0.58
DEFAULT_REFERENCE_FACE_DISTANCE = 0.40
DEFAULT_FACE_DETECTOR_MODEL = "many"
DEFAULT_FACE_DETECTOR_SCORE = 0.25
DEFAULT_FACE_LANDMARKER_SCORE = 0.35
DEFAULT_FACE_TRACKER_SCORE = 0.20
DEFAULT_TARGET_FRAME_AMOUNT = 4
DEFAULT_EXTREME_PROFILE_YAW = 1.05
DEFAULT_ENHANCER_MODEL = "gpen_bfr_512"
DEFAULT_ENHANCER_BLEND = 65
DEFAULT_SAMPLE_FRAMES = 30

ONNXRUNTIME_BY_CUDA_MAJOR = {
    13: ("onnxruntime-gpu", "1.31.0"),
    12: ("onnxruntime-gpu", "1.24.4"),
}
ONNXRUNTIME_CPU_FALLBACK = ("onnxruntime", "1.31.0")


_SCAN_FACES_HELPER_CODE = r"""
import inspect
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np


def _l2_normalize(vec):
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        return None
    return (arr / norm).tolist()


def _extract_embedding(face):
    for attr in ("normed_embedding", "embedding_norm", "embedding"):
        val = getattr(face, attr, None)
        if val is not None:
            normed = _l2_normalize(val)
            if normed is not None:
                return normed
    return None


def _extract_bbox(face):
    bbox = getattr(face, "bounding_box", None)
    if bbox is None:
        bbox = getattr(face, "bbox", None)
    if bbox is None:
        return [0.0, 0.0, 0.0, 0.0]
    arr = np.asarray(bbox, dtype=np.float32).reshape(-1)
    if arr.size < 4:
        return [0.0, 0.0, 0.0, 0.0]
    return [float(arr[0]), float(arr[1]), float(arr[2]), float(arr[3])]


def _extract_score(face):
    scores = getattr(face, "score_set", None)
    if isinstance(scores, dict):
        for key in ("detector", "landmarker"):
            if key in scores and scores[key] is not None:
                return float(scores[key])
    score = getattr(face, "score", None)
    return float(score) if score is not None else 1.0


def _extract_yaw_ratio(face):
    # Estimate horizontal profile yaw from 5-point landmarks (0=front, ~0.5-0.7=3/4, >=1.05=~80-90 deg profile).
    lm_set = getattr(face, "landmark_set", None)
    pts = None
    if isinstance(lm_set, dict):
        for key in ("5/68", "5"):
            if lm_set.get(key) is not None:
                pts = lm_set.get(key)
                break
    if pts is None:
        pts = getattr(face, "kps", None)
    if pts is None:
        return None
    arr = np.asarray(pts, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[0] < 3 or arr.shape[1] < 2:
        return None
    eye_left_x = float(min(arr[0, 0], arr[1, 0]))
    eye_right_x = float(max(arr[0, 0], arr[1, 0]))
    nose_x = float(arr[2, 0])
    eye_mid_x = 0.5 * (eye_left_x + eye_right_x)
    half_span = max(1.0, 0.5 * (eye_right_x - eye_left_x))
    return round(abs(nose_x - eye_mid_x) / half_span, 4)


def _init_facefusion(
    facefusion_dir,
    providers,
    order,
    detector_model="many",
    detector_score=0.25,
    landmarker_score=0.35,
):
    sys.path.insert(0, str(facefusion_dir))
    from facefusion import state_manager

    face_module = None
    for mod_name in ("face_creator", "face_analyser"):
        try:
            face_module = __import__(f"facefusion.{mod_name}", fromlist=["get_many_faces"])
            if hasattr(face_module, "get_many_faces"):
                break
        except ImportError:
            continue
    if face_module is None:
        raise ImportError(
            "Không tìm thấy facefusion.face_creator hoặc facefusion.face_analyser trong "
            f"{facefusion_dir}"
        )

    init_ok = False
    parse_argv = [
        "headless-run",
        "--execution-providers",
        *providers,
        "--face-selector-order",
        order,
        "--face-detector-model",
        str(detector_model),
        "--face-detector-score",
        f"{float(detector_score):.2f}",
        "--face-landmarker-score",
        f"{float(landmarker_score):.2f}",
    ]
    try:
        from facefusion import args as ff_args, program as ff_program
        parser = ff_program.create_program()
        parsed = parser.parse_args(parse_argv)
        if hasattr(ff_args, "apply_args"):
            ff_args.apply_args(vars(parsed), state_manager.init_item)
            init_ok = True
    except Exception:
        init_ok = False

    if not init_ok:
        try:
            from facefusion import core as ff_core, program as ff_program
            parser = ff_program.create_program()
            parsed = parser.parse_args(parse_argv)
            if hasattr(ff_core, "apply_args"):
                ff_core.apply_args(vars(parsed), state_manager.init_item)
                init_ok = True
        except Exception:
            init_ok = False

    if not init_ok:
        defaults = {
            "execution_providers": providers,
            "execution_device_id": "0",
            "execution_device_ids": [0],
            "execution_thread_count": 4,
            "download_providers": ["github", "huggingface"],
            "download_scope": "lite",
            "log_level": "info",
            "face_detector_model": str(detector_model),
            "face_detector_size": "640x640",
            "face_detector_margin": [0, 0, 0, 0],
            "face_detector_angles": [0],
            "face_detector_score": float(detector_score),
            "face_landmarker_model": "2dfan4",
            "face_landmarker_score": float(landmarker_score),
            "face_selector_mode": "reference",
            "face_selector_order": order,
            "face_selector_age_start": None,
            "face_selector_age_end": None,
            "face_selector_gender": None,
            "face_selector_race": None,
            "reference_face_distance": 0.35,
        }
        for key, value in defaults.items():
            state_manager.init_item(key, value)
    else:
        state_manager.set_item("execution_providers", providers)
        state_manager.set_item("face_selector_order", order)
        state_manager.set_item("face_detector_model", str(detector_model))
        state_manager.set_item("face_detector_score", float(detector_score))
        state_manager.set_item("face_landmarker_score", float(landmarker_score))

    try:
        from facefusion import logger as ff_logger
        ff_logger.init(state_manager.get_item("log_level") or "info")
    except Exception:
        pass

    # Ensure detector / landmarker / recognizer / classifier models are downloaded and ready.
    for mod_name in ("face_detector", "face_landmarker", "face_recognizer", "face_classifier", "face_creator", "face_analyser"):
        try:
            mod = __import__(f"facefusion.{mod_name}", fromlist=["pre_check"])
            if hasattr(mod, "pre_check"):
                mod.pre_check()
        except Exception:
            pass

    face_selector = None
    try:
        from facefusion import face_selector as _fs
        face_selector = _fs
    except Exception:
        face_selector = None
    return face_module, face_selector


def _detect_faces_raw(face_analyser, frame):
    sig = inspect.signature(face_analyser.get_many_faces)
    params = list(sig.parameters.keys())
    takes_list = bool(params and params[0].endswith("s"))
    if takes_list:
        result = face_analyser.get_many_faces([frame])
        if isinstance(result, list) and result and isinstance(result[0], list):
            return list(result[0])
        return list(result or [])
    return list(face_analyser.get_many_faces(frame) or [])


def _order_faces(faces, face_selector, order):
    if not faces:
        return []
    if face_selector is not None:
        if hasattr(face_selector, "sort_faces_by_order"):
            try:
                return list(face_selector.sort_faces_by_order(faces, order))
            except Exception:
                pass
        if hasattr(face_selector, "sort_and_filter_faces"):
            try:
                return list(face_selector.sort_and_filter_faces(faces))
            except Exception:
                pass
    if order == "left-right":
        return sorted(faces, key=lambda f: _extract_bbox(f)[0])
    if order == "large-small":
        def _area(f):
            x1, y1, x2, y2 = _extract_bbox(f)
            return max(0.0, x2 - x1) * max(0.0, y2 - y1)
        return sorted(faces, key=_area, reverse=True)
    return list(faces)


def main():
    cfg_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    face_analyser, face_selector = _init_facefusion(
        cfg["facefusion_dir"],
        cfg["execution_providers"],
        cfg["face_selector_order"],
        detector_model=cfg.get("face_detector_model", "many"),
        detector_score=cfg.get("face_detector_score", 0.25),
        landmarker_score=cfg.get("face_landmarker_score", 0.35),
    )

    source_records = []
    for raw_path in cfg["source_paths"]:
        p = Path(raw_path)
        frame = cv2.imread(str(p))
        if frame is None:
            source_records.append({"path": str(p), "name": p.name, "embedding": None, "score": 0.0, "area": 0.0})
            continue
        faces = _detect_faces_raw(face_analyser, frame)
        ordered = _order_faces(faces, face_selector, "large-small")
        chosen = None
        for face in ordered:
            emb = _extract_embedding(face)
            if emb is not None:
                x1, y1, x2, y2 = _extract_bbox(face)
                chosen = {
                    "path": str(p),
                    "name": p.name,
                    "embedding": emb,
                    "score": _extract_score(face),
                    "area": max(0.0, x2 - x1) * max(0.0, y2 - y1),
                }
                break
        if chosen is None:
            source_records.append({"path": str(p), "name": p.name, "embedding": None, "score": 0.0, "area": 0.0})
        else:
            source_records.append(chosen)

    ff_vision = None
    try:
        from facefusion import vision as _ff_vision
        ff_vision = _ff_vision
    except Exception:
        ff_vision = None

    cap = cv2.VideoCapture(str(cfg["video_path"]))
    total_frames = 0
    if ff_vision is not None and hasattr(ff_vision, "count_video_frame_total"):
        try:
            total_frames = int(ff_vision.count_video_frame_total(str(cfg["video_path"])) or 0)
        except Exception:
            total_frames = 0
    if total_frames <= 0 and cap.isOpened():
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if total_frames <= 0 and not cap.isOpened():
        raise RuntimeError(f"Không mở được video để quét khuôn mặt: {cfg['video_path']}")

    sample_count = max(1, int(cfg.get("sample_frames") or 30))
    if total_frames <= 0:
        sample_indices = [0]
    elif total_frames <= sample_count:
        sample_indices = list(range(total_frames))
    else:
        sample_indices = sorted({
            min(total_frames - 1, round(i * (total_frames - 1) / (sample_count - 1)))
            for i in range(sample_count)
        })

    observations = []
    for frame_idx in sample_indices:
        frame = None
        if ff_vision is not None and hasattr(ff_vision, "read_video_frame"):
            try:
                frame = ff_vision.read_video_frame(str(cfg["video_path"]), int(frame_idx))
            except Exception:
                frame = None
        if frame is None and cap.isOpened():
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ok, cap_frame = cap.read()
            if ok and cap_frame is not None:
                frame = cap_frame
        if frame is None:
            continue
        faces = _detect_faces_raw(face_analyser, frame)
        ordered = _order_faces(faces, face_selector, cfg["face_selector_order"])
        for pos, face in enumerate(ordered):
            emb = _extract_embedding(face)
            if emb is None:
                continue
            x1, y1, x2, y2 = _extract_bbox(face)
            observations.append({
                "frame_number": int(frame_idx),
                "face_position": int(pos),
                "embedding": emb,
                "score": _extract_score(face),
                "area": max(0.0, x2 - x1) * max(0.0, y2 - y1),
                "yaw_ratio": _extract_yaw_ratio(face),
            })
    cap.release()

    payload = {
        "total_frames": total_frames,
        "sampled_frames": len(sample_indices),
        "source_records": source_records,
        "observations": observations,
    }
    out_path.write_text(json.dumps(payload), encoding="utf-8")


if __name__ == "__main__":
    main()
"""


def _normalize_vector(vec):
    if not vec:
        return None
    norm = sum(float(x) * float(x) for x in vec) ** 0.5
    if norm <= 1e-12:
        return None
    return [float(x) / norm for x in vec]


def cosine_distance(vec_a, vec_b):
    """Compute cosine distance (1 - cosine_similarity) matching FaceFusion's calc_face_distance."""
    a = _normalize_vector(vec_a)
    b = _normalize_vector(vec_b)
    if a is None or b is None or len(a) != len(b):
        return 1.0
    sim = sum(x * y for x, y in zip(a, b))
    sim = max(-1.0, min(1.0, sim))
    return 1.0 - sim


def average_embeddings(vectors):
    """Average multiple embeddings and return L2-normalized centroid."""
    normed = [_normalize_vector(v) for v in vectors]
    normed = [v for v in normed if v is not None]
    if not normed:
        return None
    dim = len(normed[0])
    acc = [0.0] * dim
    for vec in normed:
        for i in range(dim):
            acc[i] += vec[i]
    return _normalize_vector(acc)


def snap_reference_distance(value):
    """Snap reference_face_distance to FaceFusion's valid 0.05 CLI step within [0.15, 0.90]."""
    clamped = max(0.15, min(0.90, float(value)))
    snapped = round(round(clamped * 20.0) / 20.0, 2)
    return max(0.15, min(0.90, snapped))


def solve_optimal_assignment(cost_matrix):
    """Exact minimum-cost 1-to-1 bipartite assignment (Hungarian algorithm, pure Python)."""
    if not cost_matrix or not cost_matrix[0]:
        return []
    n_rows = len(cost_matrix)
    n_cols = len(cost_matrix[0])
    transposed = n_rows > n_cols
    if transposed:
        mat = [[float(cost_matrix[r][c]) for r in range(n_rows)] for c in range(n_cols)]
        n, m = n_cols, n_rows
    else:
        mat = [[float(cost_matrix[r][c]) for c in range(n_cols)] for r in range(n_rows)]
        n, m = n_rows, n_cols

    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)

    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = mat[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    pairs = []
    for j in range(1, m + 1):
        if p[j] > 0:
            row_idx = p[j] - 1
            col_idx = j - 1
            if transposed:
                pairs.append((col_idx, row_idx))
            else:
                pairs.append((row_idx, col_idx))
    pairs.sort(key=lambda item: item[0])
    return pairs


def build_source_identities(source_records, *, identity_mode="auto", same_person_threshold=DEFAULT_SAME_PERSON_THRESHOLD):
    """Group source portrait embeddings into distinct character identities and skip non-face images."""
    if identity_mode not in IDENTITY_MODES:
        raise ValueError(f"identity_mode không hợp lệ: {identity_mode}")
    groups = []
    skipped_no_face = []

    for rec in source_records:
        emb = _normalize_vector(rec.get("embedding"))
        if emb is None:
            skipped_no_face.append({"path": rec["path"], "name": rec["name"], "reason": "no_face_detected"})
            continue

        if identity_mode == "multi" or not groups:
            groups.append({
                "source_paths": [rec["path"]],
                "source_names": [rec["name"]],
                "embeddings": [emb],
                "embedding": emb,
            })
            continue

        # In auto mode, merge portraits whose embedding distance is strictly within same_person_threshold.
        best_idx = -1
        best_dist = float("inf")
        for idx, grp in enumerate(groups):
            dist = cosine_distance(emb, grp["embedding"])
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
        if best_idx >= 0 and best_dist <= float(same_person_threshold):
            grp = groups[best_idx]
            grp["source_paths"].append(rec["path"])
            grp["source_names"].append(rec["name"])
            grp["embeddings"].append(emb)
            grp["embedding"] = average_embeddings(grp["embeddings"])
        else:
            groups.append({
                "source_paths": [rec["path"]],
                "source_names": [rec["name"]],
                "embeddings": [emb],
                "embedding": emb,
            })

    for idx, grp in enumerate(groups, 1):
        grp["identity_index"] = idx
        grp["label"] = grp["source_names"][0] if len(grp["source_names"]) == 1 else "+".join(grp["source_names"])
        grp.pop("embeddings", None)
    return groups, skipped_no_face


def cluster_video_faces(observations, *, cluster_threshold=DEFAULT_VIDEO_CLUSTER_THRESHOLD):
    """Cluster detected faces across sampled video frames into distinct character tracks."""
    clusters = []
    for obs in observations:
        emb = _normalize_vector(obs.get("embedding"))
        if emb is None:
            continue
        best_idx = -1
        best_dist = float("inf")
        for idx, cl in enumerate(clusters):
            dist = cosine_distance(emb, cl["centroid"])
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
        if best_idx >= 0 and best_dist <= float(cluster_threshold):
            cl = clusters[best_idx]
            cl["members"].append({**obs, "embedding": emb})
            cl["centroid"] = average_embeddings([m["embedding"] for m in cl["members"]])
        else:
            clusters.append({
                "members": [{**obs, "embedding": emb}],
                "centroid": emb,
            })

    result = []
    for raw_idx, cl in enumerate(clusters):
        centroid = cl["centroid"]
        members = cl["members"]
        max_area = max((float(m.get("area") or 0.0) for m in members), default=1.0) or 1.0
        best_anchor = None
        best_anchor_score = -1.0
        for member in members:
            dist_to_center = cosine_distance(member["embedding"], centroid)
            det_score = max(0.0, min(1.0, float(member.get("score") or 1.0)))
            area_norm = max(0.0, min(1.0, float(member.get("area") or 0.0) / max_area))
            yaw = member.get("yaw_ratio")
            frontality = max(0.0, 1.0 - min(1.5, float(yaw)) / 1.5) if yaw is not None else 0.5
            anchor_score = (1.0 - dist_to_center) * 0.40 + det_score * 0.25 + area_norm * 0.20 + frontality * 0.15
            if anchor_score > best_anchor_score:
                best_anchor_score = anchor_score
                best_anchor = member
        yaw_values = sorted(float(m["yaw_ratio"]) for m in members if m.get("yaw_ratio") is not None)
        best_yaw = round(yaw_values[max(0, len(yaw_values) // 5)], 4) if yaw_values else None
        median_yaw = round(yaw_values[len(yaw_values) // 2], 4) if yaw_values else None
        result.append({
            "cluster_id": raw_idx,
            "centroid": centroid,
            "occurrences": len(members),
            "anchor_frame": int(best_anchor["frame_number"]),
            "anchor_position": int(best_anchor["face_position"]),
            "anchor_area": round(float(best_anchor.get("area") or 0.0), 1),
            "anchor_score": round(float(best_anchor.get("score") or 1.0), 4),
            "best_yaw_ratio": best_yaw,
            "median_yaw_ratio": median_yaw,
        })

    result.sort(key=lambda item: (-item["occurrences"], -item["anchor_area"], item["anchor_frame"]))
    for new_id, item in enumerate(result):
        item["cluster_id"] = new_id
    return result


def plan_identity_passes(
    source_records,
    observations,
    *,
    identity_mode="auto",
    match_threshold=DEFAULT_MATCH_THRESHOLD,
    base_reference_distance=DEFAULT_REFERENCE_FACE_DISTANCE,
    same_person_threshold=DEFAULT_SAME_PERSON_THRESHOLD,
    cluster_threshold=DEFAULT_VIDEO_CLUSTER_THRESHOLD,
    skip_extreme_profile=True,
    extreme_profile_yaw=DEFAULT_EXTREME_PROFILE_YAW,
):
    """Build an optimal 1-to-1 sequential FaceFusion swap plan mapping each character A->A, B->B, ..."""
    groups, skipped_no_face = build_source_identities(
        source_records,
        identity_mode=identity_mode,
        same_person_threshold=same_person_threshold,
    )
    clusters = cluster_video_faces(observations, cluster_threshold=cluster_threshold)

    passes = []
    unmatched_sources = []
    skipped_extreme_profile = []
    if groups and clusters:
        cost_matrix = [
            [cosine_distance(grp["embedding"], cl["centroid"]) for cl in clusters]
            for grp in groups
        ]
        assignments = solve_optimal_assignment(cost_matrix)
        matched_pairs = []
        matched_cluster_ids = set()
        assigned_group_indices = set()
        for grp_idx, cl_idx in assignments:
            dist = cost_matrix[grp_idx][cl_idx]
            grp = groups[grp_idx]
            cl = clusters[cl_idx]
            if dist > float(match_threshold):
                unmatched_sources.append({
                    "label": grp["label"],
                    "source_names": grp["source_names"],
                    "closest_distance": round(dist, 4),
                    "reason": f"distance_exceeds_threshold ({dist:.3f} > {float(match_threshold):.2f})",
                })
                continue
            assigned_group_indices.add(grp_idx)
            matched_cluster_ids.add(cl["cluster_id"])
            matched_pairs.append((grp_idx, cl_idx, dist))

        for grp_idx, cl_idx, dist in matched_pairs:
            grp = groups[grp_idx]
            cl = clusters[cl_idx]
            best_yaw = cl.get("best_yaw_ratio")
            if skip_extreme_profile and best_yaw is not None and best_yaw >= float(extreme_profile_yaw):
                skipped_extreme_profile.append({
                    "label": grp["label"],
                    "source_names": grp["source_names"],
                    "cluster_id": cl["cluster_id"],
                    "best_yaw_ratio": best_yaw,
                    "median_yaw_ratio": cl.get("median_yaw_ratio"),
                    "match_distance": round(dist, 4),
                    "reason": f"extreme_side_profile_only (yaw={best_yaw:.2f} >= {float(extreme_profile_yaw):.2f})",
                })
                continue
            # Only guard against genuinely distinct other characters (other matched characters, or
            # unmatched bystander clusters clearly unrelated to this pass's source portrait).
            # Never let a side-profile sub-cluster of the same character crush reference_face_distance.
            other_dists = []
            for other in clusters:
                if other["cluster_id"] == cl["cluster_id"]:
                    continue
                is_other_matched = other["cluster_id"] in matched_cluster_ids
                dist_to_cluster = cosine_distance(cl["centroid"], other["centroid"])
                dist_to_source = cosine_distance(grp["embedding"], other["centroid"])
                if is_other_matched or (dist_to_source > 0.65 and dist_to_cluster > float(cluster_threshold)):
                    other_dists.append(dist_to_cluster)
            nearest_other = min(other_dists) if other_dists else None
            effective_dist = snap_reference_distance(base_reference_distance)
            if nearest_other is not None:
                # FaceFusion compares (1 - dot(a, b)) / 2.0 < reference_face_distance (interp [0, 2] -> [0, 1]).
                ff_other_dist = nearest_other / 2.0
                safe_cap = snap_reference_distance(max(0.20, ff_other_dist * 0.82))
                effective_dist = min(effective_dist, safe_cap)

            passes.append({
                "pass_index": len(passes) + 1,
                "label": grp["label"],
                "source_paths": list(grp["source_paths"]),
                "source_names": list(grp["source_names"]),
                "cluster_id": cl["cluster_id"],
                "reference_frame_number": cl["anchor_frame"],
                "reference_face_position": cl["anchor_position"],
                "reference_face_distance": effective_dist,
                "match_distance": round(dist, 4),
                "cluster_occurrences": cl["occurrences"],
                "best_yaw_ratio": best_yaw,
                "nearest_other_cluster_distance": round(nearest_other, 4) if nearest_other is not None else None,
            })

        for grp_idx, grp in enumerate(groups):
            if grp_idx in assigned_group_indices:
                continue
            already = any(u["label"] == grp["label"] for u in unmatched_sources)
            if not already:
                best_d = min(cost_matrix[grp_idx])
                unmatched_sources.append({
                    "label": grp["label"],
                    "source_names": grp["source_names"],
                    "closest_distance": round(best_d, 4),
                    "reason": "no_unclaimed_video_character",
                })
    else:
        for grp in groups:
            unmatched_sources.append({
                "label": grp["label"],
                "source_names": grp["source_names"],
                "closest_distance": None,
                "reason": "no_faces_detected_in_video",
            })

    return {
        "identity_mode": identity_mode,
        "face_selector_order": FACE_SELECTOR_ORDER,
        "match_threshold": float(match_threshold),
        "skip_extreme_profile": bool(skip_extreme_profile),
        "video_clusters_detected": len(clusters),
        "source_identities_detected": len(groups),
        "passes": passes,
        "skipped_no_face": skipped_no_face,
        "skipped_extreme_profile": skipped_extreme_profile,
        "unmatched_sources": unmatched_sources,
    }


def scan_video_and_sources(
    runtime,
    *,
    source_paths,
    video_path,
    sample_frames=DEFAULT_SAMPLE_FRAMES,
    face_selector_order=FACE_SELECTOR_ORDER,
    face_detector_model=DEFAULT_FACE_DETECTOR_MODEL,
    face_detector_score=DEFAULT_FACE_DETECTOR_SCORE,
    face_landmarker_score=DEFAULT_FACE_LANDMARKER_SCORE,
):
    """Run FaceFusion's own ONNX face detector + ArcFace recognizer inside its venv to extract embeddings."""
    with tempfile.TemporaryDirectory(prefix="ff-scan-") as tmp:
        tmp_dir = Path(tmp)
        helper_py = tmp_dir / "scan_faces.py"
        cfg_json = tmp_dir / "scan_cfg.json"
        out_json = tmp_dir / "scan_out.json"
        helper_py.write_text(_SCAN_FACES_HELPER_CODE, encoding="utf-8")
        cfg_json.write_text(
            json.dumps({
                "facefusion_dir": str(runtime["facefusion_dir"]),
                "execution_providers": list(runtime["execution_providers"]),
                "face_selector_order": face_selector_order,
                "face_detector_model": str(face_detector_model),
                "face_detector_score": float(face_detector_score),
                "face_landmarker_score": float(face_landmarker_score),
                "source_paths": [str(p) for p in source_paths],
                "video_path": str(video_path),
                "sample_frames": int(sample_frames),
            }),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [str(runtime["venv_python"]), str(helper_py), str(cfg_json), str(out_json)],
            cwd=str(runtime["facefusion_dir"]),
            env=runtime["env"],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if proc.returncode != 0 or not out_json.is_file():
            tail = (proc.stderr or proc.stdout or "")[-2000:]
            raise RuntimeError(f"Quét nhận dạng khuôn mặt FaceFusion thất bại (exit {proc.returncode}).\n{tail}")
        return json.loads(out_json.read_text(encoding="utf-8"))


def probe_video_metrics(path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-of",
            "json",
            "-show_entries",
            "stream=codec_type,width,height,avg_frame_rate,r_frame_rate,nb_frames,duration:format=duration",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    streams = payload.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video or not video.get("width") or not video.get("height"):
        raise ValueError(f"Không đọc được video: {Path(path).name}")

    fps_raw = "24/1"
    fps_val = 24.0
    for rate in (video.get("avg_frame_rate"), video.get("r_frame_rate")):
        if rate and rate not in {"N/A", "0/0"} and Fraction(rate) > 0:
            fps_raw = rate
            fps_val = round(float(Fraction(rate)), 3)
            break

    duration_raw = video.get("duration") or payload.get("format", {}).get("duration")
    duration_seconds = round(float(duration_raw), 3) if duration_raw and duration_raw != "N/A" else 0.0
    nb_frames_raw = str(video.get("nb_frames") or "")
    frame_count = int(nb_frames_raw) if nb_frames_raw.isdecimal() else round(duration_seconds * fps_val)
    return {
        "width": int(video["width"]),
        "height": int(video["height"]),
        "fps": fps_val,
        "fps_raw": fps_raw,
        "frame_count": frame_count,
        "duration_seconds": duration_seconds,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def detect_gpu_and_cuda_major(host_python=sys.executable):
    """Detect NVIDIA GPU name, driver version, and installed CUDA runtime major version (12 vs 13)."""
    gpu_name = ""
    driver_version = ""
    driver_cuda_major = 0
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                text=True,
                timeout=10,
            ).splitlines()
            if out:
                parts = [item.strip() for item in out[0].split(",")]
                gpu_name = parts[0] if parts else ""
                driver_version = parts[1] if len(parts) > 1 else ""
        except Exception:
            pass
        try:
            smi_text = subprocess.check_output(["nvidia-smi"], text=True, timeout=10)
            match = re.search(r"CUDA Version:\s*(\d+)\.(\d+)", smi_text)
            if match:
                driver_cuda_major = int(match.group(1))
        except Exception:
            pass

    runtime_cuda_major = 0
    try:
        probe = subprocess.run(
            [
                str(host_python),
                "-c",
                "import torch; print(torch.version.cuda or '')",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if probe.returncode == 0:
            match = re.match(r"^(\d+)\.", probe.stdout.strip())
            if match:
                runtime_cuda_major = int(match.group(1))
    except Exception:
        pass

    if not runtime_cuda_major:
        cuda_lib = Path("/usr/local/cuda/lib64")
        if cuda_lib.is_dir():
            if any(cuda_lib.glob("libcudart.so.13*")):
                runtime_cuda_major = 13
            elif any(cuda_lib.glob("libcudart.so.12*")):
                runtime_cuda_major = 12

    cuda_major = runtime_cuda_major or driver_cuda_major
    return {
        "gpu_name": gpu_name,
        "driver_version": driver_version,
        "cuda_major": cuda_major,
        "runtime_cuda_major": runtime_cuda_major,
        "driver_cuda_major": driver_cuda_major,
    }


def select_onnxruntime_spec(cuda_major, platform_name=sys.platform):
    if platform_name == "linux" and cuda_major >= 13:
        return ONNXRUNTIME_BY_CUDA_MAJOR[13]
    if platform_name == "linux" and cuda_major >= 12:
        return ONNXRUNTIME_BY_CUDA_MAJOR[12]
    return ONNXRUNTIME_CPU_FALLBACK


def collect_cuda_lib_dirs(python_bins):
    """Collect nvidia/*/lib directories from Python environments and system CUDA paths."""
    dirs = []
    seen = set()

    def add_dir(path_obj):
        resolved = str(Path(path_obj))
        if resolved not in seen and Path(resolved).is_dir():
            seen.add(resolved)
            dirs.append(resolved)

    for py_bin in python_bins:
        if not py_bin:
            continue
        try:
            probe = subprocess.run(
                [
                    str(py_bin),
                    "-c",
                    "import pathlib, site; "
                    "roots = [pathlib.Path(p) for p in site.getsitepackages()]; "
                    "print('\\n'.join(str(d) for r in roots for d in sorted(r.glob('nvidia/*/lib')) if d.is_dir()))",
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if probe.returncode == 0:
                for line in probe.stdout.splitlines():
                    if line.strip():
                        add_dir(line.strip())
        except Exception:
            pass

    for system_dir in ("/usr/local/cuda/lib64", "/usr/local/cuda/targets/x86_64-linux/lib"):
        add_dir(system_dir)
    return dirs


def build_runtime_env(venv_python, host_python):
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")
    lib_dirs = collect_cuda_lib_dirs([venv_python, host_python])
    if lib_dirs:
        existing = env.get("LD_LIBRARY_PATH", "")
        merged = ":".join(lib_dirs + ([existing] if existing else []))
        env["LD_LIBRARY_PATH"] = merged
    return env


def _probe_venv_providers(venv_python, env):
    code = (
        "import cv2, numpy, onnx, onnxruntime as ort, scipy, tqdm; "
        "print(','.join(ort.get_available_providers()))"
    )
    probe = subprocess.run(
        [str(venv_python), "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    if probe.returncode != 0:
        return None
    return [item.strip() for item in probe.stdout.strip().split(",") if item.strip()]


def parse_requirements_without_onnxruntime(requirements_path):
    packages = []
    for raw_line in Path(requirements_path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.lower().startswith("onnxruntime"):
            continue
        packages.append(line)
    return packages


def ensure_facefusion_env(facefusion_dir, host_python, timings):
    facefusion_dir = Path(facefusion_dir)
    cold_start = False

    with installer.record_stage(timings, "system_tools"):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not shutil.which("git"):
            installer.ensure_system_tools()

    with installer.record_stage(timings, "facefusion_repo"):
        if not (facefusion_dir / "facefusion.py").is_file():
            cold_start = True
            emit_progress(12, "Clone mã nguồn FaceFusion 3.x")
            facefusion_dir.parent.mkdir(parents=True, exist_ok=True)
            if facefusion_dir.exists() and not (facefusion_dir / ".git").exists():
                # Preserve any cached .assets directory if present.
                assets_dir = facefusion_dir / ".assets"
                temp_clone = facefusion_dir.parent / f".facefusion_clone_{os.getpid()}"
                shutil.rmtree(temp_clone, ignore_errors=True)
                installer.run(["git", "clone", "--depth", "1", FACEFUSION_REPO_URL, str(temp_clone)])
                for item in temp_clone.iterdir():
                    dest = facefusion_dir / item.name
                    if item.name == ".assets" and assets_dir.exists():
                        continue
                    if dest.exists():
                        if dest.is_dir():
                            shutil.rmtree(dest)
                        else:
                            dest.unlink()
                    shutil.move(str(item), str(dest))
                shutil.rmtree(temp_clone, ignore_errors=True)
            else:
                installer.run(["git", "clone", "--depth", "1", FACEFUSION_REPO_URL, str(facefusion_dir)])

    gpu_info = detect_gpu_and_cuda_major(host_python)
    ort_pkg, ort_ver = select_onnxruntime_spec(gpu_info["cuda_major"])
    expect_cuda = ort_pkg == "onnxruntime-gpu"

    venv_dir = facefusion_dir / ".venv"
    venv_python = venv_dir / "bin" / "python"
    env = build_runtime_env(venv_python if venv_python.is_file() else None, host_python)

    with installer.record_stage(timings, "facefusion_venv"):
        providers = _probe_venv_providers(venv_python, env) if venv_python.is_file() else None
        needs_install = providers is None or (expect_cuda and "CUDAExecutionProvider" not in providers)
        if needs_install:
            cold_start = True
            if not venv_python.is_file():
                emit_progress(18, "Tạo Python venv riêng cho FaceFusion")
                if shutil.which("uv"):
                    installer.run(["uv", "venv", "--seed", "--python", str(host_python), str(venv_dir)])
                else:
                    installer.run([str(host_python), "-m", "venv", str(venv_dir)])

            req_path = facefusion_dir / "requirements.txt"
            packages = parse_requirements_without_onnxruntime(req_path) if req_path.is_file() else [
                "gradio-rangeslider==0.0.8",
                "gradio==5.50.0",
                "numpy==2.5.4",
                "onnx==1.23.2",
                "opencv-python-headless==5.0.0.93",
                "tqdm==4.70.1",
                "scipy==1.18.1",
            ]
            packages.append(f"{ort_pkg}=={ort_ver}")

            emit_progress(24, f"Cài đặt FaceFusion + {ort_pkg}=={ort_ver}")
            if shutil.which("uv"):
                installer.run(["uv", "pip", "install", "--python", str(venv_python), *packages])
            else:
                installer.run([str(venv_python), "-m", "pip", "install", *packages])

            env = build_runtime_env(venv_python, host_python)
            providers = _probe_venv_providers(venv_python, env)
            if providers is None:
                raise RuntimeError("Cài đặt FaceFusion hoàn tất nhưng không import được onnxruntime/cv2 trong venv")

    if "CUDAExecutionProvider" in providers:
        exec_providers = ["cuda", "cpu"]
    elif "CoreMLExecutionProvider" in providers:
        exec_providers = ["coreml", "cpu"]
    else:
        exec_providers = ["cpu"]

    return {
        "facefusion_dir": facefusion_dir,
        "venv_python": venv_python,
        "env": env,
        "gpu_info": gpu_info,
        "available_ort_providers": providers,
        "execution_providers": exec_providers,
        "cold_start": cold_start,
    }


def build_facefusion_command(
    venv_python,
    facefusion_dir,
    *,
    source_paths,
    target_path,
    output_path,
    execution_providers,
    swapper_model="hyperswap_1a_256",
    pixel_boost="512x512",
    enhancer_model=DEFAULT_ENHANCER_MODEL,
    enhancer_blend=DEFAULT_ENHANCER_BLEND,
    occluder_model="xseg_1",
    mask_blur=0.35,
    execution_threads=4,
    video_quality=90,
    face_detector_model=DEFAULT_FACE_DETECTOR_MODEL,
    face_detector_score=DEFAULT_FACE_DETECTOR_SCORE,
    face_landmarker_score=DEFAULT_FACE_LANDMARKER_SCORE,
    face_tracker_score=DEFAULT_FACE_TRACKER_SCORE,
    target_frame_amount=DEFAULT_TARGET_FRAME_AMOUNT,
    face_selector_mode=None,
    face_selector_order=None,
    reference_frame_number=None,
    reference_face_position=None,
    reference_face_distance=None,
):
    processors = ["face_swapper"]
    if enhancer_model and enhancer_model != "none":
        processors.append("face_enhancer")

    mask_types = ["box"]
    if occluder_model and occluder_model != "none":
        mask_types.append("occlusion")

    effective_threads = 1 if "coreml" in execution_providers else max(1, min(32, int(execution_threads)))

    def _snap_05(val, lo, hi):
        clamped = max(lo, min(hi, float(val)))
        return max(lo, min(hi, round(round(clamped * 20.0) / 20.0, 2)))

    cmd = [
        str(venv_python),
        str(Path(facefusion_dir) / "facefusion.py"),
        "headless-run",
        "--execution-providers",
        *execution_providers,
        "--execution-thread-count",
        str(effective_threads),
        "--processors",
        *processors,
        "--face-swapper-model",
        swapper_model,
        "--face-swapper-pixel-boost",
        pixel_boost,
        "--face-detector-model",
        str(face_detector_model),
        "--face-detector-score",
        f"{_snap_05(face_detector_score, 0.05, 1.0):.2f}",
        "--face-landmarker-score",
        f"{_snap_05(face_landmarker_score, 0.0, 1.0):.2f}",
        "--face-tracker-score",
        f"{_snap_05(face_tracker_score, 0.0, 0.5):.2f}",
        "--target-frame-amount",
        str(max(0, min(10, int(target_frame_amount)))),
        "--face-mask-types",
        *mask_types,
        "--face-mask-blur",
        f"{float(mask_blur):.2f}",
        "--source-paths",
        *[str(p) for p in source_paths],
        "--target-path",
        str(target_path),
        "--output-path",
        str(output_path),
        "--output-video-encoder",
        "libx264",
        "--output-video-quality",
        str(int(video_quality)),
    ]
    if face_selector_mode:
        cmd.extend(["--face-selector-mode", str(face_selector_mode)])
    if face_selector_order:
        cmd.extend(["--face-selector-order", str(face_selector_order)])
    if reference_frame_number is not None:
        cmd.extend(["--reference-frame-number", str(int(reference_frame_number))])
    if reference_face_position is not None:
        cmd.extend(["--reference-face-position", str(int(reference_face_position))])
    if reference_face_distance is not None:
        cmd.extend(["--reference-face-distance", f"{snap_reference_distance(reference_face_distance):.2f}"])
    if enhancer_model and enhancer_model != "none":
        cmd.extend([
            "--face-enhancer-model",
            enhancer_model,
            "--face-enhancer-blend",
            str(int(enhancer_blend)),
        ])
    if occluder_model and occluder_model != "none":
        cmd.extend(["--face-occluder-model", occluder_model])
    return cmd


def _unique_dest_path(output_dir, filename):
    candidate = Path(output_dir) / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    idx = 2
    while True:
        alt = Path(output_dir) / f"{stem}_{idx}{suffix}"
        if not alt.exists():
            return alt
        idx += 1


def run_facefusion_item(cmd, cwd, env, item_index, total_items, label):
    """Run one FaceFusion headless-run invocation while streaming logs and progress."""
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    tail_lines = []
    last_pct = -1
    base_pct = 35 + round(((item_index - 1) / max(1, total_items)) * 60)
    span_pct = max(1, round(60 / max(1, total_items)))

    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.rstrip("\r\n")
        if line:
            tail_lines.append(line)
            if len(tail_lines) > 60:
                tail_lines.pop(0)
            print(line, flush=True)
            match = re.search(r"processing:\s*(\d+)%", line)
            if match:
                pct = int(match.group(1))
                if pct >= last_pct + 5 or pct == 100:
                    last_pct = pct
                    overall = min(96, base_pct + round((pct / 100.0) * span_pct))
                    emit_progress(overall, f"HyperSwap 256 ({item_index}/{total_items}): {label} · {pct}%")

    code = proc.wait()
    if code != 0:
        tail = "\n".join(tail_lines[-25:])
        raise RuntimeError(f"FaceFusion HyperSwap 256 thất bại (exit {code}) trên {label}.\n--- Log tail ---\n{tail}")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="FaceFusion 3.x HyperSwap 256 Face Restoration")
    parser.add_argument("--facefusion-dir", type=Path, default=Path(DEFAULT_FACEFUSION_DIR))
    parser.add_argument("--inputs", nargs="+", type=Path, required=True)
    parser.add_argument("--source-paths", nargs="+", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--swapper-model", choices=SWAPPER_MODELS, default="hyperswap_1a_256")
    parser.add_argument("--pixel-boost", choices=PIXEL_BOOSTS, default="512x512")
    parser.add_argument("--enhancer-model", choices=ENHANCER_MODELS, default=DEFAULT_ENHANCER_MODEL)
    parser.add_argument("--enhancer-blend", type=int, default=DEFAULT_ENHANCER_BLEND)
    parser.add_argument("--occluder-model", choices=OCCLUDER_MODELS, default="xseg_1")
    parser.add_argument("--mask-blur", type=float, default=0.35)
    parser.add_argument("--face-detector-model", default=DEFAULT_FACE_DETECTOR_MODEL)
    parser.add_argument("--face-detector-score", type=float, default=DEFAULT_FACE_DETECTOR_SCORE)
    parser.add_argument("--face-landmarker-score", type=float, default=DEFAULT_FACE_LANDMARKER_SCORE)
    parser.add_argument("--face-tracker-score", type=float, default=DEFAULT_FACE_TRACKER_SCORE)
    parser.add_argument("--target-frame-amount", type=int, default=DEFAULT_TARGET_FRAME_AMOUNT)
    parser.add_argument(
        "--skip-extreme-profile",
        dest="skip_extreme_profile",
        action="store_true",
        default=True,
        help="Tự bỏ qua nhân vật chỉ xuất hiện ở góc nghiêng cực sâu (~85–90°) để chống nhấp nháy",
    )
    parser.add_argument(
        "--no-skip-extreme-profile",
        dest="skip_extreme_profile",
        action="store_false",
        help="Vẫn ép swap cả nhân vật chỉ đứng góc nghiêng cực sâu (~85–90°)",
    )
    parser.add_argument("--execution-threads", type=int, default=4)
    parser.add_argument("--video-quality", type=int, default=90)
    parser.add_argument(
        "--identity-mode",
        choices=IDENTITY_MODES,
        default="auto",
        help="auto: tự khớp nhiều nhân vật & bỏ ảnh không có mặt; multi: mỗi ảnh = 1 nhân vật; single: 1 nhân vật (cũ)",
    )
    parser.add_argument("--match-threshold", type=float, default=DEFAULT_MATCH_THRESHOLD)
    parser.add_argument("--reference-face-distance", type=float, default=DEFAULT_REFERENCE_FACE_DISTANCE)
    parser.add_argument("--sample-frames", type=int, default=DEFAULT_SAMPLE_FRAMES)
    parser.add_argument(
        "--allow-unmatched",
        action="store_true",
        default=False,
        help="Không báo lỗi nếu không khớp được khuôn mặt nào (dùng khi tích hợp sau CodecOPSD)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if len(args.inputs) > 10:
        raise ValueError("FaceFusion HyperSwap 256 nhận tối đa 10 video")
    if len(args.source_paths) < 1 or len(args.source_paths) > MAX_SOURCE_IMAGES:
        raise ValueError(f"FaceFusion HyperSwap 256 cần từ 1 đến {MAX_SOURCE_IMAGES} ảnh khuôn mặt tham chiếu")
    if not (0.1 <= float(args.match_threshold) <= 1.0):
        raise ValueError("--match-threshold phải nằm trong khoảng 0.1–1.0")
    if not (0.1 <= float(args.reference_face_distance) <= 0.95):
        raise ValueError("--reference-face-distance phải nằm trong khoảng 0.1–0.95")

    input_videos = [path.expanduser().resolve(strict=True) for path in args.inputs]
    source_images = [path.expanduser().resolve(strict=True) for path in args.source_paths]
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    timings = {}
    emit_progress(5, "Chuẩn bị môi trường FaceFusion HyperSwap 256")
    runtime = ensure_facefusion_env(args.facefusion_dir, sys.executable, timings)
    gpu_name = runtime["gpu_info"]["gpu_name"] or "CPU"
    print(
        f"FaceFusion HyperSwap ({args.swapper_model} · {args.pixel_boost} · enhancer={args.enhancer_model}:{args.enhancer_blend}% · "
        f"occluder={args.occluder_model} · identity_mode={args.identity_mode}) · GPU={gpu_name} · providers={runtime['execution_providers']}",
        flush=True,
    )

    outputs = []
    video_reports = []
    with installer.record_stage(timings, "hyperswap"):
        with tempfile.TemporaryDirectory(prefix="facefusion-stage-", dir=output_dir) as stage_tmp:
            stage_root = Path(stage_tmp)
            for idx, src_video in enumerate(input_videos, 1):
                src_metrics = probe_video_metrics(src_video)
                base_pct = 35 + round(((idx - 1) / max(1, len(input_videos))) * 60)

                identity_plan = None
                pass_reports = []
                t0 = time.monotonic()

                if args.identity_mode == "single":
                    staged_out = stage_root / f"item_{idx:02d}.mp4"
                    emit_progress(
                        base_pct,
                        f"HyperSwap 256 ({idx}/{len(input_videos)}): {src_video.name} ({src_metrics['width']}×{src_metrics['height']})",
                    )
                    cmd = build_facefusion_command(
                        runtime["venv_python"],
                        runtime["facefusion_dir"],
                        source_paths=source_images,
                        target_path=src_video,
                        output_path=staged_out,
                        execution_providers=runtime["execution_providers"],
                        swapper_model=args.swapper_model,
                        pixel_boost=args.pixel_boost,
                        enhancer_model=args.enhancer_model,
                        enhancer_blend=args.enhancer_blend,
                        occluder_model=args.occluder_model,
                        mask_blur=args.mask_blur,
                        execution_threads=args.execution_threads,
                        video_quality=args.video_quality,
                        face_detector_model=args.face_detector_model,
                        face_detector_score=args.face_detector_score,
                        face_landmarker_score=args.face_landmarker_score,
                        face_tracker_score=args.face_tracker_score,
                        target_frame_amount=args.target_frame_amount,
                    )
                    run_facefusion_item(cmd, runtime["facefusion_dir"], runtime["env"], idx, len(input_videos), src_video.name)
                    final_staged = staged_out
                else:
                    emit_progress(
                        base_pct,
                        f"Quét & khớp nhân vật ({idx}/{len(input_videos)}): {src_video.name}",
                    )
                    scan_data = scan_video_and_sources(
                        runtime,
                        source_paths=source_images,
                        video_path=src_video,
                        sample_frames=args.sample_frames,
                        face_selector_order=FACE_SELECTOR_ORDER,
                        face_detector_model=args.face_detector_model,
                        face_detector_score=args.face_detector_score,
                        face_landmarker_score=args.face_landmarker_score,
                    )
                    identity_plan = plan_identity_passes(
                        scan_data.get("source_records", []),
                        scan_data.get("observations", []),
                        identity_mode=args.identity_mode,
                        match_threshold=args.match_threshold,
                        base_reference_distance=args.reference_face_distance,
                        skip_extreme_profile=args.skip_extreme_profile,
                    )
                    for skipped in identity_plan["skipped_no_face"]:
                        print(
                            f"Bỏ qua ảnh tham chiếu không có khuôn mặt: {skipped['name']}",
                            flush=True,
                        )
                    for skipped_prof in identity_plan["skipped_extreme_profile"]:
                        print(
                            f"Bỏ qua nhân vật {skipped_prof['label']} vì chỉ xuất hiện ở góc nghiêng cực sâu "
                            f"(yaw={skipped_prof['best_yaw_ratio']:.2f}, match_dist={skipped_prof['match_distance']:.3f}) "
                            "— giữ nguyên mặt gốc chống nhấp nháy",
                            flush=True,
                        )
                    for unmatched in identity_plan["unmatched_sources"]:
                        print(
                            f"Không khớp được nhân vật {unmatched['label']} trong {src_video.name} "
                            f"(reason={unmatched['reason']}, closest={unmatched['closest_distance']})",
                            flush=True,
                        )
                    matched_passes = identity_plan["passes"]
                    print(
                        f"Nhận dạng {src_video.name}: phát hiện {identity_plan['video_clusters_detected']} nhân vật trong video, "
                        f"khớp {len(matched_passes)}/{identity_plan['source_identities_detected']} nhân vật nguồn",
                        flush=True,
                    )
                    if not matched_passes:
                        if args.allow_unmatched:
                            print(
                                f"Cảnh báo: Không khớp được nhân vật nào trong {src_video.name} — giữ nguyên video gốc.",
                                flush=True,
                            )
                            video_reports.append({
                                "source": src_video.name,
                                "output": None,
                                "skipped": True,
                                "input_metrics": src_metrics,
                                "identity_matching": identity_plan,
                                "passes": [],
                                "processing_seconds": round(time.monotonic() - t0, 3),
                            })
                            continue
                        if identity_plan["source_identities_detected"] == 0:
                            raise RuntimeError(
                                "Không phát hiện khuôn mặt nào trong ảnh tham chiếu nguồn. "
                                "Hãy chọn ảnh chân dung rõ mặt."
                            )
                        raise RuntimeError(
                            f"Không khớp được nhân vật nguồn nào trong video {src_video.name} "
                            f"(phát hiện {identity_plan['video_clusters_detected']} nhân vật trong video, "
                            f"match_threshold={args.match_threshold}). Hãy thử tăng --match-threshold."
                        )

                    current_input = src_video
                    total_passes = len(matched_passes)
                    for p_info in matched_passes:
                        p_num = p_info["pass_index"]
                        pass_out = stage_root / f"item_{idx:02d}_pass_{p_num:02d}.mp4"
                        pass_label = f"{src_video.name} · NV {p_num}/{total_passes} ({p_info['label']})"
                        print(
                            f"Pass {p_num}/{total_passes}: {p_info['label']} → video cluster #{p_info['cluster_id']} "
                            f"@ frame {p_info['reference_frame_number']} pos {p_info['reference_face_position']} "
                            f"(match_dist={p_info['match_distance']:.3f}, ref_dist={p_info['reference_face_distance']:.2f})",
                            flush=True,
                        )
                        cmd = build_facefusion_command(
                            runtime["venv_python"],
                            runtime["facefusion_dir"],
                            source_paths=p_info["source_paths"],
                            target_path=current_input,
                            output_path=pass_out,
                            execution_providers=runtime["execution_providers"],
                            swapper_model=args.swapper_model,
                            pixel_boost=args.pixel_boost,
                            enhancer_model=args.enhancer_model,
                            enhancer_blend=args.enhancer_blend,
                            occluder_model=args.occluder_model,
                            mask_blur=args.mask_blur,
                            execution_threads=args.execution_threads,
                            video_quality=args.video_quality,
                            face_detector_model=args.face_detector_model,
                            face_detector_score=args.face_detector_score,
                            face_landmarker_score=args.face_landmarker_score,
                            face_tracker_score=args.face_tracker_score,
                            target_frame_amount=args.target_frame_amount,
                            face_selector_mode="reference",
                            face_selector_order=FACE_SELECTOR_ORDER,
                            reference_frame_number=p_info["reference_frame_number"],
                            reference_face_position=p_info["reference_face_position"],
                            reference_face_distance=p_info["reference_face_distance"],
                        )
                        t_pass = time.monotonic()
                        run_facefusion_item(
                            cmd,
                            runtime["facefusion_dir"],
                            runtime["env"],
                            (idx - 1) * total_passes + p_num,
                            len(input_videos) * total_passes,
                            pass_label,
                        )
                        pass_elapsed = round(time.monotonic() - t_pass, 3)
                        if not pass_out.is_file() or pass_out.stat().st_size == 0:
                            raise RuntimeError(
                                f"FaceFusion hoàn tất Pass {p_num}/{total_passes} ({p_info['label']}) "
                                f"nhưng không xuất được file cho {src_video.name}"
                            )
                        pass_reports.append({**p_info, "processing_seconds": pass_elapsed})
                        if current_input != src_video:
                            current_input.unlink(missing_ok=True)
                        current_input = pass_out
                    final_staged = current_input

                elapsed = round(time.monotonic() - t0, 3)

                if not final_staged.is_file() or final_staged.stat().st_size == 0:
                    raise RuntimeError(f"FaceFusion hoàn tất nhưng không xuất được file cho {src_video.name}")

                dest = _unique_dest_path(output_dir, f"{src_video.stem}_hyperswap256.mp4")
                shutil.move(str(final_staged), str(dest))
                out_metrics = probe_video_metrics(dest)
                fps_speed = round(out_metrics["frame_count"] / elapsed, 2) if elapsed > 0 and out_metrics["frame_count"] > 0 else 0.0
                outputs.append(dest.name)
                video_reports.append({
                    "source": src_video.name,
                    "output": dest.name,
                    "input_metrics": src_metrics,
                    "output_metrics": out_metrics,
                    "identity_matching": identity_plan,
                    "passes": pass_reports,
                    "processing_seconds": elapsed,
                    "processing_fps": fps_speed,
                })
                print(
                    f"Xuất {dest.name} · {out_metrics['width']}×{out_metrics['height']} · "
                    f"{out_metrics['frame_count']} frame trong {elapsed:.2f}s ({fps_speed:.2f} FPS)",
                    flush=True,
                )

    report = {
        "method": "facefusion_hyperswap",
        "identity_mode": args.identity_mode,
        "match_threshold": float(args.match_threshold),
        "reference_face_distance": float(args.reference_face_distance),
        "swapper_model": args.swapper_model,
        "pixel_boost": args.pixel_boost,
        "enhancer_model": args.enhancer_model,
        "enhancer_blend": args.enhancer_blend,
        "occluder_model": args.occluder_model,
        "mask_blur": args.mask_blur,
        "execution_providers": runtime["execution_providers"],
        "available_ort_providers": runtime["available_ort_providers"],
        "gpu_info": runtime["gpu_info"],
        "cold_start": runtime["cold_start"],
        "source_images": [img.name for img in source_images],
        "videos": video_reports,
        "outputs": outputs,
        "timings_seconds": timings,
        "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (output_dir / "run-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    emit_progress(99, f"Hoàn tất FaceFusion HyperSwap 256 · {len(outputs)} video")
    return report


if __name__ == "__main__":
    main()
