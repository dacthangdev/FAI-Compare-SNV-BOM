from operator import lt
from contextlib import contextmanager

from app_store import LANE_PATTERN, SHIFT_PATTERN
from login import login
from query_api import download_sn_pvs_data, process_panel_sn_to_sip, get_pcb_data, append_json_to_excel
from process_excel_file import run_excel_macro

import os
import time 
from datetime import datetime, timedelta
import re
import json

def load_config(config_path: str = "config.json") -> dict:
    """Read configuration from a JSON file."""
    if not os.path.isfile(config_path):
        raise FileNotFoundError(f"[ERROR] Configuration file not found: {config_path}")
        
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)

def wait_for_files_ready(
    file_paths: list[str], timeout: int = 30, interval: float = 0.5
) -> bool:
    """Wait until all specified files exist, are non-empty, and are no longer locked by another process."""
    start_time = time.time()

    while True:
        all_ready = True

        for file_path in file_paths:
            # 1. Check if the file exists and has data (> 0 bytes)
            if not os.path.isfile(file_path) or os.path.getsize(file_path) == 0:
                all_ready = False
                break

            # 2. Check if the file write operation is complete (not locked)
            try:
                with open(file_path, "rb"):
                    pass
            except PermissionError:
                all_ready = False
                break

        if all_ready:
            return True

        # Raise an error if the maximum wait time is exceeded
        if time.time() - start_time > timeout:
            raise TimeoutError(
                f"[ERROR] Timed out after {timeout}s waiting for files: {file_paths}"
            )

        time.sleep(interval)
@contextmanager
def processing_step(callback, name):
    if callback:
        callback(name, "running")
    yield
    if callback:
        callback(name, "success")


def process_sn_or_panel_sn(
    input, bom_path, output_file, session=None, progress_callback=None,
    from_date=None, to_date=None,
):
    """Process either a Serial Number (SN) or a Panel Serial Number (Panel SN)."""
    if not input:
        raise ValueError("Input SN or Panel SN must be provided")
    owns_session = session is None
    if owns_session:
        session = login()
    try:
        return _process_sn_with_session(
            input, bom_path, output_file, session, progress_callback, from_date, to_date
        )
    finally:
        if owns_session:
            session.close()


def _process_sn_with_session(
    input, bom_path, output_file, session, progress_callback=None,
    from_date=None, to_date=None,
):
    bom_file = os.path.abspath(f"templates/BOM/{bom_path}.xls")
    if (input).startswith("HMH"):
        sn = input
    else:
        with processing_step(progress_callback, "Convert panel SN to SN"):
            sn = process_panel_sn_to_sip(session=session, inpdata=input)
            if not sn:
                raise ValueError("Failed to process Panel SN to SIP")
    with processing_step(progress_callback, "Download SN PVS data"):
        sn_pvs_file_path = download_sn_pvs_data(
            session=session, sn=sn,
            fromDate=datetime.strptime(from_date, "%Y%m%d").date() if from_date else None,
            toDate=datetime.strptime(to_date, "%Y%m%d").date() if to_date else None,
        )
        if not sn_pvs_file_path:
            raise RuntimeError("SN PVS download did not produce a file")
        print(f"Data downloaded to {sn_pvs_file_path}")
    if not input.startswith("HMH"):
        with processing_step(progress_callback, "Fetch and append PCB data"):
            result = get_pcb_data(session=session, serial_number=[sn])
            json_data = result.get("data", "")
            append_json_to_excel(file_path=sn_pvs_file_path, json_data=json_data)
            print(f"Data appended to {sn_pvs_file_path}")
    sn_pvs_file_path = os.path.abspath(sn_pvs_file_path)
    with processing_step(progress_callback, "Wait for input files"):
        wait_for_files_ready([sn_pvs_file_path, bom_file], timeout=30)
    with processing_step(progress_callback, "Run Excel comparison"):
        run_excel_macro(bom_file=bom_file, sn_pvs_file=sn_pvs_file_path, output_file=output_file)
        if not os.path.isfile(output_file) or os.path.getsize(output_file) == 0:
            raise RuntimeError("Excel did not create an output file")
    return output_file

