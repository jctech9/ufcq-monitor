import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import ssl
import time
from urllib.parse import urlparse
import warnings

import requests
from urllib3.exceptions import InsecureRequestWarning


DEFAULT_CONFIG = Path("sites.json")
DEFAULT_HISTORY = Path("data/history.json")
DEFAULT_OUTPUT = Path("site/status.json")
USER_AGENT = "ufcq-monitor/1.0 (+https://github.com/jctech9/ufcq-monitor)"
STATUS_PRIORITY = {"operational": 0, "degraded": 1, "outage": 2}


def utc_now():
    return datetime.now(timezone.utc)


def isoformat(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def load_config(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    sites = data.get("sites", [])
    if not sites:
        raise ValueError("A configuração precisa conter ao menos um site.")

    required = {"id", "name", "url"}
    for site in sites:
        missing = required.difference(site)
        if missing:
            raise ValueError(
                f"Configuração de site incompleta: {', '.join(sorted(missing))}."
            )

    return data


def load_history(path):
    path = Path(path)
    if not path.exists():
        return []

    try:
        history = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []

    return history if isinstance(history, list) else []


def probe_http(url, timeout):
    started_at = time.perf_counter()
    try:
        response = requests.get(
            url,
            allow_redirects=True,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
        latency_ms = round((time.perf_counter() - started_at) * 1000)
        return {
            "available": 200 <= response.status_code < 400,
            "http_status": response.status_code,
            "latency_ms": latency_ms,
            "final_url": response.url,
            "tls_verified": True,
            "error": None,
        }
    except requests.exceptions.SSLError:
        # A segunda tentativa mede disponibilidade sem esconder a falha do SSL.
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", InsecureRequestWarning)
                response = requests.get(
                    url,
                    allow_redirects=True,
                    headers={"User-Agent": USER_AGENT},
                    timeout=timeout,
                    verify=False,
                )
            latency_ms = round((time.perf_counter() - started_at) * 1000)
            return {
                "available": 200 <= response.status_code < 400,
                "http_status": response.status_code,
                "latency_ms": latency_ms,
                "final_url": response.url,
                "tls_verified": False,
                "error": "O site respondeu, mas o certificado SSL não foi validado.",
            }
        except requests.RequestException as error:
            return http_failure(started_at, error)
    except requests.RequestException as error:
        return http_failure(started_at, error)


def http_failure(started_at, error):
    return {
        "available": False,
        "http_status": None,
        "latency_ms": round((time.perf_counter() - started_at) * 1000),
        "final_url": None,
        "tls_verified": False,
        "error": f"Falha HTTP: {type(error).__name__}.",
    }


def probe_ssl(url, timeout, now=None):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return {
            "enabled": False,
            "valid": None,
            "expires_at": None,
            "days_remaining": None,
            "error": None,
        }

    now = now or utc_now()
    port = parsed.port or 443
    context = ssl.create_default_context()

    try:
        with socket.create_connection((parsed.hostname, port), timeout=timeout) as sock:
            with context.wrap_socket(sock, server_hostname=parsed.hostname) as secure_sock:
                certificate = secure_sock.getpeercert()

        expires_at = datetime.strptime(
            certificate["notAfter"], "%b %d %H:%M:%S %Y %Z"
        ).replace(tzinfo=timezone.utc)
        days_remaining = max(0, int((expires_at - now).total_seconds() // 86400))
        return {
            "enabled": True,
            "valid": expires_at > now,
            "expires_at": isoformat(expires_at),
            "days_remaining": days_remaining,
            "error": None,
        }
    except ssl.SSLCertVerificationError:
        return {
            "enabled": True,
            "valid": False,
            "expires_at": None,
            "days_remaining": None,
            "error": "O certificado SSL não pôde ser validado.",
        }
    except (OSError, KeyError, ValueError):
        return {
            "enabled": True,
            "valid": False,
            "expires_at": None,
            "days_remaining": None,
            "error": "Não foi possível consultar o certificado SSL.",
        }


def classify_status(http_result, ssl_result, latency_warning_ms, ssl_warning_days):
    if not http_result["available"]:
        return "outage"

    ssl_warning = ssl_result["enabled"] and (
        not ssl_result["valid"]
        or ssl_result["days_remaining"] is None
        or ssl_result["days_remaining"] <= ssl_warning_days
    )
    if ssl_warning or http_result["latency_ms"] >= latency_warning_ms:
        return "degraded"

    return "operational"


def monitor_site(site, defaults, now=None):
    now = now or utc_now()
    timeout = site.get("timeout_seconds", defaults.get("timeout_seconds", 15))
    latency_warning_ms = site.get(
        "latency_warning_ms", defaults.get("latency_warning_ms", 2000)
    )
    ssl_warning_days = site.get(
        "ssl_warning_days", defaults.get("ssl_warning_days", 14)
    )

    http_result = probe_http(site["url"], timeout)
    ssl_result = probe_ssl(site["url"], timeout, now)
    status = classify_status(
        http_result, ssl_result, latency_warning_ms, ssl_warning_days
    )

    error = None
    if not http_result["available"]:
        error = http_result["error"]
    elif ssl_result["enabled"] and not ssl_result["valid"]:
        error = ssl_result["error"] or http_result["error"]
    return {
        "id": site["id"],
        "name": site["name"],
        "url": site["url"],
        "status": status,
        "available": http_result["available"],
        "http_status": http_result["http_status"],
        "latency_ms": http_result["latency_ms"],
        "final_url": http_result["final_url"],
        "ssl": ssl_result,
        "checked_at": isoformat(now),
        "error": error,
    }


def append_history(history, results, now=None, retention_days=7):
    now = now or utc_now()
    cutoff = now - timedelta(days=retention_days)
    new_records = [
        {
            "service_id": result["id"],
            "checked_at": result["checked_at"],
            "status": result["status"],
            "available": result["available"],
            "http_status": result["http_status"],
            "latency_ms": result["latency_ms"],
            "ssl_valid": result["ssl"]["valid"],
            "error": result["error"],
        }
        for result in results
    ]

    retained = []
    for record in [*history, *new_records]:
        try:
            checked_at = datetime.fromisoformat(
                record["checked_at"].replace("Z", "+00:00")
            )
        except (KeyError, TypeError, ValueError):
            continue
        if checked_at >= cutoff:
            retained.append(record)

    return retained


def count_incidents(records):
    incidents = 0
    previous_available = True
    for record in sorted(records, key=lambda item: item["checked_at"]):
        available = record.get("available", False)
        if not available and previous_available:
            incidents += 1
        previous_available = available
    return incidents


def build_payload(results, history, generated_at=None):
    generated_at = generated_at or utc_now()
    overall_status = max(
        (result["status"] for result in results),
        key=lambda status: STATUS_PRIORITY[status],
    )

    services = []
    for result in results:
        records = [
            record for record in history if record["service_id"] == result["id"]
        ]
        available_checks = sum(record.get("available", False) for record in records)
        uptime_percent = (
            round((available_checks / len(records)) * 100, 2) if records else None
        )
        services.append(
            {
                **result,
                "uptime_percent": uptime_percent,
                "total_checks": len(records),
                "incident_count": count_incidents(records),
            }
        )

    return {
        "generated_at": isoformat(generated_at),
        "overall_status": overall_status,
        "services": services,
        "history": sorted(history, key=lambda item: item["checked_at"], reverse=True),
    }


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run(config_path, history_path, output_path):
    config = load_config(config_path)
    now = utc_now()
    results = [
        monitor_site(site, config.get("defaults", {}), now)
        for site in config["sites"]
    ]
    history = append_history(
        load_history(history_path),
        results,
        now,
        config.get("history_retention_days", 7),
    )
    payload = build_payload(results, history, now)
    write_json(history_path, history)
    write_json(output_path, payload)

    for result in results:
        print(
            f"{result['name']}: {result['status']} | "
            f"HTTP {result['http_status'] or '-'} | {result['latency_ms']} ms"
        )
    return payload


def parse_args():
    parser = argparse.ArgumentParser(description="Monitora sites e gera o status público.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--history", type=Path, default=DEFAULT_HISTORY)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        run(args.config, args.history, args.output)
        return 0
    except Exception as error:
        print(f"Falha ao executar monitor: {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
