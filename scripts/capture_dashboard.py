"""Capture reproducible Chromium screenshots of the offline dashboard."""
import argparse
import base64
import itertools
import json
from pathlib import Path
import subprocess
import time
from urllib.request import urlopen

from websockets.sync.client import connect


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", default="chrome", help="Chrome executable name or path")
    parser.add_argument("--url", default="http://127.0.0.1:8766")
    args = parser.parse_args()
    profile = Path(".atlas-browser").resolve()
    profile.mkdir(exist_ok=True)
    output = Path("docs/screenshots")
    output.mkdir(exist_ok=True)
    process = subprocess.Popen([
        str(args.chrome), "--headless=new", "--remote-debugging-port=9338",
        f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
        "--window-size=1440,1000", args.url,
    ], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        for attempt in range(60):
            try:
                with urlopen("http://127.0.0.1:9338/json/list", timeout=1) as response:
                    target = next(item for item in json.load(response) if item["type"] == "page")
                break
            except (OSError, StopIteration):
                time.sleep(.3)
        else:
            raise RuntimeError("Chromium did not expose its local debugging endpoint.")
        with connect(target["webSocketDebuggerUrl"], max_size=25_000_000) as socket:
            sequence = itertools.count(1)

            def call(method, **params):
                request = next(sequence)
                socket.send(json.dumps({"id": request, "method": method, "params": params}))
                for message in socket:
                    result = json.loads(message)
                    if result.get("id") == request:
                        if "error" in result:
                            raise RuntimeError(result["error"])
                        return result["result"]
                raise RuntimeError("Chromium disconnected.")

            def evaluate(expression):
                return call("Runtime.evaluate", expression=expression, returnByValue=True)["result"].get("value")

            def wait_for(expression):
                for _ in range(100):
                    if evaluate(expression):
                        return
                    time.sleep(.25)
                raise RuntimeError("Timed out waiting for dashboard controls.")

            call("Emulation.setDeviceMetricsOverride", width=1440, height=1100, deviceScaleFactor=1, mobile=False)
            wait_for("document.querySelector('[data-testid=stMain] h1')?.innerText.includes('Executive Overview')")
            for page, filename in [("Executive Overview", "executive-overview.png"), ("Risk Analytics", "risk-analytics.png")]:
                if page != "Executive Overview":
                    evaluate(f"""
                        [...document.querySelectorAll('[data-testid="stSidebar"] label')]
                          .find(label => label.innerText.trim() === {json.dumps(page)})?.click()
                    """)
                wait_for(f"document.querySelector('main h1, [data-testid=stMain] h1')?.innerText.includes({json.dumps(page)})")
                wait_for("document.querySelector('.js-plotly-plot') && document.body.innerText.includes('SYNTHETIC DEMO')")
                if page == "Risk Analytics":
                    wait_for("document.body.innerText.includes('Concentration and dependence')")
                time.sleep(1)
                image = call("Page.captureScreenshot", format="png", captureBeyondViewport=False)
                (output / filename).write_bytes(base64.b64decode(image["data"]))
                print(output / filename)
    finally:
        process.terminate()
        process.wait(timeout=15)


if __name__ == "__main__":
    main()
