FROM python:3.13-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces runs containers as UID 1000; other hosts accept it too.
RUN useradd --create-home --uid 1000 oma
WORKDIR /app

# CPU-only PyTorch. The default Linux wheels include CUDA and are several GB larger.
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Package detector runtime. --no-deps keeps opencv-python out (it clashes with opencv-python-headless).
RUN pip install --no-cache-dir --no-deps ultralytics==8.4.230

USER oma
# Download the OCR models at build time so the first scan does not wait for them.
RUN python -c "import easyocr; easyocr.Reader(['id', 'en'], gpu=False, verbose=False)"

COPY --chown=oma:oma . .

EXPOSE 7860
CMD ["sh", "-c", "streamlit run app/main.py --server.address 0.0.0.0 --server.port ${PORT:-7860} --server.headless true"]
