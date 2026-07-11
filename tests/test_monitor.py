from datetime import datetime, timedelta, timezone

import monitor


NOW = datetime(2026, 7, 11, 20, 0, tzinfo=timezone.utc)


def http_result(available=True, latency_ms=300):
    return {
        "available": available,
        "http_status": 200 if available else None,
        "latency_ms": latency_ms,
    }


def ssl_result(valid=True, days_remaining=60):
    return {
        "enabled": True,
        "valid": valid,
        "days_remaining": days_remaining,
    }


def service_result(status="operational", available=True, checked_at=None):
    return {
        "id": "ufc-quixada",
        "name": "UFC Quixadá",
        "url": "https://www.quixada.ufc.br/",
        "status": status,
        "available": available,
        "http_status": 200 if available else None,
        "latency_ms": 350,
        "final_url": "https://www.quixada.ufc.br/" if available else None,
        "ssl": {
            "enabled": True,
            "valid": available,
            "expires_at": "2026-09-01T00:00:00Z" if available else None,
            "days_remaining": 51 if available else None,
            "error": None if available else "Falha SSL",
        },
        "checked_at": monitor.isoformat(checked_at or NOW),
        "error": None if available else "Falha HTTP",
    }


def test_classifica_servico_operacional():
    status = monitor.classify_status(
        http_result(), ssl_result(), latency_warning_ms=2000, ssl_warning_days=14
    )

    assert status == "operational"


def test_classifica_latencia_alta_como_degradada():
    status = monitor.classify_status(
        http_result(latency_ms=2500),
        ssl_result(),
        latency_warning_ms=2000,
        ssl_warning_days=14,
    )

    assert status == "degraded"


def test_classifica_indisponibilidade_como_outage():
    status = monitor.classify_status(
        http_result(available=False),
        ssl_result(),
        latency_warning_ms=2000,
        ssl_warning_days=14,
    )

    assert status == "outage"


def test_historico_remove_registros_anteriores_ao_periodo():
    old_record = {
        "service_id": "ufc-quixada",
        "checked_at": monitor.isoformat(NOW - timedelta(days=8)),
        "status": "operational",
        "available": True,
    }

    history = monitor.append_history(
        [old_record], [service_result()], now=NOW, retention_days=7
    )

    assert len(history) == 1
    assert history[0]["checked_at"] == monitor.isoformat(NOW)


def test_payload_calcula_uptime_e_incidentes():
    history = [
        {
            "service_id": "ufc-quixada",
            "checked_at": monitor.isoformat(NOW - timedelta(hours=2)),
            "status": "operational",
            "available": True,
        },
        {
            "service_id": "ufc-quixada",
            "checked_at": monitor.isoformat(NOW - timedelta(hours=1)),
            "status": "outage",
            "available": False,
        },
        {
            "service_id": "ufc-quixada",
            "checked_at": monitor.isoformat(NOW),
            "status": "operational",
            "available": True,
        },
    ]

    payload = monitor.build_payload([service_result()], history, NOW)
    service = payload["services"][0]

    assert service["uptime_percent"] == 66.67
    assert service["incident_count"] == 1
    assert payload["overall_status"] == "operational"


def test_monitor_nao_exibe_falso_alerta_quando_ssl_dedicado_e_valido(monkeypatch):
    monkeypatch.setattr(
        monitor,
        "probe_http",
        lambda url, timeout: {
            "available": True,
            "http_status": 200,
            "latency_ms": 500,
            "final_url": url,
            "tls_verified": False,
            "error": "O pacote HTTP não validou o certificado.",
        },
    )
    monkeypatch.setattr(
        monitor,
        "probe_ssl",
        lambda url, timeout, now: {
            "enabled": True,
            "valid": True,
            "expires_at": "2026-11-11T17:36:10Z",
            "days_remaining": 122,
            "error": None,
        },
    )

    result = monitor.monitor_site(
        {
            "id": "ufc-quixada",
            "name": "UFC Quixadá",
            "url": "https://www.quixada.ufc.br/",
        },
        {},
        NOW,
    )

    assert result["status"] == "operational"
    assert result["error"] is None
