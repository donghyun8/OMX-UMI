"""V1 색 보정 LUT를 보수적으로 다듬은 V2 LUT 생성.

lut.py로 만든 V1 LUT는 LUAZ 색감에 가장 가깝지만, 패치 16개로 만든 곡선이라
- 측정 잡음 때문에 곡선이 급하게 꺾이고
- 채널별 차이가 커서 보라/푸른 색조가 과해지고
- 어두운 영역 디테일이 뭉개지고 잡음이 증폭되는 문제가 있었다.

V2는 V1 곡선을 그대로 쓰지 않고 아래 순서로 보정 강도를 낮춘다.
1. 가우시안 평활화         : 측정 잡음으로 생긴 꺾임 완화
2. 공통 톤 곡선과 혼합     : R/G/B가 서로 지나치게 벌어지는 것 완화
3. 원본(y = x)과 혼합      : 보정량을 100% 적용하지 않고 일부만 반영
4. 양 끝 감쇠              : 검정/흰색 근처는 보정을 약하게 해 계조 보존
5. 국소 기울기 제한        : 입력 1단계 차이가 출력에서 크게 튀지 않게 해 잡음 증폭 억제

출력: V2 LUT(.npz), V2 적용 이미지, 2x2 비교 이미지
      [ ORIGINAL ] [ LUT V1    ]
      [ LUT V2   ] [ LUAZ REF  ]
"""

import argparse
import math

import cv2
import numpy as np


# 2x2 비교 이미지의 한 칸 크기
CELL_W = 640
CELL_H = 360


# ============================================================
# LUT 정규화
# ============================================================

def gaussian_smooth_1d(a, sigma=2.2):
    """1차원 배열에 가우시안 평활화를 적용한다. 양 끝은 끝값으로 패딩한다."""
    radius = int(math.ceil(3 * sigma))
    k = np.arange(-radius, radius + 1, dtype=np.float64)

    kernel = np.exp(-0.5 * (k / sigma) ** 2)
    kernel /= kernel.sum()

    padded = np.pad(a.astype(np.float64), (radius, radius), mode="edge")

    return np.convolve(padded, kernel, mode="valid")


def regularize_luts(
    lut_r,
    lut_g,
    lut_b,
    smooth_sigma=2.2,
    chroma_strength=0.65,
    correction_strength=0.72,
    max_slope=1.6,
):
    """V1 LUT를 다듬어 V2 LUT를 만든다.

    smooth_sigma        : 평활화 강도
    chroma_strength     : 채널별 차이를 남기는 비율 (1.0이면 V1의 채널 차이 그대로)
    correction_strength : 원본 대비 보정을 반영하는 비율 (1.0이면 보정 100%)
    max_slope           : 입력 1단계당 허용하는 최대 출력 증가량
    """
    x = np.arange(256, dtype=np.float64)

    r = gaussian_smooth_1d(lut_r, smooth_sigma)
    g = gaussian_smooth_1d(lut_g, smooth_sigma)
    b = gaussian_smooth_1d(lut_b, smooth_sigma)

    # 휘도 가중치(BT.601)로 묶은 공통 톤 곡선
    shared = 0.299 * r + 0.587 * g + 0.114 * b

    # 0과 255에서 0, 중간 톤에서 1에 가까운 가중치
    # → 검정/흰색 근처에서는 보정을 약하게 적용
    envelope = np.sin(np.pi * x / 255.0) ** 0.55

    result = {}

    for name, curve in [("r", r), ("g", g), ("b", b)]:
        # 채널 고유 보정은 일부만 남기고 나머지는 공통 톤 곡선 쪽으로 당김
        mixed = shared + chroma_strength * (curve - shared)

        # 원본 y = x와 혼합해 보정량을 줄임
        y = x + correction_strength * envelope * (mixed - x)

        y[0] = 0.0
        y[255] = 255.0

        y = np.clip(y, 0, 255)
        y = np.maximum.accumulate(y)  # 단조 증가 보장

        # 국소 기울기 제한
        for i in range(1, 256):
            max_allowed = y[i - 1] + max_slope
            if y[i] > max_allowed:
                y[i] = max_allowed

        # 기울기 제한 때문에 끝이 255에 못 미치면 192 이후 구간에 나눠 보충
        deficit = 255.0 - y[-1]
        if deficit > 0:
            start = 192
            y[start:] += np.linspace(0, deficit, 256 - start)

        y = np.maximum.accumulate(np.clip(y, 0, 255))
        y[-1] = 255.0

        result[name] = np.rint(y).astype(np.uint8)

    return result["r"], result["g"], result["b"]


def apply_rgb_lut(frame, lut_r, lut_g, lut_b):
    """채널별 LUT를 적용한다. OpenCV 이미지는 BGR 순서이므로 인덱스에 주의."""
    out = frame.copy()

    out[:, :, 2] = cv2.LUT(frame[:, :, 2], lut_r)
    out[:, :, 1] = cv2.LUT(frame[:, :, 1], lut_g)
    out[:, :, 0] = cv2.LUT(frame[:, :, 0], lut_b)

    return out


