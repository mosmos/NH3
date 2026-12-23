# Run NH_HESDER_3 on Another Windows Computer

This guide covers copying the application to a second computer and running its
FastAPI service. The service processes DWG files and writes to SQL Server/SDE;
installing the code alone is not enough. The target computer needs ArcGIS Pro,
authorized database access, SDE connection files, and access to the configured
DWG and network services.

## 1. Prepare the Target Computer

Install and license the same supported ArcGIS Pro version used by this project.
Its Python environment provides `arcpy`, which must be used for the SDE and DWG
operations. The launcher expects the standard interpreter at:

```text
C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe
```

If ArcGIS Pro is installed elsewhere, update `PYTHON_EXE` in
`run_service.bat` and `$pythonExe` in `restart_service.ps1` to the target interpreter path.
Do not install a standalone Python in place of ArcGIS Pro Python.

Install the 64-bit Microsoft ODBC Driver 17 for SQL Server. The application uses
`pyodbc` with that driver for direct SQL updates and reads.

## 2. Copy the Project

Copy the project folder to a stable local path, for example
`C:\Services\NH_HESDER_3`. Keep the Python modules and batch files together;
the launchers change their working directory to the folder they are in.

The following local files are excluded from Git and will not come with a normal
repository checkout. Transfer them separately through an approved secure method,
or recreate them on the target computer:

- `SDE_TEST01_730_3_ppr.sde` and `SDE01_730_3_prod.sde`: needed for the matching
  database environments. Create them in ArcGIS Pro if you do not have valid
  connection files. Treat them as sensitive because they may contain connection
  details or saved credentials.
- `config_local.py`: optional local credential file. Prefer target-computer
  environment variables instead; do not send passwords in email or commit them
  to source control.

Do not copy `.git`, `__pycache__`, or old `logs` unless you specifically need
repository history, caches, or log history. Do not copy any real DWG files unless
required and authorized; the configured DWG folders are network shares.

## 3. Configure the Environment

Open `config.py` on the target computer and verify these settings:

- `ACTIVE_ENVIRONMENT_NAME` is `ppr` or `prod`. It currently defaults to `ppr`.
- The selected `.sde` filename exists in the project folder and connects to the
  intended database.
- `DWG_ROOT` is the correct network share and the Windows account running the
  service can read the DWG files there.
- SQL server names, database names, and the cadastral service URL are reachable
  from the target computer.

The service needs credentials for both the selected SDE database and the
cadastral SQL source (`dbo.KD_TG_CHELKOT_BAALUT` for PPR and
`dbo.KD_TG_CHELKOT` for production). Configure these as Windows environment
variables for the Windows account that will run the service:

```text
NH_PPR_DB_USER
NH_PPR_DB_PASSWORD
NH_PPR_CHELKOT_DB_USER
NH_PPR_CHELKOT_DB_PASSWORD
NH_PROD_DB_USER
NH_PROD_DB_PASSWORD
NH_PROD_CHELKOT_DB_USER
NH_PROD_CHELKOT_DB_PASSWORD
```

Set them using the Windows Environment Variables settings or your organization's
approved secret-management process. Set only the credentials required for the
enabled environment. Restart the service after changing environment variables
so the new process receives them. Alternatively, `config.py` can read an
`ENVIRONMENT_CREDENTIALS` mapping from a local `config_local.py`; that file
contains plaintext secrets and must be access-restricted and kept out of Git.

The target Windows account must also have network/firewall access to the selected
SDE/SQL servers, `dgt-sde02` (`db720`), the `nas01` DWG share, and the configured
ArcGIS REST service at `dgt-ags02`.

## 4. Install Python Packages

Open the **ArcGIS Pro Python Command Prompt**. Prefer cloning the ArcGIS Pro
Python environment for the application, so package changes do not affect
ArcGIS Pro's default environment. Run:

```powershell
conda create --clone arcgispro-py3 --name nh-hesder-env
activate nh-hesder-env
python -m pip install fastapi uvicorn pyodbc
where python
```

