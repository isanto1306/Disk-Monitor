FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN apk add --no-cache \
    tzdata iproute2 iproute2-ss smartmontools \
    hdparm \
    nvme-cli \
    ethtool \
    hwdata-pci \
    dmidecode

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY BETA_VERSION /app/BETA_VERSION
COPY app/wake_audit.py /app/wake_audit.py
COPY app/main.py /app/main.py
COPY app/entrypoint.py /app/entrypoint.py
COPY app/entrypoint_header_stable.py /app/entrypoint_header_stable.py
COPY app/email_notifications.py /app/email_notifications.py
COPY app/benchmark.py /app/benchmark.py
COPY app/board_info.py /app/board_info.py
COPY app/network_drives.py /app/network_drives.py
COPY app/network_activity.py /app/network_activity.py
COPY app/report_summary.py /app/report_summary.py
COPY app/io_diagnosis.py /app/io_diagnosis.py
COPY app/io_activity.py /app/io_activity.py
COPY app/stability.py /app/stability.py
COPY app/system_analysis.py /app/system_analysis.py
COPY app/power_profiles.json /app/power_profiles.json
COPY static/ /app/static/
RUN python -m py_compile /app/wake_audit.py /app/report_summary.py /app/io_diagnosis.py /app/network_activity.py /app/io_activity.py /app/benchmark.py /app/board_info.py /app/main.py /app/entrypoint.py /app/entrypoint_header_stable.py /app/email_notifications.py /app/system_analysis.py
RUN mkdir -p /app/cache

EXPOSE 8999

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8999/api/auth/status', timeout=3).read()" || exit 1

CMD ["uvicorn", "entrypoint_header_stable:app", "--host", "0.0.0.0", "--port", "8999", "--no-server-header", "--no-access-log"]
