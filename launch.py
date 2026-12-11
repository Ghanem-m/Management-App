import socket
import threading
import time
import webbrowser
from urllib.request import ProxyHandler, build_opener

import uvicorn

ADDRESS = '127.0.0.1'
PORT = 3000
URL = f'http://{ADDRESS}:{PORT}/'


def open_when_ready():
    opener = build_opener(ProxyHandler({}))
    for _ in range(100):
        try:
            with opener.open(URL+'api/bootstrap',timeout=1) as response:
                if response.status == 200:
                    webbrowser.open(URL)
                    return
        except OSError:
            time.sleep(0.1)


if __name__ == '__main__':
    with socket.socket() as listener:
        try:
            listener.bind((ADDRESS,PORT))
        except OSError:
            raise SystemExit(f'Port {PORT} is already in use. Close the existing app or service, then launch again.')
        print(f'Account Manager Command Center · {URL}\nKeep this window open. Close it to end the session.',flush=True)
        threading.Thread(target=open_when_ready,daemon=True).start()
        uvicorn.Server(uvicorn.Config('app:app',host=ADDRESS,port=PORT,access_log=False)).run(sockets=[listener])
