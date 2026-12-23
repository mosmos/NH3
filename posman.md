# Postman Guide - NH DWG to SDE Service

Base URL: `http://localhost:8009`

Target remote PPR base URL: `https://dgtagsteumppr/process-dwg` (IIS routing
must be configured before this URL works).

See the [integration guide](docs/API_INTEGRATION.md) for the full API contract.

---

## 1) Health check

`GET http://localhost:8009/health`

```json
{
  "status": "ok",
  "checks": {
    "sql_server": { "ok": true },
    "chelkot_sql_server": { "ok": true },
    "dwg_folder": { "ok": true }
  }
}
```

Check the JSON status: a degraded response also uses HTTP 200.

---

## 2) Process DWG

`POST http://localhost:8009/api/process-dwg`

Header: `Content-Type: application/json`

```json
{
  "id_hesder": "80115",
  "k_sug_mapa": 1,
  "dwg_file_name": "80115.dwg",
  "mishtamesh": "postman_test"
}
```

- `k_sug_mapa`: 0, 1, or 2
- `dwg_file_name`: filename only — the server resolves the full path from `DWG_ROOT`

Response:
```json
{ "success": true, "id_teina": 12345, "message": "Processing completed successfully" }
```

Processing failures may also return HTTP 200 with `success: false`.

---

## 3) Check job status

`GET http://localhost:8009/api/status/{id_teina}`

```json
{ "id_teina": 12345, "k_status_teina": 4, "status_text": "Completed Successfully" }
```

`k_status_teina`: 1 = Started, 4 = Completed Successfully, 5 = Error

The tracking `version` is the submission's chronological version until its
spatial data is successfully promoted. Once promoted, it is `0` (current).
Spatial rows are staged at `version = -1`; consumers must query `version = 0`.
Failed jobs attempt to remove their staged rows. If cleanup fails or the process
crashes, inspect the logs and remove orphaned `-1` rows for that `id_teina`
only after confirming the job is no longer running.

---

## 4) Postman collection setup

Create collection **NH DWG to SDE** with variable `baseUrl = http://localhost:8009`

- `GET {{baseUrl}}/health`
- `POST {{baseUrl}}/api/process-dwg`
- `GET {{baseUrl}}/api/status/:id_teina`

---

## Troubleshooting

| Error | Cause |
|---|---|
| Connection refused | Service not running or wrong port |
| 422 DWG file not found | File not reachable from server; check filename and share permissions |
| 500 internal error | Check `logs\` folder for ArcPy/DB details |

