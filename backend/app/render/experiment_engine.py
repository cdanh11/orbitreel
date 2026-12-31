"""Unified deterministic experiment render engine (spec + seed -> MP4 + proof.json)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.render.algorithm_deep_dive import render_hoare_deep_dive_short
from app.render.algorithm_race import render_sorting_race_short
from app.render.experiment_templates import (
    render_a1_binary_search,
    render_p3_galton,
    render_v1_brachistochrone,
)
from app.render.voice_verified import synthesize_experiment_voice


class ExperimentRenderResult(BaseModel):
    template: str
    seed: int
    video_path: Path
    proof_path: Path
    duration_s: float
    content_sha256: str
    proof: dict[str, Any] = Field(default_factory=dict)
    dna: dict[str, Any] = Field(default_factory=dict)


def _mux_verified_voice_into_video(video_path: Path, wav_path: Path) -> str:
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    tmp_muxed = video_path.with_name(f"{video_path.stem}_muxed.mp4")
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(wav_path),
        "-filter_complex",
        "[1:a]apad,loudnorm=I=-14:TP=-1.5:LRA=11[aout]",
        "-map",
        "0:v:0",
        "-map",
        "[aout]",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(tmp_muxed),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True)
    tmp_muxed.replace(video_path)
    return hashlib.sha256(video_path.read_bytes()).hexdigest()


def _mux_beat_synced_voices_into_video(
    video_path: Path,
    pre_wav: Path,
    rev_wav: Path,
    reveal_delay_ms: int,
) -> str:
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    tmp_muxed = video_path.with_name(f"{video_path.stem}_muxed.mp4")
    delay = max(0, int(reveal_delay_ms))
    filter_complex = (
        f"[1:a]aresample=44100[a1];"
        f"[2:a]aresample=44100,adelay={delay}|{delay}[a2];"
        f"[a1][a2]amix=inputs=2:duration=longest:normalize=0,"
        f"apad,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
    )
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(pre_wav),
        "-i",
        str(rev_wav),
        "-filter_complex",
        filter_complex,
        "-map",
        "0:v:0",
        "-map",
        "[aout]",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(tmp_muxed),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True)
    tmp_muxed.replace(video_path)
    return hashlib.sha256(video_path.read_bytes()).hexdigest()


def _maybe_attach_verified_tts(
    spec: dict[str, Any],
    video_path: Path,
    proof_path: Path,
    out_dir: Path,
    res: dict[str, Any],
) -> dict[str, Any]:
    if not bool(spec.get("voice_enabled")):
        return res
    proof = dict(res["proof"])
    lang = str(spec.get("language") or proof.get("language") or "en")
    voice_override = spec.get("voice_override")
    pre_text = str(proof.get("pre_reveal_narration") or "").strip()
    rev_text = str(proof.get("reveal_narration") or "").strip()

    if pre_text and rev_text:
        pre_res = synthesize_experiment_voice(
            text=pre_text,
            output_dir=out_dir / "tts_pre",
            language=lang,
            voice_override=voice_override,
        )
        rev_res = synthesize_experiment_voice(
            text=rev_text,
            output_dir=out_dir / "tts_reveal",
            language=lang,
            voice_override=voice_override,
        )
        delay_ms = max(0, int(round(float(proof.get("t_sim_end_s", 22.0)) * 1000)))
        new_sha = _mux_beat_synced_voices_into_video(
            video_path, pre_res.wav_path, rev_res.wav_path, delay_ms
        )
        proof["pre_voice_mean_volume_db"] = pre_res.mean_volume_db
        proof["reveal_voice_mean_volume_db"] = rev_res.mean_volume_db
        proof["voice_mean_volume_db"] = max(pre_res.mean_volume_db, rev_res.mean_volume_db)
        proof["reveal_audio_delay_ms"] = delay_ms
        proof["voice_duration_s"] = round(pre_res.duration_s + rev_res.duration_s, 2)
        proof_path.write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            **res,
            "content_sha256": new_sha,
            "proof": proof,
        }

    narration = str(spec.get("narration_text") or "").strip()
    if not narration:
        return res
    voice_res = synthesize_experiment_voice(
        text=narration,
        output_dir=out_dir / "tts",
        language=lang,
        voice_override=voice_override,
    )
    new_sha = _mux_verified_voice_into_video(video_path, voice_res.wav_path)
    proof["voice_mean_volume_db"] = voice_res.mean_volume_db
    proof["voice_duration_s"] = voice_res.duration_s
    proof_path.write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        **res,
        "content_sha256": new_sha,
        "proof": proof,
    }


def render_experiment_video(
    spec: dict[str, Any],
    seed: int,
    output_dir: Path,
) -> ExperimentRenderResult:
    """Render an experiment video + deterministic proof.json from (spec, seed)."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    template = str(spec.get("template") or "").strip().lower()
    if not template:
        raise ValueError("spec['template'] is required")

    video_path = out_dir / f"{template}_seed_{seed}.mp4"
    proof_path = out_dir / "proof.json"

    if template == "algorithm_race":
        n_elements = int(spec.get("n") or spec.get("n_elements") or 180)
        raw = render_sorting_race_short(
            video_path,
            seed=seed,
            n_elements=n_elements,
            voice_enabled=bool(spec.get("voice_enabled", False)),
        )
        raw_proof = json.loads(Path(raw["proof_path"]).read_text(encoding="utf-8"))
        proof = {
            "template": "algorithm_race",
            "seed": seed,
            "n_elements": n_elements,
            "algorithms": raw_proof.get("algorithms", []),
            "finish_order": raw.get("finish_order", []),
            "accesses_by_algo": raw.get("accesses_by_algo", {}),
            "comparisons_by_algo": raw.get("comparisons_by_algo", {}),
        }
        proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")
        return ExperimentRenderResult(
            template=template,
            seed=seed,
            video_path=video_path,
            proof_path=proof_path,
            duration_s=float(raw["duration_s"]),
            content_sha256=str(raw["content_sha256"]),
            proof=proof,
            dna=dict(raw.get("dna") or {}),
        )

    if template == "algorithm_deep_dive":
        n_elements = int(spec.get("n") or spec.get("n_elements") or 16)
        raw = render_hoare_deep_dive_short(
            video_path,
            seed=seed,
            n_elements=n_elements,
            voice_enabled=bool(spec.get("voice_enabled", False)),
        )
        raw_proof = json.loads(Path(raw["proof_path"]).read_text(encoding="utf-8"))
        proof = {
            "template": "algorithm_deep_dive",
            "seed": seed,
            "n_elements": n_elements,
            "algorithm": raw_proof.get("algorithm", "Hoare QuickSort"),
            "verified_sorted": bool(raw_proof.get("verified_sorted", False)),
            "summary": raw.get("summary", {}),
        }
        proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")
        return ExperimentRenderResult(
            template=template,
            seed=seed,
            video_path=video_path,
            proof_path=proof_path,
            duration_s=float(raw["duration_s"]),
            content_sha256=str(raw["content_sha256"]),
            proof=proof,
            dna={
                "concept_key": "hoare_quicksort_deep_dive",
                "mode": "algorithm_deep_dive",
            },
        )

    if template in ("p3_galton", "a1_binary_search", "v1_brachistochrone"):
        dispatch = {
            "p3_galton": render_p3_galton,
            "a1_binary_search": render_a1_binary_search,
            "v1_brachistochrone": render_v1_brachistochrone,
        }
        res = dispatch[template](spec, seed, video_path, proof_path)
        res = _maybe_attach_verified_tts(spec, video_path, proof_path, out_dir, res)
        return ExperimentRenderResult(
            template=template,
            seed=seed,
            video_path=video_path,
            proof_path=proof_path,
            duration_s=float(res["duration_s"]),
            content_sha256=str(res["content_sha256"]),
            proof=dict(res["proof"]),
            dna=dict(res["dna"]),
        )

    raise ValueError(f"Unsupported experiment template: {template}")
