import requests
from dotenv import load_dotenv
from pathlib import Path
from urllib.parse import urljoin
from openpyxl import load_workbook
import os
load_dotenv(override=True)
from datetime import datetime, timedelta
from login import login
from process_data_table_content import parse_last_table
BASE_URL = os.getenv("BASE_URL")

if not BASE_URL:
    raise ValueError("Missing environment variable: BASE_URL")


def download_excel(session, endpoint, payload=None, filename=None):
    """
    Send a POST request and download the Excel file.
    """

    url = urljoin(BASE_URL, endpoint)

    # STEP 1: POST to generate the Excel file.
    response = session.post(
        url,
        data=payload,
        timeout=120
    )

    response.raise_for_status()

    # STEP 2: Read the JSON response.
    result = response.json()

    # print("Query response:", result)

    data = result.get("data", [])

    if len(data) < 2:
        raise RuntimeError("Excel file information not found")

    # Server file path
    excel_path = data[0]

    # File name
    excel_name = filename or data[1]

    # STEP 3: Build the download URL.
    download_url = urljoin(
        BASE_URL,
        excel_path
    )

    print("Download URL:", download_url)

    # STEP 4: Download using the authenticated session.
    file_response = session.get(
        download_url,
        timeout=120
    )

    file_response.raise_for_status()

    # STEP 5: Check the XLSX file.
    if not file_response.content.startswith(b"PK\x03\x04"):
        raise RuntimeError(
            "Response is not an XLSX file. "
            f"Content-Type: {file_response.headers.get('Content-Type')}"
        )

    # STEP 6: Save the file.
    download_dir = Path("downloads")
    download_dir.mkdir(exist_ok=True)

    file_path = download_dir / excel_name

    file_path.write_bytes(file_response.content)

    print("Downloaded:", file_path.resolve())

    return file_path

def process_panel_sn_to_sip(session, inpdata, endpoint="/SFIS/Production/Travelers/Trav_1/resources/getQueryJSON.jsp"):

    url = urljoin(BASE_URL, endpoint)

    fields = [
        "Serial_Number",
        "Model_Serial",
        "Mo_Number",
        "Line_Name",
        "Section_Name",
        "Group_Name",
        "Station_Name",
        "In_Station_Time",
        "Out_Station_Time",
        "RETEST_SEQ",
        "Emp_No",
        "Qa_NO",
        "Qa_Result",
        "Pallet_No",
        "Carton_NO",
        "PO_NO",
        "CONTAINER_NO",
        "SHIPPING_SN",
        "MAC",
        "TRACK_NO",
        "KEY_PART_NO",
        "MODEL_NAME",
        "Bill_NO",
        "Error_flag",
        "Finish_flag",
        "Version_Code",
        "Special_route",
        "Cust_model",
        "Cust_PN",
        "Inv_no",
        "Other_MaC",
        "KP_NO_C",
        "Main_Product",
        "Product_Name",
        "Box_No",
        "LOTN",
        "LOTB",
        "Out_Line_Time",
        "DRYBOX",
        "VIRTUAL_LINE1",
        "VIRTUAL_LINE2",
        "PanelSeq",
        "BCadd",
        "BCqry"
    ]

    params = {
        "ColItem": "serial_number",
        "Field_Kind": "ALLFIELD",
        "InpData": inpdata,
        "FromURL": "N"
    }

    # All fields are set to Y.
    params.update({
        f"fd{field}": "Y"
        for field in fields
    })

    response = session.get(
        url,
        params=params,
        timeout=60
    )

    response.raise_for_status()

    try:
        result = parse_last_table(response.json().get("tableContents", ""))
        first_valid_sn = next(
            (item["SERIAL NUMBER"] for item in result if str(item.get("ERROR FLAG")) == "0"),
            None  # No matching record was found.
        )
        print(f"First valid SN: {first_valid_sn}")
        return first_valid_sn

    except ValueError:
        raise RuntimeError(
            f"Response is not JSON: {response.text[:500]}"
        )
def get_pcb_data(session, serial_number, endpoint="/SFIS/PVS-vs-SFIS/SNFile/ajax/GetQueryData.jsp"):
    url = urljoin(BASE_URL, endpoint)
    
        # STEP 1: POST to generate the Excel file.
    sn_list = ",".join(["Serial Number"] + serial_number)
    payload = {
        "location": "PCB",
        "snList": sn_list
    }
    response = session.post(
        url,
        data=payload,
        timeout=120
    )

    response.raise_for_status()

    # STEP 2: Read the JSON response.
    result = response.json()
    def add_index(json_data):
        for i, item in enumerate(json_data["data"], start=1):
            json_data["data"][i - 1] = {"INDEX": i, **item}

        return json_data

    return add_index(result)


def append_json_to_excel(file_path, json_data, sheet_name=None):
    wb = load_workbook(file_path)
    ws = wb[sheet_name] if sheet_name else wb.active

    # Append data after the last row.
    for item in json_data:
        ws.append(list(item.values()))

    wb.save(file_path)

def download_sn_pvs_data( session,
    projectver="",
    fromDate=None,
    toDate=None,
    buildevent="",
    modelname="",
    family="",
    sn="",
    config="",
    comppn="",
    location="",
    mo="",
    carton_no=""
):
    today = datetime.now().date()

    if fromDate is None:
        fromDate = today - timedelta(days=1)

    if toDate is None:
        toDate = today

    payload = {
        "projectver": projectver,
        "fromDate": f"{fromDate:%Y/%m/%d} ",
        "toDate": f"{toDate:%Y/%m/%d} ",
        "buildevent": buildevent,
        "modelname": modelname,
        "family": family,
        "sn": sn,
        "config": config,
        "comppn": comppn,
        "location": location,
        "mo": mo,
        "carton_no": carton_no
    }

    return download_excel(
        session=session,
        endpoint="/SFIS/PVS-vs-SFIS/SN/resources/query2Xlsx.jsp",
        payload=payload
    )


# if __name__ == "__main__":
#     session = login()
#     # sn = "HMHJ0200E9D0000LQ7"
#     # sn_pvs_file_path = download_sn_pvs_data(session=session, sn=sn)
#     # result = get_pcb_data(session=session, serial_number=[sn])
#     # json_data = result.get("data", "")
#     # append_json_to_excel(file_path=sn_pvs_file_path, json_data = json_data)
    # panel_sn = "SA876CCE2SM0C4"
    # result = process_panel_sn_to_sip(session=session, inpdata=panel_sn)
    # print(result)