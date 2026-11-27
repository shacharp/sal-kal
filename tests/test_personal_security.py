"""Local-only HTTP hardening; run with Python and httpx in a test environment."""
import asyncio
import gzip
import zipfile
import os
import sys
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory(prefix="sal-local-sec-") as tmp:
    os.environ["SAL_HOME"] = tmp
    os.environ["BASKET_DB"] = str(Path(tmp) / "data" / "basket.db")
    os.environ["BASKET_USER_DB"] = str(Path(tmp) / "data" / "user.db")
    os.environ["SAL_AUTH"] = str(Path(tmp) / "data" / "auth.json")
    os.environ.pop("SAL_DEV_LOGIN", None)
    from app import local, server, indexer, stats, auth, places

    local.DATA.mkdir(parents=True, exist_ok=True)
    local.CONFIG.write_text('{"lan": true, "autostart": true}', encoding="utf-8")
    assert local.load()["lan"] is False
    assert local.save(lan=True)["lan"] is False
    assert local.load()["autostart"] is False
    assert local.save(autostart=True)["autostart"] is False
    # Installer registration must not launch the server in manual mode.
    actions = []
    from unittest.mock import patch
    with patch.object(local, "stop", side_effect=lambda: actions.append("stop")), \
         patch.object(local, "shortcuts", side_effect=lambda: actions.append("shortcuts")), \
         patch.object(local, "set_autostart", side_effect=lambda on: actions.append(("autostart", on))), \
         patch.object(local, "ensure_running", side_effect=AssertionError("unexpected launch")):
        local.install(no_start=True)
    assert actions == ["stop", "shortcuts", ("autostart", False)]
    assert auth.providers() == []
    assert b"/static/usage-private.js" in server._page("index.html").body
    assert b"/static/usage.js" not in server._page("index.html").body
    local.attach(server.app)
    origin = "http://localhost:8080"

    # A manually chosen alternative address should pass unchanged to the normal map lookup.
    calls = []
    def fake_locate(town, street, number):
        calls.append((town, street, number))
        return {"label": "Alternative", "lat": 32.1, "lon": 34.8, "precision": "house"}
    places.locate = fake_locate
    async def run():
        transport = httpx.ASGITransport(app=server.app, client=("127.0.0.1", 50000))
        async with httpx.AsyncClient(transport=transport, base_url=origin) as c:
            r = await c.get("/setup")
            assert r.status_code == 200, r.text
            csp = r.headers["content-security-policy"]
            assert "https://challenges.cloudflare.com" not in csp and "frame-src 'none'" in csp
            assert (await c.get("/api/local/state")).status_code == 200
            # Missing images for visible local cards are same-origin, catalogue-only and bounded by the worker.
            barcode = '7290000000003'
            photo_db = server.con()
            photo_db.execute("INSERT INTO products(key,code,name,scope,store_count) VALUES(?,?,?,?,?)", (barcode,barcode,'test photo','global',1))
            photo_db.commit()
            assert server._img(barcode) == '/api/photo/' + barcode
            with patch.object(server, 'want_photos') as requested:
                pending = await c.get('/api/photo/' + barcode)
                assert pending.status_code == 404 and pending.headers['cache-control'] == 'no-store'
                requested.assert_called_once_with([barcode])
                for unknown in ('7290000000004', 'abc', '123'):
                    assert (await c.get('/api/photo/' + unknown)).status_code == 404
                assert (await c.get('/api/photo/' + barcode, headers={'Sec-Fetch-Site':'cross-site'})).status_code == 403
                requested.assert_called_once_with([barcode])
            path = Path(server.photo_path(barcode))
            path.parent.mkdir(parents=True, exist_ok=True)
            from PIL import Image
            Image.new('RGB',(50,50),'red').save(path, 'WEBP')
            with patch.object(server, 'want_photos') as requested:
                cached = await c.get('/api/photo/' + barcode)
                assert cached.status_code == 200 and cached.headers['content-type'] == 'image/webp'
                assert server._img(barcode) == '/photos/' + barcode + '.webp'
                requested.assert_not_called()
            path.unlink()
            assert "connect-src 'self' https://tiles.openfreemap.org;" in csp
            assert "geolocation=()" in r.headers["permissions-policy"]
            assert (await c.get("/api/places/reverse?lat=32.1&lon=34.8")).status_code == 403
            alt = await c.get("/api/places/locate?town=100&street=42&number=7")
            assert alt.status_code == 200 and alt.json()["label"] == "Alternative", alt.text
            assert calls == [(100, 42, 7)]
            assert (await c.put("/api/local/settings", json={"autostart": True}, headers={"Origin": origin})).status_code == 403
            for headers in ({"Host": "evil.example:8080"}, {"Host": "localhost:8081"},
                            {"Origin": "https://localhost:8080"}, {"Origin": "null"},
                            {"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"},
                            {"Sec-Fetch-Site": "same-site"}, {"X-Forwarded-For": "127.0.0.1"}):
                assert (await c.get("/api/local/state", headers=headers)).status_code == 403, headers
            for headers in ({}, {"Origin": "https://evil.example"}, {"Origin": "http://127.0.0.1:8080"}):
                assert (await c.put("/api/local/settings", json={"lan": False}, headers=headers)).status_code == 403
            assert (await c.put("/api/local/settings", json={"lan": False}, headers={"Origin": origin})).status_code == 200
            assert (await c.put("/api/local/settings", json={"lan": True}, headers={"Origin": origin})).status_code == 403
            assert (await c.post("/api/local/start", headers={"Origin": origin})).status_code == 200
        remote = httpx.ASGITransport(app=server.app, client=("192.0.2.10", 50000))
        async with httpx.AsyncClient(transport=remote, base_url=origin) as c:
            assert (await c.get("/api/local/state")).status_code == 403

    asyncio.run(run())
    stats.flush()

    # Test the actual decompressed byte budget (small threshold for the test).
    indexer.MAX_XML_BYTES = 1024
    path = Path(tmp) / "feed"
    valid = b"<Root><Item><ItemCode>123</ItemCode></Item></Root>"
    for kind in ("plain", "gzip", "zip"):
        if kind == "plain":
            path.write_bytes(valid)
        elif kind == "gzip":
            path.write_bytes(gzip.compress(valid))
        else:
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr("feed.xml", valid)
        assert len(list(indexer.iter_records(path, {"item"}, "itemcode"))) == 1, kind
    def rejected():
        try:
            with indexer.open_xml(path) as f:
                f.read()
        except ValueError:
            return
        raise AssertionError("oversized or ambiguous archive accepted")
    path.write_bytes(gzip.compress(b"x" * 1025))
    rejected()
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("feed.xml", b"x" * 1025)
    rejected()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a.xml", valid)
        z.writestr("b.xml", valid)
    rejected()
    path.write_bytes(b"x" * 1025)
    rejected()
print("personal security OK")
