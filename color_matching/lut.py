"""S10 → LUAZ 채널별 색 보정 LUT(V1) 생성.

같은 회색 차트를 Galaxy S10과 LUAZ 웹캠으로 촬영한 두 이미지에서
4x4 패치의 RGB 평균을 뽑고, 채널마다 "S10 값 → LUAZ 값" 대응을
단조 증가 곡선으로 맞춰 0~255 LUT를 만든다.

입력  : s10.jpg, LUAZ.png (기하 보정을 거친 같은 장면의 차트 사진)
출력  : s10_to_luaz_rgb_lut.npz (lut_r, lut_g, lut_b)
        s10_lut_corrected.jpg, s10_lut_compare.jpg
        s10_patch_debug.jpg, luaz_patch_debug.jpg (패치 위치 확인용)
"""

import cv2
import numpy as np
from sklearn.isotonic import IsotonicRegression


# ============================================================
# 입출력 경로
# ============================================================

S10_PATH = "s10.jpg"
LUAZ_PATH = "LUAZ.png"

OUTPUT_CORRECTED = "s10_lut_corrected.jpg"
OUTPUT_COMPARE = "s10_lut_compare.jpg"
OUTPUT_LUT = "s10_to_luaz_rgb_lut.npz"

OUTPUT_S10_DEBUG = "s10_patch_debug.jpg"
OUTPUT_LUAZ_DEBUG = "luaz_patch_debug.jpg"


# ============================================================
# 회색 차트 패치 좌표 (x, y, w, h)
#
# 아래 기준 해상도의 촬영 이미지에서 직접 지정한 값이다.
#   S10  : 2048 x 1152
#   LUAZ : 2048 x 1150
# 해상도가 다른 이미지를 넣으면 scale_rects()로 비율에 맞춰 변환한다.
# 4행 x 4열, 행 단위로 같은 순서의 패치가 S10/LUAZ에서 서로 대응한다.
# ============================================================

S10_BASE_SIZE = (2048, 1152)
LUAZ_BASE_SIZE = (2048, 1150)

S10_RECTS = [
    [(590, 161, 124, 140), (726, 165, 119, 140), (857, 169, 116, 139), (983, 173, 117, 138)],
    [(583, 311, 129, 148), (724, 314, 122, 147), (858, 318, 120, 144), (987, 321, 120, 142)],
    [(576, 471, 134, 156), (722, 472, 125, 153), (860, 474, 123, 150), (992, 475, 124, 149)],
    [(567, 639, 139, 168), (717, 638, 130, 165), (861, 637, 127, 163), (997, 637, 129, 160)],
]

LUAZ_RECTS = [
    [(761, 140, 101, 116), (869, 147, 97, 114), (972, 153, 98, 115), (1079, 158, 94, 113)],
    [(755, 259, 104, 120), (866, 264, 99, 120), (974, 271, 97, 118), (1080, 276, 96, 116)],
    [(749, 384, 106, 125), (862, 389, 102, 123), (973, 394, 100, 123), (1081, 399, 102, 124)],
    [(742, 514, 111, 136), (858, 519, 104, 130), (972, 523, 110, 128), (1082, 519, 104, 135)],
]


# ============================================================
# 패치 좌표 / 샘플링
# ============================================================

def scale_rects(rects, base_size, current_size):
    """기준 해상도에서 지정한 패치 좌표를 현재 이미지 해상도에 맞게 변환한다.

    base_size, current_size: (width, height)
    """
    base_w, base_h = base_size
    cur_w, cur_h = current_size

    sx = cur_w / base_w
    sy = cur_h / base_h

    scaled = []
    for row in rects:
        scaled_row = []
        for x, y, w, h in row:
            scaled_row.append((
                int(round(x * sx)),
                int(round(y * sy)),
                int(round(w * sx)),
                int(round(h * sy)),
            ))
        scaled.append(scaled_row)

    return scaled


def sample_center_rgb(img, rect, center_ratio=0.45):
    """패치 중앙 영역의 RGB 평균을 반환한다.

    패치 테두리, 인쇄 글자, 종이 경계, 조명 그라데이션의 영향을 줄이려고
    가운데 center_ratio 비율만 평균한다.
    """
    x, y, w, h = rect

    margin = (1.0 - center_ratio) / 2.0

    x0 = int(x + w * margin)
    x1 = int(x + w * (1.0 - margin))
    y0 = int(y + h * margin)
    y1 = int(y + h * (1.0 - margin))

    roi = img[y0:y1, x0:x1]

    if roi.size == 0:
        raise RuntimeError(f"잘못된 ROI: {rect}")

    # OpenCV 이미지는 BGR 순서이므로 RGB로 뒤집어 반환
    mean_bgr = roi.reshape(-1, 3).mean(axis=0)
    return mean_bgr[::-1]


