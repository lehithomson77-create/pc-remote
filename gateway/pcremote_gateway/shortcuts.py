"""Forward a shortcut button press to the helper running on the PC."""
import asyncio
import json
import urllib.error
import urllib.request


def _post(url: str, secret: str, shortcut_id: str):
    req = urllib.request.Request(
        url,
        data=json.dumps({"id": shortcut_id}).encode(),
        headers={"Content-Type": "application/json", "X-PCRemote-Secret": secret},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read() or b"{}")
            return True, data.get("message", "Done")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", str(e))
        except ValueError:
            msg = str(e)
        return False, msg
    except (urllib.error.URLError, OSError, ValueError):
        return False, "Couldn't reach the helper on your PC. Is the PC on and the helper running?"


async def run_shortcut(cfg: dict, shortcut_id: str):
    url = f"http://{cfg['pc_ip']}:{cfg['helper_port']}/run"
    return await asyncio.to_thread(_post, url, cfg["helper_secret"], shortcut_id)
