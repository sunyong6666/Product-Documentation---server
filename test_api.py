import io
import os
import re
import tempfile
import unittest
import zipfile
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from . import main
from .core import config
from .db.bootstrap import initialize
from .db.connection import connect


class Platform(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        path = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(config, 'DATA', path))
        stack.enter_context(patch.dict(os.environ, DOCS_ADMIN_PASSWORD="admin666", DOCS_HTTPS="0"))
        self.staff = stack.enter_context(TestClient(main.app, base_url="http://localhost", headers={"x-docs":"1"}))
        self.guest = stack.enter_context(TestClient(main.app, base_url="http://localhost", headers={"x-docs":"1"}))
        self.assertEqual(self.staff.post("/api/login", json=dict(name="admin", password="admin666")).status_code, 200)

    def test_permissions(self):
        new = dict(name="reader", password="initial123")
        self.assertEqual(self.guest.post("/api/devices", json={"en":"Demo"}).status_code, 401)
        self.assertEqual(self.guest.get("/api/workspace").status_code, 401)
        self.assertEqual(self.staff.post("/api/users", json=new).status_code, 200)
        self.assertEqual(self.guest.post("/api/login", json=new).json()["admin"], False)
        self.assertEqual(self.guest.post("/api/users", json=new).status_code, 403)
        self.assertEqual(self.guest.post("/api/devices", json={"en":"Demo"}).status_code, 200)
        self.assertEqual(self.staff.put("/api/users/admin",json={"active":False}).status_code,403)
        self.assertEqual(self.staff.put("/api/users/reader",json={"active":False}).status_code,200)
        self.assertIsNone(self.guest.get("/api/session").json())
        self.assertEqual(self.guest.post("/api/login",json=new).status_code,401)
        self.assertEqual(self.staff.post("/api/password",json=dict(old="admin666",password="newSecret123")).status_code,200)
        self.assertIsNone(self.staff.get("/api/session").json())
        initialize()
        self.assertEqual(self.staff.post("/api/login", json=dict(name="admin", password="newSecret123")).status_code,200)

    def test_publish(self):
        endpoint = "/api/articles/introduction"
        def upload(text, lang="en"):
            res = self.staff.post(endpoint+"?lang="+lang, files={"file":("doc.md",text.encode())})
            self.assertEqual(res.status_code,200,res.text)
            return res.json()["id"]

        def publish(key):
            return self.staff.post("/api/revisions/"+key+"/publish",json={}).status_code

        def first(lang="zh"):
            return self.guest.get("/api/catalog?lang="+lang).json()[0]["pages"][0]

        original = self.staff.get(endpoint).json()[0]["id"]
        self.assertEqual(first()["language"],"en")
        zh = upload("# 新标题\n内容","zh")
        self.assertEqual(first()["title"],"Introduction")
        self.assertEqual(publish(zh),200)
        en = upload("# Updated\nChanges")
        self.assertEqual(publish(en),200)
        self.assertEqual(first()["title"],"新标题")
        self.assertEqual(first("en")["title"],"Updated")
        self.assertEqual(publish(original),200)
        self.assertEqual(first("en")["title"],"Introduction")
        self.assertEqual(first()["title"],"新标题")

    def test_hierarchy(self):
        endpoint = "/api/devices/ai-vision/nodes"
        parent = dict(kind="folder",en="Getting Started",position=1)
        root = self.staff.post(endpoint,json=parent).json()["id"]
        sub = self.staff.post(endpoint,json=dict(parent,parent=root)).json()["id"]
        self.assertEqual(self.staff.put(endpoint+"/"+root,json=dict(parent,parent=sub)).status_code,400)
        key = self.staff.post(endpoint,json=dict(parent,kind="article",parent=sub)).json()["id"]
        api = "/api/articles/"+key
        def add(lang):
            rev = self.staff.post(api+"?lang="+lang,files={"file":("a.md",b"# A")}).json()["id"]
            return self.staff.post("/api/revisions/"+rev+"/publish",json={}).status_code
        self.assertEqual(add("zh"),400)
        self.assertEqual(add("en"),200)
        self.assertEqual(self.guest.get("/api/directory").json()[0]["path"],"#/docs/ai-vision/"+key)

    def test_images(self):
        pic, archive = io.BytesIO(), io.BytesIO()
        Image.new("RGB",(5,5)).save(pic,"PNG")
        with zipfile.ZipFile(archive,"w") as pack:
            pack.writestr("docs/a.md","# Header\n![图](img/a.png)")
            pack.writestr("docs/img/a.png",pic.getvalue())
        api = "/api/articles/introduction?lang=en"
        for name, data in [("sample.zip",archive.getvalue()), ("doc.txt",b"# Test"),
                           ("doc.md",b"# Bad\xff"), ("doc.md",b"# " + b"x"*config.MB)]:
            self.assertEqual(self.staff.post(api,files={"file":(name,data)}).status_code,400)
        images = "/api/devices/ai-vision/images"
        self.assertEqual(self.staff.post(images,files={"files":("a.png",pic.getvalue())}).status_code,200)
        res = self.staff.post(api,files={"file":("guide.md",b"# Header\n![](img/a.png)")})
        self.assertEqual(res.status_code,200,res.text)
        rev = "/api/revisions/"+res.json()["id"]
        src = re.search('src="([^"]+)"',self.staff.get(rev).json()["html"])[1]
        self.assertEqual(self.staff.get(src).content,pic.getvalue())
        self.assertEqual(self.guest.get(src).status_code,404)
        self.assertEqual(self.staff.post(rev+"/publish",json={}).status_code,200)
        self.assertEqual(self.guest.get(src).content,pic.getvalue())
        self.assertEqual(self.staff.put("/api/devices/ai-vision/visibility?visible=false",json={}).status_code,200)
        self.assertEqual(self.guest.get(src).status_code,404)
        self.assertEqual(self.guest.get("/api/catalog").json(),[])
        self.assertEqual(self.staff.post(api,files={"file":("a.md",b"# Doc\n![](missing.png)")}).status_code,400)

    def test_shared_images(self):
        api = "/api/devices/ai-vision/images"
        self.assertEqual(self.guest.get(api).status_code,401)
        root = self.staff.get(api).json()
        self.assertEqual(len(root),16)
        thumb = "/api/thumbnails/"+root[0]["id"]
        self.assertEqual(self.guest.get(thumb).status_code,401)
        self.assertEqual(self.staff.get(thumb).headers["content-type"],"image/webp")
        tree = self.staff.get("/api/workspace").json()["nodes"]
        folder = next(n["id"] for n in tree if n["en"] == "AI Function")
        child = api+"?parent="+folder
        self.assertEqual(len(self.staff.get(child).json()),12)

        def file(color):
            b = io.BytesIO()
            Image.new("RGB",(2,2),color).save(b,"PNG")
            return ("files",("共 用.png",b.getvalue(),"image/png"))
        def article(lang):
            return self.staff.post("/api/articles/introduction?lang="+lang,
                files={"file":("doc.md","# Doc\n![](img/共%20用.png)".encode())})
        self.assertEqual(self.staff.post(api,files=[file("red")]).json()["added"],1)
        self.assertEqual(self.staff.post(api,files=[file("blue")]).status_code,409)
        self.assertEqual(self.staff.post(child,files=[file("blue")]).status_code,200)
        item = self.staff.get(api).json()[0]
        self.assertEqual(self.guest.get(item["url"]).status_code,404)
        for lang in ["en","zh"]:
            rev = "/api/revisions/"+article(lang).json()["id"]
            self.assertIn(item["url"],self.staff.get(rev).json()["html"])
            self.assertEqual(self.staff.post(rev+"/publish",json={}).status_code,200)
        self.assertNotIn("uses", self.staff.get(api).json()[0])
        self.assertEqual(self.staff.request("DELETE",api+"/"+item["id"],json={}).status_code,200)
        self.assertEqual(self.guest.get(item["url"]).status_code,404)
        self.assertIn("缺少图片 · 共 用.png", self.staff.get(rev).json()["html"])
        for lang in ["zh","en"]:
            self.assertIn("缺少图片 · 共 用.png",self.guest.get("/api/catalog?lang="+lang).json()[0]["pages"][0]["html"])
        self.staff.post(api,files=[file("red")]).raise_for_status()
        item = self.staff.get(api).json()[0]
        self.assertIn(item["url"], self.staff.get(rev).json()["html"])
        self.assertEqual(self.staff.post(api,files=[file("red")]).json(),dict(added=0,replaced=0))
        path = config.DATA / "devices" / "ai-vision" / "root" / "img" / item["url"].split("/")[-1]
        old_thumb = self.staff.get("/api/thumbnails/"+item["id"]).content
        batch = [file("blue"),("files",("other.png",file("green")[1][1]))]
        prompt = self.staff.post(api,files=batch)
        self.assertEqual(prompt.status_code,409)
        confirmation = prompt.json()["detail"]["confirmation"]
        self.assertEqual(len(self.staff.get(api).json()),17)
        self.assertEqual(self.guest.get(item["url"]).content,file("red")[1][1])
        self.assertEqual(self.staff.post(api,files=[file("green")],data={"confirmation":confirmation}).status_code,409)
        result = self.staff.post(api,files=batch,data={"confirmation":confirmation})
        self.assertEqual(result.json(),dict(added=1,replaced=1))
        self.assertFalse(path.exists())
        extra, new = self.staff.get(api).json()[:2]
        self.assertEqual(item["id"],new["id"])
        self.assertNotEqual(item["url"],new["url"])
        self.assertNotEqual(old_thumb,self.staff.get("/api/thumbnails/"+new["id"]).content)
        self.assertEqual(self.guest.get(new["url"]).content,file("blue")[1][1])
        for lang in ("zh","en"):
            html = self.guest.get("/api/catalog?lang="+lang).json()[0]["pages"][0]["html"]
            self.assertIn(new["url"]+"?v=",html)
        self.assertIn(new["url"],self.staff.get(rev).json()["html"])
        self.assertEqual(self.staff.request("DELETE",api+"/"+extra["id"],json={}).status_code,200)
        self.assertFalse((path.parent/extra["url"].split("/")[-1]).exists())
        # 再次覆盖已带版本号的图片，其他目录同名图片不受影响。
        token = self.staff.post(api,files=[file("green")]).json()["detail"]["confirmation"]
        self.staff.post(api,files=[file("green")],data=dict(confirmation=token)).raise_for_status()
        self.assertEqual(self.staff.get(self.staff.get(child).json()[0]["url"]).content,file("blue")[1][1])
        initialize()
        self.assertEqual(len(self.staff.get(api).json()),17)

    def test_missing_image(self):
        api = "/api/devices/ai-vision/images"
        result = self.staff.post("/api/articles/introduction?lang=en",
            files={"file":("guide.md",b"# New\n![](img/absent.png)")})
        rev = "/api/revisions/"+result.json()["id"]
        self.assertIn("缺少图片 · absent.png",self.staff.get(rev).json()["html"])
        self.staff.post(rev+"/publish",json={}).raise_for_status()
        raw = io.BytesIO()
        Image.new("RGB",(3,4),"blue").save(raw,"PNG")
        self.staff.post(api,files={"files":("Absent.png",raw.getvalue())}).raise_for_status()
        pic = self.staff.get(api).json()[0]
        self.assertIn(pic["url"],self.staff.get(rev).json()["html"])
        self.assertEqual(self.guest.get(pic["url"]).content,raw.getvalue())
        self.staff.request("DELETE",api+"/"+pic["id"],json={}).raise_for_status()
        initialize()
        self.assertIn("缺少图片",self.staff.get(rev).json()["html"])
        self.assertEqual(self.guest.get(pic["url"]).status_code,404)

    def test_device_order(self):
        url = "/api/directory/order"
        self.staff.post("/api/devices", json={"en":"Demo"}).raise_for_status()
        before = ["ai-vision", "demo"]
        order = dict(before=before, after=before[::-1])
        self.assertEqual(self.guest.put(url,json=order).status_code,401)
        self.assertEqual(self.staff.put(url,json=dict(before=before,after=["demo","demo"])).status_code,409)
        self.staff.put(url,json=order).raise_for_status()
        self.assertEqual(self.staff.put(url,json=order).status_code,409)
        self.assertEqual([d["id"] for d in self.guest.get("/api/directory").json()],["ai-vision"])
        initialize()
        self.staff.post("/api/devices",json={"en":"Third"}).raise_for_status()
        devices = self.staff.get("/api/workspace").json()["devices"]
        self.assertEqual([d["id"] for d in devices],["demo","ai-vision","third"])

    def test_order_and_delete(self):
        api = "/api/devices/ai-vision/"
        nodes = self.staff.get("/api/workspace").json()["nodes"]
        ids = [n["id"] for n in nodes if not n["parent"]]
        order = dict(before=ids,after=ids[3:]+ids[:3])
        self.assertEqual(self.staff.put(api+"order",json=order).status_code,200)
        self.assertEqual(self.staff.put(api+"order",json=order).status_code,409)
        def first():
            page = self.guest.get("/api/catalog").json()[0]["pages"][0]
            self.assertEqual(self.guest.get("/api/directory").json()[0]["path"],page["path"])
            return page["id"]
        self.assertEqual(first(),"iic")
        endpoint = api+"nodes/"+ids[3]
        def remove(client, **kwargs):
            return client.request("DELETE", endpoint, json=dict({"confirm":True,"parent":None}, **kwargs))
        self.assertEqual(remove(self.guest).status_code,401)
        self.assertEqual(remove(self.staff, confirm=False).status_code,400)
        self.assertEqual(remove(self.staff, parent="moved").status_code,409)
        self.assertEqual(first(),"iic")
        remove(self.staff).raise_for_status()
        self.assertEqual(first(),"color")
        self.assertEqual(remove(self.staff).status_code,404)
        workspace = self.staff.get("/api/workspace").json()
        self.assertNotIn("trash", workspace)
        self.assertNotIn("iic", [n["id"] for n in workspace["nodes"]])
        self.assertFalse(list((config.DATA/"devices"/"ai-vision"/"folders"/ids[3]).rglob("*.md")))
        with closing(connect()) as db:
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_delete_moved_article_images(self):
        api = "/api/devices/ai-vision"
        def create(kind, parent=None):
            return self.staff.post(api+"/nodes",json=dict(en="Test",kind=kind,parent=parent,position=10)).json()["id"]
        parent = create("folder")
        folder = create("folder",parent)
        key = create("article",folder)
        raw = io.BytesIO()
        Image.new("RGB",(4,4),"red").save(raw,"PNG")
        images = api+"/images?parent="+folder
        self.staff.post(images,files={"files":("shared.png",raw.getvalue())}).raise_for_status()
        url = self.staff.get(images).json()[0]["url"]
        self.staff.post("/api/articles/"+key+"?lang=en",files={"file":("a.md",b"# A\n![](img/shared.png)")}).raise_for_status()
        self.staff.put(api+"/nodes/"+key,json=dict(en="Test",kind="article",position=1)).raise_for_status()
        def delete(node):
            self.staff.request("DELETE",api+"/nodes/"+node,json=dict(confirm=True,parent=None)).raise_for_status()
        delete(parent)
        self.assertEqual(self.staff.get(url).status_code,404)
        self.assertNotIn(url,[p["url"] for p in self.staff.get(api+"/images").json()])
        delete(key)
        self.assertEqual(self.staff.get(url).status_code,404)
        self.assertFalse(list(config.DATA.rglob(url.split("/")[-1])))

    def test_device_files(self):
        self.assertEqual(self.guest.get("/offline.js").status_code,404)
        self.assertEqual(self.guest.get("/manuals/ai-vision/img/Q1.gif").status_code,404)
        base = config.DATA / "devices"
        for device, color in [("ai-vision","red"), ("demo","blue")]:
            if device == "demo":
                self.assertEqual(self.staff.post("/api/devices",json={"en":"Demo"}).status_code,200)
            api = "/api/devices/"+device
            buf = io.BytesIO()
            Image.new("RGB",(2,2),color).save(buf,"PNG")
            files = [("files",("shared.png",buf.getvalue()))]
            failed = self.staff.post(api+"/images",files=files+[("files",("broken.png",b"oops"))])
            self.assertEqual(failed.status_code,400)
            self.assertEqual(self.staff.post(api+"/images",files=files).status_code,200)
            url = self.staff.get(api+"/images").json()[0]["url"]
            root = base/device/"root"
            self.assertEqual((root/"img"/url.split("/")[-1]).read_bytes(),buf.getvalue())
            node = {"en":"Test","kind":"article","position":10}
            key = self.staff.post(api+"/nodes",json=node).json()["id"]
            folder = self.staff.post(api+"/nodes",json={"en":"Next","kind":"folder","position":20}).json()["id"]
            versions = {}
            for lang in ("zh","en","en"):
                content = f"# {color} {lang} {len(versions)}\n![](img/shared.png)\n".encode()
                version = self.staff.post("/api/articles/"+key+"?lang="+lang,
                                          files={"file":("test.md",content)}).json()["id"]
                relative = Path(lang)/key/(version+".md")
                self.assertEqual((root/relative).read_bytes(),content)
                versions[relative] = content
            self.assertEqual(self.staff.put(api+"/nodes/"+key,json=dict(node,parent=folder)).status_code,200)
            for relative, content in versions.items():
                self.assertFalse((root/relative).exists())
                self.assertEqual((base/device/"folders"/folder/relative).read_bytes(),content)
                preview = self.staff.get("/api/revisions/"+relative.stem).json()
                self.assertIn("缺少图片 · shared.png",preview["html"])
            self.assertEqual(self.guest.get(url).status_code,404)
        self.assertEqual(len(list((base/"demo"/"root"/"img").iterdir())),1)

    def test_device_covers(self):
        endpoint = "/api/devices/ai-vision/cover"
        def upload(client, url, fmt="PNG"):
            raw = io.BytesIO()
            Image.new("RGB",(40,60),"blue").save(raw,fmt)
            return client.put(url,files={"file":("device."+fmt.lower(),raw.getvalue())})

        original = self.guest.get("/api/directory").json()[0]["cover"]
        self.assertEqual(upload(self.guest,endpoint).status_code,401)
        first = upload(self.staff,endpoint).json()["cover"]
        self.assertEqual(self.guest.get("/api/directory?lang=en").json()[0]["cover"],first)
        self.assertEqual(self.guest.get("/api/catalog?lang=zh").json()[0]["cover"],first)
        self.assertEqual(self.guest.get(first).headers["content-type"],"image/webp")
        self.assertEqual(self.staff.put(endpoint,files={"file":("fake.png",b"oops")}).status_code,400)
        self.assertEqual(self.guest.get(first).status_code,200)
        initialize()
        second = upload(self.staff,endpoint,"JPEG").json()["cover"]
        self.assertNotEqual(first,second)
        self.assertEqual(self.guest.get(first).status_code,404)
        self.assertEqual(self.guest.get(second).status_code,200)
        self.staff.post("/api/devices",json={"en":"Demo"}).raise_for_status()
        demo = "/api/devices/demo/cover"
        hidden = upload(self.staff,demo,"WEBP").json()["cover"]
        self.assertEqual(self.staff.get(hidden).status_code,200)
        self.assertEqual(self.guest.get(hidden).status_code,404)
        self.assertEqual(self.guest.request("DELETE",endpoint,json={}).status_code,401)
        self.assertEqual(self.staff.request("DELETE",endpoint,json={}).json()["cover"],original)
        self.assertEqual(self.guest.get(second).status_code,404)
        self.assertFalse(list((config.DATA/"devices"/"ai-vision"/"cover").glob("*")))
        self.assertEqual(self.staff.get(hidden).status_code,200)
        self.assertEqual(self.staff.request("DELETE",demo,json={}).json()["cover"],"images/mark.svg")

    def test_delete_device(self):
        endpoint = "/api/devices/ai-vision"
        def remove(client, data):
            return client.request("DELETE",endpoint,json=data)
        def workspace():
            return self.staff.get("/api/workspace").json()
        data = dict(instance=workspace()["devices"][0]["instance"],confirm=True)
        self.assertEqual(remove(self.guest,data).status_code,401)
        self.assertEqual(remove(self.staff,data).status_code,409)
        self.staff.put(endpoint+"/visibility?visible=false",json={}).raise_for_status()
        self.assertEqual(remove(self.staff,dict(data,confirm=False)).status_code,400)
        self.assertEqual(remove(self.staff,{}).status_code,422)
        raw = io.BytesIO()
        Image.new("RGB",(12,20),"green").save(raw,"PNG")
        self.staff.put(endpoint+"/cover",files={"file":("demo.png",raw.getvalue())}).raise_for_status()
        self.staff.post("/api/devices",json={"en":"Other"}).raise_for_status()
        self.staff.post("/api/devices/other/images",files={"files":("demo.png",raw.getvalue())}).raise_for_status()
        directory = config.DATA / "devices" / "ai-vision"
        self.assertTrue(directory.is_dir())
        with patch("service.storage.deletion.stage",side_effect=PermissionError()):
            self.assertEqual(remove(self.staff,data).status_code,409)
        self.assertTrue(directory.is_dir())
        self.assertTrue(workspace()["nodes"])
        remove(self.staff,data).raise_for_status()
        self.assertFalse(directory.exists())
        self.assertFalse(list(directory.parent.glob(".deleting-*")))
        self.assertTrue((directory.parent/"other"/"root"/"img").is_dir())
        initialize()
        self.assertEqual([d["id"] for d in workspace()["devices"]],["other"])
        with closing(connect()) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(),[])
            for table in ("nodes","revisions","device_cover_defaults"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)
            self.assertEqual(db.execute("SELECT device FROM pictures").fetchone()[0],"other")
        self.staff.post("/api/devices",json={"en":"AI Vision"}).raise_for_status()
        self.assertEqual(remove(self.staff,data).status_code,409)
        self.assertEqual(len(workspace()["devices"]),2)

    def test_root_icons(self):
        base = "/api/devices/ai-vision/nodes/"
        def put(key, icon, client=None):
            return (client or self.staff).put(base+key+"/icon",json={"icon":icon})
        def tree(lang):
            return self.guest.get("/api/catalog?lang="+lang).json()[0]["tree"]
        root = tree("zh")
        folder = next(n for n in root if n.get("children"))
        child = folder["children"][0]["id"]
        self.assertEqual(put("introduction","Camera",self.guest).status_code,401)
        self.assertEqual(put(child,"Camera").status_code,400)
        self.assertEqual(put("introduction","Unknown").status_code,400)
        self.assertEqual(put("introduction","Camera").status_code,200)
        self.assertEqual(put(folder["id"],"Rocket").status_code,200)
        initialize()
        for lang in ("zh","en"):
            mapping = {n["id"]: n.get("icon") for n in tree(lang)}
            self.assertEqual(mapping["introduction"],"Camera")
            self.assertEqual(mapping[folder["id"]],"Rocket")
        def move(parent):
            self.staff.put(base+"introduction",json=dict(en="Intro",kind="article",parent=parent,position=1)).raise_for_status()
        move(folder["id"])
        self.assertEqual(put("introduction","Cpu").status_code,400)
        nested = next(n for n in tree("zh") if n["id"]==folder["id"])["children"]
        self.assertNotIn("icon",next(n for n in nested if n["id"]=="introduction"))
        move(None)
        self.assertEqual(tree("zh")[0]["icon"],"Camera")
        put("introduction",None).raise_for_status()
        self.assertNotIn("icon",tree("zh")[0])
