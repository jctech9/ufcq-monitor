# UFCQ Monitor

Página pública de monitoramento da disponibilidade do site da UFC Quixadá.

## Métricas

- disponibilidade HTTP;
- código de resposta e URL final;
- latência da requisição;
- validade e vencimento do certificado SSL;
- histórico e incidentes dos últimos sete dias.

O monitor roda a cada 30 minutos no GitHub Actions. O histórico é restaurado pelo
cache do workflow e a página estática é publicada no GitHub Pages.

## Executar localmente

Instale as dependências:

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
```

Gere os dados:

```bash
python monitor.py
```

Execute os testes:

```bash
python -m pytest
```

Sirva a página localmente:

```bash
python -m http.server 8000 --directory site
```

Depois acesse `http://localhost:8000`.

## Publicar

1. Crie um repositório chamado `ufcq-monitor` no GitHub.
2. Envie a branch `main`.
3. Em **Settings > Pages**, selecione **GitHub Actions** como fonte.
4. Execute manualmente o workflow `Monitorar e publicar` ou aguarde o agendamento.

A página ficará disponível em `https://jctech9.github.io/ufcq-monitor/`.

## Limitações

GitHub Actions não é um serviço de monitoramento em tempo real. Execuções agendadas
podem atrasar, e o cache usado para o histórico pode expirar. Este projeto é uma
demonstração pública e não substitui uma solução de observabilidade com SLA.