# ============================================================
# 비교 이미지
# ============================================================

def fit_to_cell(frame, cell_w=CELL_W, cell_h=CELL_H):
    """비율을 유지한 채 고정 크기 칸에 맞추고 남는 부분은 검은 여백으로 채운다."""
    h, w = frame.shape[:2]

    scale = min(cell_w / w, cell_h / h)

    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)

    canvas = np.zeros((cell_h, cell_w, 3), dtype=np.uint8)

    x0 = (cell_w - new_w) // 2
    y0 = (cell_h - new_h) // 2

    canvas[y0:y0 + new_h, x0:x0 + new_w] = resized

    return canvas


def add_label(frame, text):
    """이미지 상단에 검은 띠와 라벨 텍스트를 넣는다."""
    out = frame.copy()

    cv2.rectangle(out, (0, 0), (out.shape[1], 48), (0, 0, 0), -1)
    cv2.putText(
        out,
        text,
        (16, 34),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (0, 255, 0),
        2,
        cv2.LINE_AA,
    )

    return out


# ============================================================
# main
# ============================================================

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--lut", default="s10_to_luaz_rgb_lut.npz")
    parser.add_argument("--image", default="s10.jpg")
    parser.add_argument("--luaz-image", default="LUAZ.png")
    parser.add_argument("--out-lut", default="s10_to_luaz_rgb_lut_v2_regularized.npz")
    parser.add_argument("--out-image", default="s10_lut_v2_regularized.jpg")
    parser.add_argument("--out-compare", default="s10_lut_v1_vs_v2.jpg")
    parser.add_argument("--smooth", type=float, default=2.2)
    parser.add_argument("--chroma", type=float, default=0.65)
    parser.add_argument("--strength", type=float, default=0.72)
    parser.add_argument("--max-slope", type=float, default=1.6)

    args = parser.parse_args()

    # --- V1 LUT 읽기 → V2 생성 -----------------------------------
    data = np.load(args.lut)

    lut_r_v1 = data["lut_r"]
    lut_g_v1 = data["lut_g"]
    lut_b_v1 = data["lut_b"]

    lut_r_v2, lut_g_v2, lut_b_v2 = regularize_luts(
        lut_r_v1,
        lut_g_v1,
        lut_b_v1,
        smooth_sigma=args.smooth,
        chroma_strength=args.chroma,
        correction_strength=args.strength,
        max_slope=args.max_slope,
    )

    np.savez(args.out_lut, lut_r=lut_r_v2, lut_g=lut_g_v2, lut_b=lut_b_v2)

    # --- 테스트 이미지에 V1/V2 적용 ------------------------------
    img = cv2.imread(args.image)
    if img is None:
        raise RuntimeError(f"이미지 읽기 실패: {args.image}")

    luaz_img = cv2.imread(args.luaz_image)
    if luaz_img is None:
        raise RuntimeError(f"이미지 읽기 실패: {args.luaz_image}")

    v1 = apply_rgb_lut(img, lut_r_v1, lut_g_v1, lut_b_v1)
    v2 = apply_rgb_lut(img, lut_r_v2, lut_g_v2, lut_b_v2)

    cv2.imwrite(args.out_image, v2)

    # --- 2x2 비교 이미지 -----------------------------------------
    original_panel = add_label(fit_to_cell(img), "ORIGINAL")
    v1_panel = add_label(fit_to_cell(v1), "LUT V1")
    v2_panel = add_label(fit_to_cell(v2), "LUT V2 REGULARIZED")
    luaz_panel = add_label(fit_to_cell(luaz_img), "LUAZ REFERENCE")

    top = np.hstack([original_panel, v1_panel])
    bottom = np.hstack([v2_panel, luaz_panel])
    compare = np.vstack([top, bottom])

    cv2.imwrite(args.out_compare, compare)

    # --- V1/V2 LUT 비교 출력 -------------------------------------
    # max local step: 입력 1단계당 출력이 최대 몇 단계 뛰는지 (잡음 증폭 지표)
    check = np.array([0, 16, 32, 64, 96, 128, 160, 192, 224, 255])

    print()
    print("===== V1 -> V2 LUT CHECK =====")

    for name, old, new in [
        ("R", lut_r_v1, lut_r_v2),
        ("G", lut_g_v1, lut_g_v2),
        ("B", lut_b_v1, lut_b_v2),
    ]:
        print()
        print(name)
        print("V1:", old[check])
        print("V2:", new[check])
        print("V2 max local step:", np.diff(new.astype(np.int16)).max())

    print()
    print("saved LUT:", args.out_lut)
    print("saved image:", args.out_image)
    print("saved compare:", args.out_compare)

    # --- 화면 확인 (q 또는 ESC로 종료) ---------------------------
    cv2.imshow("Original | LUT V1 | LUT V2", compare)

    print()
    print("q / ESC = exit")

    while True:
        key = cv2.waitKey(0) & 0xFF
        if key in (ord("q"), 27):
            break

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
