# NH DWG to SDE API - Integration Guide

## Connection

Target PPR base URL: `https://dgtagsteumppr.tlv.gov.il/process-dwg`

For browser testing, copy `test_client.html` to the client computer and open
it in a browser. The client computer needs network access to the service and
must trust its HTTPS certificate. Do not substitute the hostname's root URL:
it may reach a different backend.

The documented production base URL is
`https://dgtagsteumppr/process-dwg-prod`. Confirm the environment before
submitting any job. Access requires network connectivity and a trusted HTTPS
certificate. Confirm authentication or gateway requirements with the service
owner.

The `/process-dwg` service accepts `?env=ppr` or `?env=prod` on each API
request. Omit it to use `ACTIVE_ENVIRONMENT_NAME` in `config.py`; invalid
values return HTTP 422. Use the same environment for submission and status
lookup, since IDs can exist in both databases. The test client provides an
environment selector and verifies the health response's `environment` before
submitting. Deploy the updated service code and restart it before using the
selector; older versions silently ignore the parameter.

**Production requests can change production data.** The app itself does not
authenticate callers; IIS or network access controls must restrict access
before enabling production use.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Check service dependencies |
| POST | `/api/process-dwg` | Submit and process a DWG |
| GET | `/api/status/{id_teina}` | Retrieve a submission's status |

On the service machine, the PPR backend exposes its interactive API reference
at `http://127.0.0.1:8009/docs` and its schema at
`http://127.0.0.1:8009/openapi.json`.

## Health

`GET https://dgtagsteumppr.tlv.gov.il/process-dwg/health?env=ppr`

```powershell
Invoke-RestMethod -Uri "https://dgtagsteumppr.tlv.gov.il/process-dwg/health?env=ppr"
```

Example response:

```json
{
  "environment": "ppr",
  "status": "ok",
  "checks": {
    "sql_server": { "ok": true },
    "chelkot_sql_server": { "ok": true },
    "dwg_folder": { "ok": true }
  }
}
```

If a check fails, `status` is `degraded` and the failed check has `ok: false`
and an `error` field. The endpoint still returns HTTP 200, so check the JSON
status and individual checks, not just the HTTP status. The SQL checks test
connections; they do not prove that every required table or job operation works.

## Submit a DWG

`POST https://dgtagsteumppr.tlv.gov.il/process-dwg/api/process-dwg?env=ppr`

Content type: `application/json`.

| Field | Type | Required | Description |
|---|---|---|---|
| `id_hesder` | string | Yes | Numeric identifier, for example `"80115"` |
| `k_sug_mapa` | integer | Yes | One of `0`, `1`, or `2` |
| `dwg_file_name` | string | Yes | Filename accessible in the service's configured DWG folder |
| `mishtamesh` | string | No | Submitting user name; may be omitted or `null` |

Example request:

```json
{
  "id_hesder": "80115",
  "k_sug_mapa": 1,
  "dwg_file_name": "80115.dwg",
  "mishtamesh": "integration_test"
}
```

The file must already exist and be readable **on the server** in its configured
DWG folder; this API does not upload files. Use a filename, not a path on the
client computer. Coordinate a valid test file and identifier with the service
owner. Submitting a job creates database records and may change spatial data.

PowerShell example:

```powershell
$body = @{
    id_hesder = "80115"
    k_sug_mapa = 1
    dwg_file_name = "80115.dwg"
    mishtamesh = "integration_test"
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
    -Uri "https://dgtagsteumppr.tlv.gov.il/process-dwg/api/process-dwg?env=ppr" `
    -ContentType "application/json" -Body $body -TimeoutSec 1800
```

The POST is synchronous: it waits for processing to finish and can take several
minutes. Set suitable client and gateway timeouts. Do not automatically retry
after a timeout without checking with the service owner: the server may still be
processing, and another submission can create a duplicate job.

Successful HTTP 200 response:

```json
{
  "success": true,
  "id_teina": 12345,
  "message": "Processing completed successfully"
}
```

Processing can also return HTTP 200 with `"success": false` and an `id_teina`.
Always inspect `success`, not only the HTTP status. Validation failures return
HTTP 422; server errors can return HTTP 500. These error responses have a
`detail` field; an exception response may not include the created `id_teina`.
Contact the service owner with the request time when troubleshooting.

## Check a submission

`GET https://dgtagsteumppr.tlv.gov.il/process-dwg/api/status/{id_teina}?env=ppr`

Replace `12345` with the ID returned by a submission:

```powershell
Invoke-RestMethod -Uri "https://dgtagsteumppr.tlv.gov.il/process-dwg/api/status/12345?env=ppr"
```

Example response:

```json
{
  "environment": "ppr",
  "id_teina": 12345,
  "k_status_teina": 4,
  "status_text": "Completed Successfully",
  "id_hesder": "80115",
  "k_sug_mapa": 1,
  "version": 0,
  "dwg_path": "\\\\server\\share\\80115.dwg"
}
```

| `k_status_teina` | Meaning |
|---|---|
| `1` | Job Started |
| `4` | Completed Successfully |
| `5` | Error |

An unknown submission returns HTTP 404. An invalid ID returns HTTP 422.
The POST normally returns the ID only after processing has finished; status
lookup is useful for a known ID but does not itself make POST asynchronous.

## Troubleshooting

- **404 on PPR health:** verify the PPR IIS route has been deployed on the
  `dgtagsteumppr.tlv.gov.il` hostname.
- **Connection or certificate error:** verify DNS, network access, and trust in
  the server certificate. Do not disable certificate validation.
- **422 on submission:** check the request fields and whether the file exists
  in the server's configured folder.
- **HTTP 200 with `success: false` or a 500:** contact the service owner and
  provide the `id_teina` if available and the request time.
