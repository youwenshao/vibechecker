FROM python:3.12.16-slim-bookworm
RUN apt-get update -qq \
    && apt-get install --no-install-recommends -y ffmpeg espeak-ng \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir \
    httpx==0.28.1 pydantic==2.14.4 PyYAML==6.0.3 webrtcvad-wheels==2.0.14.post1 \
    numpy==2.5.5 onnxruntime==1.32.0 "onnx-asr[cpu]==0.12.0" rapidfuzz==3.14.6 kokoro-onnx==0.6.1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONPATH=/media:/eval-src
