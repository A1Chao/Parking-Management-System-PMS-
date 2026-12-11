"""
车牌识别与格式校验模块（utils/plate.py）
- 封装 hyperlpr3 ONNX CPU 推理（单例复用，支持本地离线权重目录）
- 封装中国民用及新能源车牌号正则校验
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from pathlib import Path
import re
import threading
import time
from typing import Any

from django.conf import settings

# 中国大陆普通车牌（7位）+ 新能源车牌（8位）+ 港澳/挂学警领等特牌
CN_PLATE_REGEX = re.compile(
    r"^[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领]"
    r"[A-HJ-NP-Z]"
    r"(?:"
    r"[A-HJ-NP-Z0-9]{4}[A-HJ-NP-Z0-9挂学警港澳]"  # 普通 7 位车牌
    r"|"
    r"[DF][A-HJ-NP-Z0-9][0-9]{4}"  # 小型新能源 8 位（第3位 D/F）
    r"|"
    r"[0-9]{5}[DF]"  # 大型新能源 8 位（第8位 D/F）
    r")$"
)

PLATE_TYPE_NAMES = {
    0: "蓝牌",
    1: "黄牌单层",
    2: "白牌",
    3: "绿牌新能源",
    4: "黑牌",
    5: "港澳车牌",
    6: "黄牌双层",
    7: "警车/军车",
}

_recognizer_lock = threading.Lock()
_recognizer_instance = None
_recognizer_error: str | None = None


def normalize_plate(plate: str | None) -> str:
    """清理空格与全角点号，统一转为大写"""
    if not plate:
        return ""
    cleaned = re.sub(r"[\s·•\.\-_/]", "", str(plate)).upper()
    return cleaned


def validate_cn_plate(plate: str | None) -> bool:
    """校验是否符合中国车牌格式（普通7位 / 新能源8位）"""
    normalized = normalize_plate(plate)
    return bool(CN_PLATE_REGEX.match(normalized))


def decode_base64_image(data_url: str) -> bytes:
    """将浏览器 canvas.toDataURL('image/jpeg') 解析为原始图片字节"""
    if not data_url:
        raise ValueError("未接收到抓拍图片数据")
    if "," in data_url:
        _, b64_part = data_url.split(",", 1)
    else:
        b64_part = data_url
    try:
        return base64.b64decode(b64_part)
    except Exception as exc:
        raise ValueError(f"图片 Base64 解码失败：{exc}") from exc


@dataclass
class PlateRecognitionResult:
    success: bool
    plate: str = ""
    confidence: float = 0.0
    box: list[int] = field(default_factory=list)
    plate_type: str = ""
    elapsed_ms: int = 0
    is_low_confidence: bool = False
    error: str = ""
    candidates: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "plate": self.plate,
            "confidence": round(float(self.confidence), 4),
            "box": self.box,
            "plate_type": self.plate_type,
            "elapsed_ms": self.elapsed_ms,
            "is_low_confidence": self.is_low_confidence,
            "error": self.error,
            "candidates": self.candidates,
        }


def _ensure_hyperlpr_offline_guard():
    """
    hyperlpr3 在 import 时会检查 _DEFAULT_FOLDER_/_MODEL_VERSION_ 是否存在，
    不存在时会尝试访问已失效的在线地址导致 BadZipFile。
    提前确保该占位目录存在，使 import 完全离线不联网，实际推理始终加载项目本地权重目录。
    """
    import os
    import sys

    if "win32" in sys.platform:
        default_folder = os.path.join(os.environ.get("HOMEPATH", ""), ".hyperlpr3")
    else:
        default_folder = os.path.join(os.environ.get("HOME", ""), ".hyperlpr3")
    marker_dir = os.path.join(default_folder, "20230229")
    try:
        os.makedirs(marker_dir, exist_ok=True)
    except OSError:
        pass


def _get_recognizer():
    """懒加载 hyperlpr3 推理引擎（CPU ONNX 离线权重优先）"""
    global _recognizer_instance, _recognizer_error
    if _recognizer_instance is not None:
        return _recognizer_instance

    with _recognizer_lock:
        if _recognizer_instance is not None:
            return _recognizer_instance
        try:
            cfg = getattr(settings, "PARKING_CONFIG", {})
            local_model_dir = Path(cfg.get("HYPERLPR_MODEL_DIR", ""))
            expected_onnx = local_model_dir / "20230229" / "onnx"
            if not expected_onnx.exists() or not any(expected_onnx.glob("*.onnx")):
                _recognizer_error = (
                    "本地离线车牌识别权重未就绪，请先运行 python scripts/download_offline_assets.py"
                )
                return None

            _ensure_hyperlpr_offline_guard()
            import hyperlpr3 as lpr3

            _recognizer_instance = lpr3.LicensePlateCatcher(folder=str(local_model_dir))
            _recognizer_error = None
            return _recognizer_instance
        except Exception as exc:
            _recognizer_error = f"hyperlpr3 引擎加载失败：{exc}"
            return None


def recognize_plate_from_bytes(
    image_bytes: bytes,
    confidence_threshold: float | None = None,
) -> PlateRecognitionResult:
    """
    输入图片字节流，调用 hyperlpr3 执行 CPU 车牌识别。
    返回最高置信度车牌号、置信度、车牌框 [x1, y1, x2, y2]、耗时(ms)。
    若未检测到车牌或置信度低于阈值，不抛异常，返回结构化结果供人工确认。
    """
    start = time.perf_counter()
    if confidence_threshold is None:
        confidence_threshold = float(
            getattr(settings, "PARKING_CONFIG", {}).get(
                "LOW_CONFIDENCE_THRESHOLD", 0.75
            )
        )

    if not image_bytes:
        return PlateRecognitionResult(
            success=False,
            elapsed_ms=int((time.perf_counter() - start) * 1000),
            error="图片数据为空",
        )

    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        return PlateRecognitionResult(
            success=False,
            elapsed_ms=int((time.perf_counter() - start) * 1000),
            error=f"缺少 OpenCV/NumPy 依赖，无法解码图像：{exc}",
        )

    np_arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img is None:
        return PlateRecognitionResult(
            success=False,
            elapsed_ms=int((time.perf_counter() - start) * 1000),
            error="图片格式无法解析，请使用清晰的 JPG/PNG 照片",
        )

    catcher = _get_recognizer()
    if catcher is None:
        return PlateRecognitionResult(
            success=False,
            elapsed_ms=int((time.perf_counter() - start) * 1000),
            error=_recognizer_error or "车牌识别引擎未就绪，请人工录入车牌",
        )

    try:
        raw_results = catcher(img) or []
    except Exception as exc:
        return PlateRecognitionResult(
            success=False,
            elapsed_ms=int((time.perf_counter() - start) * 1000),
            error=f"车牌识别推理异常：{exc}",
        )

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    if not raw_results:
        return PlateRecognitionResult(
            success=False,
            elapsed_ms=elapsed_ms,
            error="未检测到有效车牌，请调整拍摄角度或人工输入车牌号",
        )

    parsed_candidates: list[dict[str, Any]] = []
    for item in raw_results:
        # hyperlpr3 返回格式通常为 (code, confidence, type_idx, [x1, y1, x2, y2])
        if len(item) >= 4:
            code, conf, type_idx, box = item[0], float(item[1]), int(item[2]), item[3]
            norm_code = normalize_plate(code)
            box_coords = [int(round(v)) for v in box[:4]]
            parsed_candidates.append(
                {
                    "plate": norm_code,
                    "confidence": round(conf, 4),
                    "plate_type": PLATE_TYPE_NAMES.get(type_idx, "未知"),
                    "box": box_coords,
                    "valid_format": validate_cn_plate(norm_code),
                }
            )

    if not parsed_candidates:
        return PlateRecognitionResult(
            success=False,
            elapsed_ms=elapsed_ms,
            error="未提取到有效车牌结果，请人工确认车牌",
        )

    # 优先选择格式合法且置信度最高的结果
    parsed_candidates.sort(
        key=lambda c: (1 if c["valid_format"] else 0, c["confidence"]), reverse=True
    )
    best = parsed_candidates[0]
    is_low = (
        best["confidence"] < confidence_threshold or not best["valid_format"]
    )
    return PlateRecognitionResult(
        success=True,
        plate=best["plate"],
        confidence=best["confidence"],
        box=best["box"],
        plate_type=best["plate_type"],
        elapsed_ms=elapsed_ms,
        is_low_confidence=is_low,
        error=(
            f"识别置信度({best['confidence']:.1%})低于阈值({confidence_threshold:.0%})或车牌格式待核验，请人工确认"
            if is_low
            else ""
        ),
        candidates=parsed_candidates,
    )
