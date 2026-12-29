# BOM / SN PVS

This desktop application runs locally on Windows. It requires Microsoft Excel
with macro support, `templates\VBA_Templates.xlsm`, and the corresponding
`.xls` BOM files.

## Installation and startup

Install Python 3.10 or later and run these commands from the project directory:

```powershell
python -m pip install -r requirements.txt
python app.py
```

Set `BASE_URL` to the SFIS address in `.env`. Enter your username and password
in the application; `USER_NAME` and `PASSWORD` in `.env` are still used by the
existing command-line program. Do not share `.env`, the database, or log files.

**Login limitation:** The application uses the existing SFIS checks: it checks
for some error messages and for a `JSESSIONID` cookie. The cookie may exist
even when login has not succeeded, so this is not reliable identity
verification. The application runs locally in a desktop window and does not
require a browser. The SFIS API currently sends login credentials in URL
parameters; use HTTPS and configure the server and proxies not to log them.

## Usage

1. Log in using your SFIS account.
2. Set the from and to dates in `YYYY-MM-DD` format by typing or using **Select**.
   In the calendar, `<` and `>` change the month; `<<` and `>>` change the year.
   They default to yesterday
   and today, respectively, and define the SFIS query range.
   Paste one `[D/N] Line Model Lane SN` entry per line and start processing.
   The optional shift is `D` (day) or `N` (night). A lane consists of letters
   followed by a number, with or without a space (e.g. `LANE 1`, `LANE1`, `A1`).
   Models
   must be listed in `config.json`. Correct invalid lines or duplicate SNs
   before processing. The run tab shows each SN's current step and whether it
   succeeded or failed, followed by a summary listing successful and failed SNs
   and the output path for each successful SN.
   These messages are only kept for the current run.
3. Results use the same path and name as `main.py`:
   `output\<date>\<SMT1 or SMT2>\<line>_<family>_<lane>_<date>_<shift>.xlsx`.
   Entries without a shift retain the previous filename without `_<shift>`.
   The application shows the absolute output and SFIS download folders and can
   open them in Windows Explorer. The delete-downloads button permanently deletes
   files directly in the download folder after confirmation, but leaves subfolders
   untouched. Files with the same path are overwritten. The history tab marks
   earlier successful results as overwritten and prevents opening them as if
   they were still available. A `running` status may indicate an interrupted run.
4. The BOM tab lets you add, update, and remove model-to-family mappings in
   `config.json`, and upload `.xls` BOM files. SMT1 files are saved as
   `<model>A2.xls` and SMT2 files as `<model>A1.xls`. BOM overwriting requires
   confirmation. The BOM must have the structure required by the existing macro.
5. SN history is stored locally in `app_history.sqlite3`. Activity is appended
   to `app_activity.txt` as one JSON record per line; existing database events
   are exported to this file when it is first created. `app_debug.log` contains
   error details. These files may include SNs, paths, and internal system
   information. The application does not write passwords to its logs. Existing
   history and log entries retain the language in which they were recorded.

This is a local, single-machine application. It is not designed for multiple
users or processes to update BOM files or run Excel simultaneously. Back up
BOM files before overwriting them. A successful result only means the macro
ran without raising an error and produced a file; the application does not
independently verify the comparison inside that file.



.\.venv\Scripts\pyinstaller --noconfirm --clean BOM-SN-PVS.spec