Use the `python.exe` path shown by `where python` to change `PYTHON_EXE` in
`run_service.bat` and `$pythonExe` in `restart_service.ps1`. The ODBC Driver 17 is a separate
Windows installation; installing the `pyodbc` Python package does not install
that driver. If you choose not to clone, run the `pip install` command in the
ArcGIS Pro Python Command Prompt with its default environment active, and keep
the launcher's standard interpreter path.

From the project directory, confirm the interpreter and imports. Use the same
interpreter path configured in the batch files:

```powershell
& "C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe" -c "import arcpy, fastapi, uvicorn, pyodbc; print('imports OK')"
```

Run the unit tests before deployment if the test suite is included:

```powershell
& "C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe" -m unittest discover -s tests -v
```

## 5. Start and Verify the Service

Open Command Prompt or PowerShell as the Windows account that has the required
network and database permissions. Change to the project folder, then run:

```powershell
Set-Location C:\Services\NH_HESDER_3
.\run_service.bat
```

The service listens on port `8009`. Check it locally in a browser or with
PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8009/health
```

Expected response includes `"status": "ok"` and all three checks set to `"ok": true`:

```json
{
  "status": "ok",
  "checks": {
    "sql_server": {"ok": true},
    "chelkot_sql_server": {"ok": true},
    "dwg_folder": {"ok": true}
  }
}
```

If the response status is `degraded`, inspect each check's `error` and resolve
that SQL, credential, or network-share issue before submitting jobs.

The launcher writes console output to `logs\service_console.log`; application
logs are also written under `logs`. If startup fails, check those logs, confirm
port `8009` is not already in use, and verify the Python path and imports.

To restart the service, run `restart_service.bat` from the project folder.
It asks for confirmation before stopping the identified service process. If it
cannot stop or identify the port owner, it reports the PID so you can inspect it
in Task Manager. Restarting interrupts active jobs. Restart logs are written to
new `service-*.out.log` and `service-*.err.log` files under `logs`.

To stop the service without restarting, run `stop_service.bat`.

## 6. Allow Access from Other Computers (Optional)

The service binds to `0.0.0.0`, so it can accept connections from the network.
Have the network administrator allow inbound TCP port `8009` to this computer
only for the required clients. From another computer, verify:

```text
http://<server-name-or-ip>:8009/health
```

If IIS is configured as a reverse proxy, follow the organization's IIS and TLS
deployment procedure; `web.config` forwards requests to `127.0.0.1:8009` and
assumes the IIS URL Rewrite/ARR proxy setup is already installed.

For a client running on another computer, set `NH_API_BASE_URL` to the server's
reachable address, for example `http://<server-name>:8009`, or pass
`--base-url` to `test_run_job_api.py`.

## 7. Submit a Job Carefully

The `/health` endpoint only checks that the API is running. A real request to
`POST /api/process-dwg` inserts/updates database records and writes spatial data.
Before testing a job, confirm `ACTIVE_ENVIRONMENT_NAME`, the DWG file, and the
target SDE database are correct. Use an approved test environment and test DWG.
Do not run the sample job script against production without explicit approval.

The API request uses the DWG filename relative to the configured `DWG_ROOT`;
`test_run_job_api.py` is an example client. Read `docs/CLAUDE.md` for its command
options and the API request shape. To inspect database rows without modifying
them, `query_teina.py` can be run with the ArcGIS Pro Python interpreter.

## Troubleshooting Checklist

- `arcpy` import fails: use the ArcGIS Pro Python interpreter and confirm its
  installation is licensed and intact.
- `uvicorn` or `fastapi` import fails: install packages into the exact
  interpreter configured by the service batch file.
- ODBC connection fails: verify the 64-bit ODBC Driver 17, credentials, SQL
  permissions, DNS, and firewall access.
- SDE access fails: confirm the selected `.sde` file exists and the Windows
  service account has database access.
- DWG not found: check the configured `DWG_ROOT`, exact filename, share
  permissions, and network availability under the service account.
- Remote health check fails: check the host firewall and network path to TCP
  port `8009`; local health may still work when remote access is blocked.