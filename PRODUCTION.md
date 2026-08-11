# inventory-restock-predictor

Inventory optimization with reorder point, safety stock, and EOQ calculations

## Quick Start

```bash
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your credentials
python main.py
```


## Tools

- **calculate_reorder** — Calculate optimal reorder point
- **predict_demand** — Predict future demand

## Docker

```bash
docker build -t inventory-restock-predictor .
docker run -p 8080:8080 --env-file .env inventory-restock-predictor
```

## Health Check

```bash
curl http://localhost:8080/health
```

## API

Connect via MCP protocol:
- **SSE endpoint:** `http://localhost:8080/sse`
- **Message endpoint:** `http://localhost:8080/message`

## License

MIT
