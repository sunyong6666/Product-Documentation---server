"""Launch browser tests against a disposable service."""
import os
import subprocess
import sys
import threading
import time
from tempfile import TemporaryDirectory

import uvicorn

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        os.environ["DOCS_DATA"] = folder
        os.environ["DOCS_ADMIN_PASSWORD"] = "admin666"
        os.environ["DOCS_HTTPS"] = "0"
        server = uvicorn.Server(uvicorn.Config("service.main:app", host="127.0.0.1", port=4189, access_log=False))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            if not thread.is_alive():
                sys.exit("Test server failed to start")
            time.sleep(.05)
        try:
            sys.exit(subprocess.call(["node", "node_modules/@playwright/test/cli.js", "test", *sys.argv[1:]], cwd="frontend"))
        finally:
            server.should_exit = True
            thread.join(10)
