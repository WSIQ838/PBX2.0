FROM python:3.12-slim
RUN groupadd -g 10001 pbx && useradd -u 10001 -g 10001 -M pbx \
    && mkdir -p /data /generated /app && chown pbx:pbx /data /generated
WORKDIR /app
COPY pbx.py routing.py index.html routing.html ./
USER 10001:10001
EXPOSE 8080
CMD ["python", "-u", "pbx.py"]
