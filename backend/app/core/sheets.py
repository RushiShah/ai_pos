"""CSV downloads that a spreadsheet will not execute."""
import csv
import io

from fastapi import Response


def safe(value):
    text = "" if value is None else str(value)
    # a leading = + - @ makes a spreadsheet run the cell; plain negative numbers are fine
    if text[:1] in ("=", "@", "\t", "\r") or (text[:1] in ("+", "-") and not text[1:].replace(".", "", 1).isdigit()):
        return "'" + text
    return text


def csv_response(filename: str, header: list[str], rows) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([safe(v) for v in row] for row in rows)
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
