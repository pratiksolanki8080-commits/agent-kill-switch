FROM python:3.12-slim
WORKDIR /lab
COPY pyproject.toml README.md LICENSE ./
COPY killswitch/ killswitch/
COPY replayfence/ replayfence/
RUN pip install --no-cache-dir ".[dev,postgres,frameworks]"
COPY tests/ tests/
COPY lab/results/ lab/results/
USER 65534
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
