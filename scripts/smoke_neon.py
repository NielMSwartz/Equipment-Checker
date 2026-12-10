import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv()

from wsgi import app  # noqa: E402

with app.test_client() as client:
    login = client.get("/login")
    token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', login.data).group(1).decode()
    response = client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": os.environ["ADMIN_EMAIL"],
            "password": os.environ["ADMIN_PASSWORD"],
        },
        follow_redirects=True,
    )
    print("login", response.status_code, b"Dashboard" in response.data or b"dashboard" in response.data)
    for path in ("/", "/sites/", "/equipment", "/search?q=ladder", "/admin/users", "/admin/activity"):
        r = client.get(path)
        print(path, r.status_code, len(r.data))
    site_id = None
    r = client.get("/sites/")
    match = re.search(rb'/sites/(\d+)"', r.data)
    if match:
        site_id = int(match.group(1))
    if site_id:
        pdf = client.get(f"/sites/{site_id}/report.pdf")
        print("site pdf", pdf.status_code, pdf.data[:4])
        xlsx = client.get(f"/sites/{site_id}/register.xlsx")
        print("site xlsx", xlsx.status_code, xlsx.data[:2])
    r = client.get("/equipment")
    match = re.search(rb'/equipment/(\d+)"', r.data)
    if match:
        equipment_id = int(match.group(1))
        pdf = client.get(f"/equipment/{equipment_id}/report.pdf")
        print("equipment pdf", pdf.status_code, pdf.data[:4])
