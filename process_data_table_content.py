import pandas as pd
from io import StringIO
from bs4 import BeautifulSoup

def parse_last_table(html_content: str) -> list[dict]:
    """Return records from the table after 'Panel# / Serial Number'."""
    if not html_content or "<table" not in html_content.lower():
        return []

    soup = BeautifulSoup(html_content, "html.parser")

    # Find the font element containing Panel# / Serial Number.
    target = soup.find(
        "font",
        string=lambda s: s is not None and "Panel# / Serial Number" in s
    )

    if target is None:
        return []

    # Find the first table after the font element.
    table = target.find_next("table")

    if table is None:
        return []

    # Read only the selected table.
    tables = pd.read_html(StringIO(str(table)), header=0)

    if not tables:
        return []

    # Preserve the data processing logic.
    last_df = tables[0].fillna("")

    # Convert to a list of dictionaries.
    return last_df.to_dict(orient="records")