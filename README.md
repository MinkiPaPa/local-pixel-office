# Local Pixel Office

macOS용 **픽셀 아트 가상 오피스** 앱입니다. 로컬 LLM **Ollama**와 연동해 AI 에이전트를 생성하고, 오피스 캔버스에서 캐릭터 애니메이션으로 상태를 시각화합니다.

## 빠른 시작

```bash
cd python-app
chmod +x run.sh
./run.sh
```

## 요구 사항

- macOS 12+
- Python 3.11+
- [Ollama](https://ollama.com/) (`ollama serve` 실행 중)

## 프로젝트 구조

```
local-pixel-office/
├── python-app/          # 메인 앱 (PyQt6 + Ollama)
│   ├── assets/          # 스프라이트, 레이아웃, 가구 manifest
│   ├── local_pixel_office/
│   └── run.sh
├── LICENSE
└── README.md
```

자세한 사용법은 [python-app/README.md](python-app/README.md)를 참고하세요.

## 라이선스

MIT
