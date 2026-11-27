# Infrastructure cost

One view of infrastructure spend, split by service and environment. Right-sizing starts from that view instead of a separate billing console per provider.

## Run

```bash
cd costview
python server.py
```

Open http://127.0.0.1:8080. The JSON report is at http://127.0.0.1:8080/api/cost.

Drop cost lines into `costview/costs.json`. Each line needs `service`, `environment`, and `amount`.

```bash
python -m unittest discover -s costview
```
