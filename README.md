<h1 align="center">OMX–UMI</h1>

<p align="center"><strong>스마트폰 수집기를 활용한 로봇 모방학습</strong></p>

Galaxy S10으로 수집한 RGB 영상과 ARCore 기반 동작 궤적을 학습 데이터로 변환하고, [UMI](https://umi-gripper.github.io/?utm_source=chatgpt.com) 기반 Diffusion Policy를 학습·실행합니다. 스마트폰을 활용한 시연 데이터 수집부터 카메라 보정, GPU 학습, 5축 로봇 OMX-AI 연동까지의 파이프라인을 구축했습니다.

MuJoCo 기반 시뮬레이션 환경에서는 물체를 집어 목표 통으로 옮기는 Pick-and-Place 작업을 수행하며, 영상 전처리 방식과 모델 구성에 따른 정책 성능을 비교·검증할 수 있도록 구성했습니다.

<p align="center">Python · PyTorch · ARCore · OpenCV · ROS 2 · MuJoCo</p>

<p align="center">
  <img src="media/g0-policy-rollout.gif" alt="학습한 정책으로 물체를 잡아 목표 통 위치까지 옮기는 MuJoCo 실행" width="480">
</p>
<p align="center"><sub>MuJoCo 정책 실행 · 물체 파지 후 목표 통 위치까지 이동 · 1.5배속</sub></p>

## 시연 수집

Galaxy S10으로 RGB 영상과 ARCore 카메라 자세를 기록합니다. 촬영 시각에 맞춰 영상과 자세를 정렬하고, 카메라 기준 궤적을 손끝 기준으로 변환해 학습 데이터로 사용합니다.

<p align="center">
  <img src="media/collector-demo.gif" alt="수집기 카메라로 기록한 실제 물체 파지 시연" width="560">
</p>
<p align="center"><sub>실제 수집기 카메라 영상 · 1.5배속</sub></p>

## 주요 구성

- **데이터 처리** · RGB·자세의 시간 정렬, 추적 상태 확인 및 Zarr 변환
- **영상 보정** · 스마트폰과 LUAZ-1080 웹캠의 렌즈·화각·색상 차이 보정
- **정책 학습** · CLIP ViT와 1D Conditional U-Net 기반 Diffusion Policy
- **실행·평가** · 5축 OMX-AI 실행 구조와 MuJoCo 정책 비교 환경

## 코드 구성

| 경로 | 내용 |
| --- | --- |
| [Tiger/](Tiger/) | Android 시연 수집 앱 |
| [cpu_server/](cpu_server/) | 데이터 수신·정렬·품질 검사 |
| [camera_matching/](camera_matching/) | 카메라 캘리브레이션과 영상 변환 |
| [color_matching/](color_matching/) | 스마트폰·웹캠 색상 정합 |
| [gpu_server/omx-umi-sim/](gpu_server/omx-umi-sim/) | 정책 학습과 MuJoCo 실행·평가 |
| [jetson/](jetson/) | Jetson 추론과 실물 로봇 제어 |
