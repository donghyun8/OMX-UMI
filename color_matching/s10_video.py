"""S10 시연 영상 전체에 색 보정 LUT를 프레임 단위로 적용.

이미지 한 장에서 확인한 LUT를 실제 수집 영상에 적용했을 때
프레임마다 색이 안정적으로 유지되는지 확인하기 위한 스크립트다.

입력: s10_input.mp4, s10_to_luaz_rgb_lut.npz
출력: s10_lut_corrected.mp4
"""

import cv2
import numpy as np


INPUT_VIDEO = "s10_input.mp4"
OUTPUT_VIDEO = "s10_lut_corrected.mp4"
LUT_PATH = "s10_to_luaz_rgb_lut.npz"


def load_lut(path):
    """lut.py / regularize.py가 저장한 .npz에서 채널별 LUT를 읽는다."""
    data = np.load(path)

    lut_r = data["lut_r"]
    lut_g = data["lut_g"]
    lut_b = data["lut_b"]

    return lut_r, lut_g, lut_b


def apply_rgb_lut(frame, lut_r, lut_g, lut_b):
    """채널별 LUT를 적용한다. OpenCV 이미지는 BGR 순서이므로 인덱스에 주의."""
    out = frame.copy()

    out[:, :, 2] = cv2.LUT(frame[:, :, 2], lut_r)
    out[:, :, 1] = cv2.LUT(frame[:, :, 1], lut_g)
    out[:, :, 0] = cv2.LUT(frame[:, :, 0], lut_b)

    return out


def main():
    lut_r, lut_g, lut_b = load_lut(LUT_PATH)

    cap = cv2.VideoCapture(INPUT_VIDEO)
    if not cap.isOpened():
        raise RuntimeError(f"영상 열기 실패: {INPUT_VIDEO}")

    fps = cap.get(cv2.CAP_PROP_FPS)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    print("FPS:", fps)
    print("Resolution:", width, "x", height)
    print("Frames:", frame_count)

    # 입력과 같은 FPS·해상도로 mp4 저장
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(OUTPUT_VIDEO, fourcc, fps, (width, height))

    if not writer.isOpened():
        raise RuntimeError("VideoWriter 생성 실패")

    frame_idx = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break

        corrected = apply_rgb_lut(frame, lut_r, lut_g, lut_b)
        writer.write(corrected)

        frame_idx += 1
        if frame_idx % 100 == 0:
            print(f"{frame_idx} / {frame_count}")

    cap.release()
    writer.release()

    print()
    print("완료")
    print("saved:", OUTPUT_VIDEO)


if __name__ == "__main__":
    main()
