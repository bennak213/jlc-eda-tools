"""Native Windows host for the same loopback application as the browser launcher."""
import os
import sys
from threading import Thread

from . import ROOT


def main():
    import webview
    from .__main__ import serve
    from .store import Store

    os.chdir(ROOT)
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    with serve(0, Store()) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            webview.create_window(
                "元件助手", "http://" + server.host + "/",
                width=1240, height=840, min_size=(760, 560), text_select=True,
            )
            webview.start(gui="edgechromium", private_mode=True)
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        if sys.stderr is not None:
            raise
        import ctypes
        message = f"{error}\n\n请检查 WebView2 并运行仓库中的「安装桌面环境.cmd」。"
        ctypes.windll.user32.MessageBoxW(None, message, "元件助手未能启动", 0x10)
        sys.exit(1)
