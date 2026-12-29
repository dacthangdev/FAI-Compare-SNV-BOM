import os
import pythoncom
import win32com.client as win32
MACRO_FILE = os.path.abspath(r"templates\VBA_Templates.xlsm")
def run_excel_macro(bom_file, sn_pvs_file, output_file):
    # Start Excel in the background.
    pythoncom.CoInitialize()
    excel = None
    wb = None
    try:
        excel = win32.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        wb = excel.Workbooks.Open(MACRO_FILE)
        
        # Step A: Import the first file.
        import_bom = excel.Application.Run("Module1.Import_BOM_filepath", str(bom_file))
        print(f"Import BOM result: {import_bom}")
        # Step B: Import the second file.
        import_sn_pvs = excel.Application.Run("Module1.Import_SN_PVS_filepath", str(sn_pvs_file))
        print(f"Import SN PVS result: {import_sn_pvs}")
        # Step C: Run the comparison after importing both files.
        process_result = excel.Application.Run("Module1.Func_Process_Check_SNPVS_vsBOM")        
        print(f"Process Check SNPVS vs BOM result: {process_result}")
        # Step D: Save the result as a new file.
        # FileFormat=51 saves .xlsx without macros.
        # FileFormat=52 saves .xlsm with macros.
        wb.SaveAs(output_file, FileFormat=51)
        print(f"Complete! File saved to: {output_file}")

    finally:
        try:
            if wb is not None:
                wb.Close(SaveChanges=False)
        finally:
            try:
                if excel is not None:
                    excel.Quit()
            finally:
                pythoncom.CoUninitialize()


# 1. Specify the input files and template paths.
# bom_file = os.path.abspath(r"templates\BOM\BOM N244S 1.xls")
# sn_pvs_file = os.path.abspath(r"downloads\SFIS_Result.xlsx")

# # 2. Specify the output directory and result file path.
# output_dir = os.path.abspath("output")
# os.makedirs(output_dir, exist_ok=True)  # Create the directory if needed.
# output_file = os.path.join(output_dir, "Ket_Qua_Tong_Hop.xlsx")

# run_excel_macro(bom_file, sn_pvs_file, output_file)
