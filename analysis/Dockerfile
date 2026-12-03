FROM python:3.13-slim
RUN pip install --no-cache-dir matplotlib==3.10.*
WORKDIR /analysis
ENTRYPOINT ["python", "-u", "/analysis/analyze.py"]
