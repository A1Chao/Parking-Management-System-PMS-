"""
下载并本地化所有前端静态资源与 hyperlpr3 离线 ONNX 权重，实现断网可运行：
- static/vendor/bootstrap/css/bootstrap.min.css
- static/vendor/bootstrap/js/bootstrap.bundle.min.js
- static/vendor/bootstrap-icons/bootstrap-icons.min.css + fonts/bootstrap-icons.woff2/woff
- static/vendor/echarts/echarts.min.js
- models_weights/hyperlpr3/20230229/onnx/*.onnx (直接从 GitHub / jsDelivr 镜像拉取)
"""
from pathlib import Path
import urllib.request

BASE_DIR = Path(__file__).resolve().parent.parent

ASSETS = [
    (
        ["https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css"],
        BASE_DIR / "static/vendor/bootstrap/css/bootstrap.min.css",
    ),
    (
        ["https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"],
        BASE_DIR / "static/vendor/bootstrap/js/bootstrap.bundle.min.js",
    ),
    (
        ["https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css"],
        BASE_DIR / "static/vendor/bootstrap-icons/bootstrap-icons.min.css",
    ),
    (
        ["https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/fonts/bootstrap-icons.woff2"],
        BASE_DIR / "static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff2",
    ),
    (
        ["https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/fonts/bootstrap-icons.woff"],
        BASE_DIR / "static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff",
    ),
    (
        ["https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js"],
        BASE_DIR / "static/vendor/echarts/echarts.min.js",
    ),
]

HYPERLPR_ONNX_FILES = [
    "y5fu_320x_sim.onnx",
    "rpv3_mdict_160_r3.onnx",
    "litemodel_cls_96x_r1.onnx",
]


def download_with_mirrors(urls: list[str], dest: Path) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1000:
        print(f"[SKIP] 已存在: {dest.relative_to(BASE_DIR)} ({dest.stat().st_size:,} bytes)")
        return True
    last_err = None
    for url in urls:
        try:
            print(f"[GET ] {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = resp.read()
            if len(data) < 1000:
                raise ValueError(f"下载内容异常过小 ({len(data)} bytes)")
            dest.write_bytes(data)
            print(f"[OK  ] -> {dest.relative_to(BASE_DIR)} ({len(data):,} bytes)")
            return True
        except Exception as exc:
            last_err = exc
            print(f"[WARN] 镜像失败 ({url}): {exc}")
    print(f"[FAIL] 无法下载 {dest.name}: {last_err}")
    return False


def localize_hyperlpr_weights():
    onnx_dir = BASE_DIR / "models_weights" / "hyperlpr3" / "20230229" / "onnx"
    onnx_dir.mkdir(parents=True, exist_ok=True)
    all_ok = True
    for fname in HYPERLPR_ONNX_FILES:
        mirrors = [
            f"https://cdn.jsdelivr.net/gh/szad670401/HyperLPR@58ad4ef736/resource/models/onnx/{fname}",
            f"https://raw.githubusercontent.com/szad670401/HyperLPR/58ad4ef736/resource/models/onnx/{fname}",
            f"https://github.com/szad670401/HyperLPR/raw/58ad4ef736/resource/models/onnx/{fname}",
        ]
        ok = download_with_mirrors(mirrors, onnx_dir / fname)
        all_ok = all_ok and ok
    if all_ok:
        print(f"[OK  ] hyperlpr3 离线 ONNX 权重全部就绪: {onnx_dir}")


if __name__ == "__main__":
    for urls, dest in ASSETS:
        download_with_mirrors(urls, dest)
    localize_hyperlpr_weights()