# ============================================================
# LUT 생성 / 적용
# ============================================================

def make_lut(src_values, dst_values):
    """한 채널의 (S10 값, LUAZ 값) 대응점으로 0~255 LUT를 만든다.

    1. Isotonic Regression으로 대응점을 단조 증가하도록 맞춘다.
       (입력이 밝아졌는데 출력이 어두워지는 측정 잡음 제거)
    2. 입력값이 0.5 미만으로 가까운 점은 평균으로 합친다.
       (보간 시 기울기가 무한대로 튀는 것 방지)
    3. 패치 범위 밖(0 근처, 255 근처)은 양 끝 기울기로 외삽한다.
    4. 0~255 전 구간을 선형 보간해 uint8 LUT로 만든다.
    """
    src = np.asarray(src_values, dtype=np.float64)
    dst = np.asarray(dst_values, dtype=np.float64)

    order = np.argsort(src)
    src = src[order]
    dst = dst[order]

    iso = IsotonicRegression(increasing=True, out_of_bounds="clip")
    dst_mono = iso.fit_transform(src, dst)

    # 입력값이 거의 같은 대응점 병합
    xs = []
    ys = []
    for x, y in zip(src, dst_mono):
        x = float(x)
        y = float(y)
        if len(xs) > 0 and abs(x - xs[-1]) < 0.5:
            ys[-1] = (ys[-1] + y) / 2.0
        else:
            xs.append(x)
            ys.append(y)

    xs = np.asarray(xs)
    ys = np.asarray(ys)

    if len(xs) < 2:
        raise RuntimeError("유효한 patch 값이 너무 적음")

    # 패치가 덮지 못한 어두운/밝은 끝은 가장 가까운 두 점의 기울기로 외삽
    low_slope = (ys[1] - ys[0]) / (xs[1] - xs[0] + 1e-8)
    high_slope = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2] + 1e-8)

    y0 = ys[0] + low_slope * (0 - xs[0])
    y255 = ys[-1] + high_slope * (255 - xs[-1])

    y0 = np.clip(y0, 0, 255)
    y255 = np.clip(y255, 0, 255)

    xp = np.concatenate([[0], xs, [255]])
    yp = np.concatenate([[y0], ys, [y255]])

    # 외삽 끝점까지 포함해 단조 증가를 최종 보장
    yp = np.maximum.accumulate(yp)

    lut = np.interp(np.arange(256), xp, yp)
    lut = np.clip(lut, 0, 255).astype(np.uint8)

    return lut


def apply_rgb_lut(img, lut_r, lut_g, lut_b):
    """채널별 LUT를 적용한다. OpenCV 이미지는 BGR 순서이므로 인덱스에 주의."""
    out = img.copy()

    out[:, :, 2] = cv2.LUT(img[:, :, 2], lut_r)
    out[:, :, 1] = cv2.LUT(img[:, :, 1], lut_g)
    out[:, :, 0] = cv2.LUT(img[:, :, 0], lut_b)

    return out


# ============================================================
# 디버그 시각화
# ============================================================