from datetime import datetime
import os
import re

def parse_input_to_dict(
    raw_text: str,
    model_to_family: dict,
    output_dir: str = "output",
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, dict]:
    """Parse entries with an optional D/N shift and a letter-and-number lane."""
    if output_dir == "output":
        abs_output_dir = os.path.abspath(output_dir)
        os.makedirs(abs_output_dir, exist_ok=True)
    else:
        abs_output_dir = output_dir
    to_date_str = to_date.strip() if to_date else datetime.now().strftime("%Y%m%d")
    from_date_str = from_date.strip() if from_date else (datetime.strptime(to_date_str, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d")
    date_folder = to_date_str
    result_dict = {}

    pattern = re.compile(
        rf"^{SHIFT_PATTERN}(?P<line>\S+)\s+(?P<model>\S+)\s+{LANE_PATTERN}\s+(?P<sn>\S+)$",
        re.IGNORECASE,
    )

    for raw_line in raw_text.strip().splitlines():
        line = raw_line.strip()
        if not line:
            continue

        match = pattern.match(line)
        if not match:
            # Skip malformed lines.
            continue

        line_name = match.group("line").strip()
        model_name = match.group("model").strip()
        clean_lane = re.sub(r"\s+", "", match.group("lane")).upper()
        shift_type = (match.group("shift") or "").upper()
        sn = match.group("sn").strip()

        # Skip placeholder SN values.
        if sn.lower() in {"-", "n/a", "null", "none"}:
            continue

        family_name = model_to_family.get(model_name, model_name)

        shift_suffix = f"_{shift_type}" if shift_type else ""
        output_filename = f"{line_name}_{family_name}_{clean_lane}_{from_date_str}{shift_suffix}.xlsx"
        
        
        if (sn).startswith("HMH"):
            bom_path = f"SMT2/{model_name}A1"
            sub_path = "SMT2"
        else:
            bom_path = f"SMT1/{model_name}A2"
            sub_path = "SMT1"
        output_path = os.path.join(abs_output_dir, date_folder, sub_path)
        os.makedirs(output_path, exist_ok=True)
        output_file = os.path.join(output_path, output_filename)
        
        result_dict[sn] = {
            "output_file": output_file,
            "from_date": from_date_str,
            "today": to_date_str,
            "bom_path": bom_path,
        }

    return result_dict

def main(data):
    """Input format  
    Shift  Line name  Model name      Lane    SN
    D      V20        2103-024400-60  LANE 1  HA856BP00306D2
    N      V20        2103-024400-60  LANE 2  HA856BP00303S8
    """
    config = load_config("config.json")
    if not data:
        raise ValueError("Input SN or Panel SN must be provided")
    
    output_dir = os.path.abspath("output")
    os.makedirs(output_dir, exist_ok=True)
    inputs = parse_input_to_dict(data, config, output_dir=output_dir)
    print(inputs)
    for sn, input in inputs.items():
        print(f"Processing SN: {sn}")
        try:
            output = process_sn_or_panel_sn(
                input=sn, bom_path=input["bom_path"], output_file=input["output_file"],
                from_date=input["from_date"], to_date=input["today"],
            )
            print(f"Output for SN {sn}: {output}")
            print(f"Finished processing SN: {sn}")
        except Exception as e:
            print(f"Error processing SN {sn}: {e}")
if __name__ == "__main__":
    raw_data = """
    D V20	2103-024300-60	LANE 1	HA876CC00304Z2
	D V20	2103-024300-60  LANE 2	HA876CC00301S1
    D V52	2103-024301-60	LANE1	HMHJ03001Z20000QMK
    D V52	2103-024301-60	LANE2	HMHJ030035W0000QMK
    """
    main(raw_data)