def draw_debug_rects(img, rects, filename):
    """패치 전체 영역(빨강)과 실제 평균을 내는 중앙 영역(초록)을 그려 저장한다."""
    debug = img.copy()

    for row_idx, row in enumerate(rects):
        for col_idx, rect in enumerate(row):
            x, y, w, h = rect

            cv2.rectangle(debug, (x, y), (x + w, y + h), (0, 0, 255), 5)

            # sample_center_rgb()와 같은 비율로 중앙 영역 표시
            center_ratio = 0.45
            margin = (1.0 - center_ratio) / 2.0

            x0 = int(x + w * margin)
            x1 = int(x + w * (1.0 - margin))
            y0 = int(y + h * margin)
            y1 = int(y + h * (1.0 - margin))

            cv2.rectangle(debug, (x0, y0), (x1, y1), (0, 255, 0), 4)

            cv2.putText(
                debug,
                f"{row_idx},{col_idx}",
                (x, y - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (255, 0, 0),
                2,
            )

    cv2.imwrite(filename, debug)


# ============================================================
# main
# ============================================================

def main():
    # --- 이미지 읽기 ---------------------------------------------
    s10 = cv2.imread(S10_PATH)
    luaz = cv2.imread(LUAZ_PATH)

    if s10 is None:
        raise RuntimeError(f"{S10_PATH} 읽기 실패")
    if luaz is None:
        raise RuntimeError(f"{LUAZ_PATH} 읽기 실패")

    print()
    print("S10 :", s10.shape)
    print("LUAZ:", luaz.shape)

    # --- 패치 좌표를 현재 해상도에 맞춤 --------------------------
    s10_h, s10_w = s10.shape[:2]
    luaz_h, luaz_w = luaz.shape[:2]

    s10_rects_scaled = scale_rects(S10_RECTS, S10_BASE_SIZE, (s10_w, s10_h))
    luaz_rects_scaled = scale_rects(LUAZ_RECTS, LUAZ_BASE_SIZE, (luaz_w, luaz_h))

    # 패치가 차트 칸 안에 제대로 들어갔는지 눈으로 확인하는 용도
    draw_debug_rects(s10, s10_rects_scaled, OUTPUT_S10_DEBUG)
    draw_debug_rects(luaz, luaz_rects_scaled, OUTPUT_LUAZ_DEBUG)

    print()
    print("patch debug 이미지 저장:")
    print(" ", OUTPUT_S10_DEBUG)
    print(" ", OUTPUT_LUAZ_DEBUG)

    # --- 패치 RGB 샘플링 (16개 대응점) ---------------------------
    s10_samples = []
    luaz_samples = []

    for row in range(4):
        for col in range(4):
            s10_rgb = sample_center_rgb(s10, s10_rects_scaled[row][col])
            luaz_rgb = sample_center_rgb(luaz, luaz_rects_scaled[row][col])

            s10_samples.append(s10_rgb)
            luaz_samples.append(luaz_rgb)

    s10_samples = np.asarray(s10_samples)
    luaz_samples = np.asarray(luaz_samples)

    print()
    print("===== PATCH RGB =====")
    for i, (s, l) in enumerate(zip(s10_samples, luaz_samples)):
        print(
            f"{i:02d}"
            f" | S10 R={s[0]:6.1f} G={s[1]:6.1f} B={s[2]:6.1f}"
            f" | LUAZ R={l[0]:6.1f} G={l[1]:6.1f} B={l[2]:6.1f}"
        )

    # --- 채널별 LUT 생성 -----------------------------------------
    lut_r = make_lut(s10_samples[:, 0], luaz_samples[:, 0])
    lut_g = make_lut(s10_samples[:, 1], luaz_samples[:, 1])
    lut_b = make_lut(s10_samples[:, 2], luaz_samples[:, 2])

    # 대표 입력값에서 LUT 출력 확인
    check_values = np.array([0, 64, 128, 192, 255])

    print()
    print("===== LUT CHECK =====")
    print("Input", check_values)
    print("R", lut_r[check_values])
    print("G", lut_g[check_values])
    print("B", lut_b[check_values])

    np.savez(OUTPUT_LUT, lut_r=lut_r, lut_g=lut_g, lut_b=lut_b)

    print()
    print("LUT 저장:", OUTPUT_LUT)

    # --- S10 이미지에 적용 ---------------------------------------
    corrected = apply_rgb_lut(s10, lut_r, lut_g, lut_b)
    cv2.imwrite(OUTPUT_CORRECTED, corrected)
    print("보정 결과 저장:", OUTPUT_CORRECTED)

    # --- 원본 | 보정 결과 비교 이미지 ----------------------------
    preview_width = 900
    scale = preview_width / s10.shape[1]
    preview_height = int(s10.shape[0] * scale)

    before = cv2.resize(s10, (preview_width, preview_height))
    after = cv2.resize(corrected, (preview_width, preview_height))

    compare = np.hstack([before, after])

    cv2.putText(compare, "S10 ORIGINAL", (20, 45), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)
    cv2.putText(
        compare,
        "S10 -> LUAZ LUT",
        (preview_width + 20, 45),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.2,
        (0, 255, 0),
        3,
    )

    cv2.imwrite(OUTPUT_COMPARE, compare)
    print("비교 이미지 저장:", OUTPUT_COMPARE)

    # --- 화면 확인 (q 또는 ESC로 종료) ---------------------------
    cv2.imshow("Before | After", compare)

    print()
    print("q 또는 ESC 누르면 종료")

    while True:
        key = cv2.waitKey(0) & 0xFF
        if key == ord("q") or key == 27:
            break

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
